"""Cash forecast on a simulated company (no warehouse needed): rules, no look-ahead,
scenario logic and a backtest accuracy gate."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from liquidity.common.business_calendar import following, preceding
from liquidity.erp_simulator import SimulationConfig, simulate
from liquidity.forecast.backtest import run_backtest
from liquidity.forecast.data import History
from liquidity.forecast.engine import (
    HORIZON_WEEKS,
    SCENARIOS,
    _paid_at_run,
    _payment_run_dates,
    build_forecast,
    collection_curve,
)

CFG = SimulationConfig(
    seed=5,
    start=date(2024, 1, 1),
    as_of=date(2026, 10, 31),
    scale=0.15,
    n_customers=90,
    n_suppliers=30,
)


@pytest.fixture(scope="module")
def history() -> History:
    return History.from_simulation(simulate(CFG))


def test_snapshot_has_no_look_ahead(history: History) -> None:
    origin = date(2026, 3, 31)
    snap = history.snapshot(origin)
    assert snap.ar_invoices["issue_date"].max() <= origin
    assert snap.ar_receipts["receipt_date"].max() <= origin
    assert snap.bank["value_date"].max() <= origin
    # an invoice paid after the origin is still open at the origin
    later = history.ar_receipts.filter(pl.col("receipt_date") > origin)["invoice_id"]
    issued = snap.ar_invoices["invoice_id"]
    expected_open = set(later.to_list()) & set(issued.to_list())
    assert expected_open <= set(snap.open_ar["invoice_id"].to_list())


def test_cash_at_origin_matches_bank(history: History) -> None:
    snap = history.snapshot(history.as_of)
    bank_total = history.opening_cash_eur + float(history.bank["amount_eur"].sum())
    assert snap.cash_eur == pytest.approx(bank_total)


def test_payment_run_policy() -> None:
    runs = _payment_run_dates(date(2026, 10, 31), date(2026, 12, 31))
    assert runs[0] == following(date(2026, 11, 10))
    # due before the following run -> paid at the earlier run
    assert _paid_at_run(date(2026, 11, 20), runs) == following(date(2026, 11, 10))
    assert _paid_at_run(date(2026, 11, 26), runs) == following(date(2026, 11, 25))
    assert _paid_at_run(date(2026, 10, 1), runs) == runs[0]  # overdue: next run


def test_collection_curve_is_a_distribution(history: History) -> None:
    curve = collection_curve(history.snapshot(history.as_of))
    assert (curve >= 0).all()
    assert 0.95 < curve.sum() <= 1.0 + 1e-9  # a little is written off


def test_forecast_shape_and_cash_walk(history: History) -> None:
    snap = history.snapshot(history.as_of)
    w = build_forecast(snap, SCENARIOS["base"]).weekly
    assert w.height == HORIZON_WEEKS
    assert w["opening_cash_eur"][0] == pytest.approx(snap.cash_eur)
    assert w["closing_cash_eur"][-1] == pytest.approx(snap.cash_eur + w["net_flow_eur"].sum())
    assert (w["customer_receipt_eur"] >= 0).all() and (w["supplier_payment_eur"] <= 0).all()


def test_recurring_items_follow_their_calendar(history: History) -> None:
    snap = history.snapshot(history.as_of)
    events = build_forecast(snap, SCENARIOS["base"]).events
    payroll = events.filter(pl.col("category") == "payroll").sort("date")
    assert payroll["date"].to_list()[:2] == [
        preceding(date(2026, 11, 28)),
        preceding(date(2026, 12, 28)),
    ]
    november, december = payroll["amount_eur"].to_list()[:2]
    assert december == pytest.approx(2 * november, rel=0.02)  # 13th month learnt from history
    rent = events.filter(pl.col("category") == "rent")
    assert rent["date"].to_list() == [following(date(2027, 1, 1))]


def test_open_receivables_are_not_overstated(history: History) -> None:
    snap = history.snapshot(history.as_of)
    events = build_forecast(snap, SCENARIOS["base"]).events
    collected = events.filter(pl.col("component") == "open_ar")["amount_eur"].sum()
    assert 0 < collected <= snap.open_ar["open_eur"].sum() + 0.01


def test_stress_scenarios_hurt_cash(history: History) -> None:
    snap = history.snapshot(history.as_of)
    base = build_forecast(snap, SCENARIOS["base"]).weekly
    late = build_forecast(snap, SCENARIOS["late_payers"]).weekly
    default = build_forecast(snap, SCENARIOS["key_account_default"]).weekly
    assert late["closing_cash_eur"].min() < base["closing_cash_eur"].min()
    assert default["closing_cash_eur"][-1] < base["closing_cash_eur"][-1]


def test_backtest_accuracy_gate(history: History) -> None:
    """Regression gate: a change that makes the forecast worse fails the build.

    Baseline on this small test company (90 customers, lumpier than the full company):
    receipts WAPE 22.3 %, payments WAPE 17.1 %, week-13 cash error 9.9 %. On the full
    default extract the same model scores 10.0 %, 14.1 % and 11.4 %. Thresholds leave a
    margin of about 20 % over the baseline."""
    result = run_backtest(history, count=8)
    summary = {r["model"]: r for r in result.summary.iter_rows(named=True)}
    seasonal = summary["seasonal"]
    assert seasonal["origins"] == 8
    assert seasonal["receipts_wape"] < 0.27
    assert seasonal["payments_wape"] < 0.21
    assert seasonal["cash_ape_w13"] < 0.12
    # the seasonal model must not be worse than the naive benchmark on receipts
    assert seasonal["receipts_wape"] <= summary["naive"]["receipts_wape"] * 1.05


def test_origin_after_extract_is_refused(history: History) -> None:
    with pytest.raises(ValueError):
        history.snapshot(history.as_of + timedelta(days=1))

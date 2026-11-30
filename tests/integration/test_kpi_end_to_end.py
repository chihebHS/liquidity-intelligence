"""End-to-end: simulate -> ingest -> dbt build -> compare the SQL marts with KPIs computed
independently in Python from the simulation itself.

Two implementations of the same definitions (T-SQL in dbt, Python here) that must agree to
the cent: this is the regression suite the agents' answers will later be held to.
Runs in its own ``liquidity_e2e`` database.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from liquidity.common.config import Settings, SqlSettings
from liquidity.common.sql import connect, ensure_database
from liquidity.erp_simulator import SimulationConfig, SimulationResult, simulate, write_extract
from liquidity.erp_simulator import chart as coa
from liquidity.ingestion.erp import ingest_extract
from liquidity.transform import run_dbt

pytestmark = pytest.mark.integration

CFG = SimulationConfig(
    seed=11,
    start=date(2025, 1, 1),
    as_of=date(2026, 8, 31),
    scale=0.12,
    n_customers=80,
    n_suppliers=30,
)
CENT = Decimal("0.01")


@pytest.fixture(scope="module")
def e2e(tmp_path_factory: pytest.TempPathFactory) -> tuple[Settings, SimulationResult]:
    settings = Settings(sql=SqlSettings(database="liquidity_e2e"))
    ensure_database(settings)
    with connect(settings, autocommit=True) as conn:
        cur = conn.cursor()
        tables = cur.execute(
            "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES"
            " WHERE TABLE_SCHEMA IN ('raw', 'audit') AND TABLE_TYPE = 'BASE TABLE'"
        ).fetchall()
        for schema, table in tables:
            cur.execute(f"DROP TABLE [{schema}].[{table}]")
    result = simulate(CFG)
    extract = write_extract(result, tmp_path_factory.mktemp("e2e"))
    assert ingest_extract(settings, extract).status == "succeeded"
    # market sources are not needed for the ERP KPIs: build the ERP lineage only
    assert run_dbt(settings, ["build", "--exclude", "tag:market"]), "dbt build failed"
    return settings, result


def query(settings: Settings, sql: str, *params: Any) -> list[Any]:
    with connect(settings) as conn:
        return list(conn.cursor().execute(sql, *params).fetchall())


def eur(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(CENT)


def test_receivables_match(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, result = e2e
    expected = eur(sum(i.open_eur for i in result.ar_invoices))
    (actual,) = query(settings, "SELECT SUM(open_amount_eur) FROM marts.fct_ar_invoices")[0]
    assert Decimal(actual).quantize(CENT) == expected


def test_monthly_revenue_matches(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, result = e2e
    expected: dict[date, int] = defaultdict(int)
    for inv in result.ar_invoices:
        if inv.issue_date >= CFG.start:  # opening items were invoiced before the period
            expected[inv.issue_date.replace(day=1)] += inv.net_eur
    rows = query(
        settings, "SELECT month_start, revenue_eur FROM marts.mart_income_statement_monthly"
    )
    actual = {
        r[0] if isinstance(r[0], date) else date.fromisoformat(str(r[0])): Decimal(r[1])
        for r in rows
    }
    assert {k: eur(v) for k, v in expected.items()} == {
        k: v.quantize(CENT) for k, v in actual.items()
    }


def test_closing_cash_matches(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, result = e2e
    (actual,) = query(
        settings,
        "SELECT closing_cash_eur FROM marts.mart_cash_flow_monthly WHERE month_start = ?",
        CFG.as_of.replace(day=1),
    )[0]
    assert Decimal(actual).quantize(CENT) == eur(result.ledger.balance(coa.BANK))


def test_dso_matches_definition(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, result = e2e
    window_start = CFG.as_of - timedelta(days=89)
    gross_sales = sum(
        line.debit_eur
        for line in result.ledger.lines
        if line.journal == "VE"
        and line.account == coa.CUSTOMERS
        and window_start <= line.posting_date <= CFG.as_of
    )
    expected = Decimal(result.ledger.balance(coa.CUSTOMERS) * 90) / Decimal(gross_sales)
    (actual,) = query(
        settings,
        "SELECT dso_days FROM marts.mart_working_capital_monthly WHERE month_start = ?",
        CFG.as_of.replace(day=1),
    )[0]
    assert abs(Decimal(actual) - expected) < Decimal("0.0001")


def test_supplier_inflation_shows_in_gross_margin(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, _ = e2e
    rows = query(
        settings,
        "SELECT AVG(CASE WHEN month_start < '2025-09-01' THEN gross_margin_pct END),"
        " AVG(CASE WHEN month_start >= '2025-10-01' THEN gross_margin_pct END)"
        " FROM marts.mart_income_statement_monthly",
    )
    before, after = (Decimal(v) for v in rows[0])
    assert before - after > Decimal("0.03"), (before, after)


def test_key_account_is_flagged(e2e: tuple[Settings, SimulationResult]) -> None:
    settings, result = e2e
    key = next(c for c in result.customers if c.segment == "strategic").customer_id
    (level,) = query(
        settings, "SELECT risk_level FROM marts.mart_customer_risk WHERE customer_id = ?", key
    )[0]
    assert level == "high"

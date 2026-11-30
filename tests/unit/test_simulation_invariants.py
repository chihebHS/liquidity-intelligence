"""Accounting invariants every extract must satisfy. They are what makes the synthetic
ERP trustworthy as test data for the dbt models and the agents' answers."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import pytest

from liquidity.erp_simulator import SimulationConfig, SimulationResult, simulate
from liquidity.erp_simulator import chart as coa
from liquidity.erp_simulator.money import to_cents


@pytest.fixture(scope="module", params=[7, 2024])
def result(request: pytest.FixtureRequest) -> SimulationResult:
    cfg = SimulationConfig(
        seed=request.param,
        start=date(2025, 1, 1),
        as_of=date(2026, 9, 30),
        scale=0.15,
        n_customers=60,
        n_suppliers=25,
    )
    return simulate(cfg)


def test_every_entry_balances(result: SimulationResult) -> None:
    totals: dict[int, int] = defaultdict(int)
    for line in result.ledger.lines:
        assert (line.debit_eur == 0) != (line.credit_eur == 0), "one side per line"
        totals[line.entry_id] += line.debit_eur - line.credit_eur
    assert all(v == 0 for v in totals.values())


def test_trial_balance_is_zero(result: SimulationResult) -> None:
    assert sum(result.ledger.balances.values()) == 0


def test_receivables_subledger_reconciles_to_gl(result: SimulationResult) -> None:
    open_ar = sum(i.open_eur for i in result.ar_invoices)
    assert result.ledger.balance(coa.CUSTOMERS) == open_ar


def test_payables_subledger_reconciles_to_gl(result: SimulationResult) -> None:
    open_ap = sum(i.gross_eur for i in result.ap_invoices if not i.paid)
    assert -result.ledger.balance(coa.SUPPLIERS) == open_ap


def test_bank_statement_reconciles_to_gl(result: SimulationResult) -> None:
    opening = to_cents(result.config.opening_cash_eur)
    statement = opening + sum(t.amount_eur for t in result.bank_transactions)
    assert result.ledger.balance(coa.BANK) == statement


def test_inventory_account_matches_stock(result: SimulationResult) -> None:
    assert result.ledger.balance(coa.INVENTORY) == result.inventory_eur
    assert result.inventory_eur > 0


def test_no_event_after_as_of(result: SimulationResult) -> None:
    as_of = result.config.as_of
    assert max(line.posting_date for line in result.ledger.lines) <= as_of
    assert max(t.value_date for t in result.bank_transactions) <= as_of


def test_receipts_never_exceed_invoice(result: SimulationResult) -> None:
    invoices = {i.invoice_id: i for i in result.ar_invoices}
    received: dict[str, int] = defaultdict(int)
    for r in result.ar_receipts:
        received[r.invoice_id] += r.cleared_eur
        assert r.receipt_date > invoices[r.invoice_id].issue_date
    for invoice_id, amount in received.items():
        assert amount <= invoices[invoice_id].gross_eur


def test_invoice_dates_are_consistent(result: SimulationResult) -> None:
    assert all(i.due_date > i.issue_date for i in result.ar_invoices)
    assert all(i.due_date > i.invoice_date for i in result.ap_invoices)
    ids = [i.invoice_id for i in result.ar_invoices]
    assert len(ids) == len(set(ids))


def test_cash_never_negative(result: SimulationResult) -> None:
    balance = to_cents(result.config.opening_cash_eur)
    by_day: dict[date, int] = defaultdict(int)
    for t in result.bank_transactions:
        by_day[t.value_date] += t.amount_eur
    for d in sorted(by_day):
        balance += by_day[d]
        assert balance >= 0, f"overdraft on {d}"


def test_simulation_is_deterministic() -> None:
    cfg = SimulationConfig(
        start=date(2025, 1, 1), as_of=date(2025, 4, 30), scale=0.1, n_customers=40, n_suppliers=20
    )
    a, b = simulate(cfg), simulate(cfg)
    assert a.ledger.lines == b.ledger.lines
    assert a.bank_transactions == b.bank_transactions

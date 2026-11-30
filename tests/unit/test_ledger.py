from datetime import date

import pytest

from liquidity.erp_simulator import chart as coa
from liquidity.erp_simulator.ledger import Ledger, Leg, UnbalancedEntryError

D = date(2025, 1, 15)


def test_balanced_entry_updates_balances() -> None:
    ledger = Ledger()
    ledger.post(
        D,
        "BQ",
        [Leg(coa.BANK, 1000), Leg(coa.CUSTOMERS, -1000)],
        source_type="t",
        source_id="t1",
        description="",
    )
    assert ledger.balance(coa.BANK) == 1000
    assert ledger.balance(coa.CUSTOMERS) == -1000
    assert [line.debit_eur for line in ledger.lines] == [1000, 0]
    assert [line.credit_eur for line in ledger.lines] == [0, 1000]


def test_unbalanced_entry_is_rejected() -> None:
    ledger = Ledger()
    with pytest.raises(UnbalancedEntryError):
        ledger.post(
            D,
            "BQ",
            [Leg(coa.BANK, 1000), Leg(coa.CUSTOMERS, -999)],
            source_type="t",
            source_id="t1",
            description="",
        )
    assert ledger.lines == []


def test_unknown_account_and_journal_are_rejected() -> None:
    ledger = Ledger()
    with pytest.raises(ValueError, match="account"):
        ledger.post(
            D,
            "BQ",
            [Leg("999999", 1), Leg(coa.BANK, -1)],
            source_type="t",
            source_id="t1",
            description="",
        )
    with pytest.raises(ValueError, match="journal"):
        ledger.post(
            D,
            "XX",
            [Leg(coa.BANK, 1), Leg(coa.CUSTOMERS, -1)],
            source_type="t",
            source_id="t1",
            description="",
        )


def test_zero_legs_are_dropped() -> None:
    ledger = Ledger()
    ledger.post(
        D,
        "VE",
        [Leg(coa.CUSTOMERS, 100), Leg(coa.SALES_GOODS, -100), Leg(coa.VAT_COLLECTED, 0)],
        source_type="t",
        source_id="t1",
        description="",
    )
    assert len(ledger.lines) == 2

"""Double-entry general ledger. ``post`` refuses any journal entry that does not
balance to the cent or uses an unknown account, so invariants hold by construction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from liquidity.erp_simulator.chart import ACCOUNT_NUMBERS


class UnbalancedEntryError(ValueError):
    pass


@dataclass(frozen=True)
class Leg:
    """One side of an entry. ``amount_eur`` is signed: positive = debit, negative = credit.
    ``amount_fx`` is the original transaction amount, same sign convention."""

    account: str
    amount_eur: int
    currency: str = "EUR"
    amount_fx: int | None = None
    fx_rate: Decimal = Decimal(1)


@dataclass(frozen=True)
class GLLine:
    entry_id: int
    line_no: int
    posting_date: date
    journal: str
    account: str
    debit_eur: int
    credit_eur: int
    currency: str
    amount_fx: int
    fx_rate: Decimal
    source_type: str
    source_id: str
    description: str


JOURNALS = {
    "AN": "A-nouveaux (opening balances)",
    "VE": "Ventes",
    "AC": "Achats",
    "BQ": "Banque",
    "PA": "Paie",
    "OD": "Opérations diverses",
}


class Ledger:
    def __init__(self) -> None:
        self.lines: list[GLLine] = []
        self.balances: dict[str, int] = {}
        self._next_entry = 1

    def post(
        self,
        posting_date: date,
        journal: str,
        legs: list[Leg],
        *,
        source_type: str,
        source_id: str,
        description: str,
    ) -> int:
        if journal not in JOURNALS:
            raise ValueError(f"unknown journal {journal!r}")
        legs = [leg for leg in legs if leg.amount_eur != 0]
        if len(legs) < 2:
            raise UnbalancedEntryError(f"{source_id}: an entry needs at least two legs")
        total = sum(leg.amount_eur for leg in legs)
        if total != 0:
            raise UnbalancedEntryError(f"{source_id}: entry off by {total} cents")
        for leg in legs:
            if leg.account not in ACCOUNT_NUMBERS:
                raise ValueError(f"{source_id}: unknown account {leg.account}")

        entry_id = self._next_entry
        self._next_entry += 1
        for n, leg in enumerate(legs, start=1):
            self.lines.append(
                GLLine(
                    entry_id=entry_id,
                    line_no=n,
                    posting_date=posting_date,
                    journal=journal,
                    account=leg.account,
                    debit_eur=max(leg.amount_eur, 0),
                    credit_eur=max(-leg.amount_eur, 0),
                    currency=leg.currency,
                    amount_fx=leg.amount_fx if leg.amount_fx is not None else leg.amount_eur,
                    fx_rate=leg.fx_rate,
                    source_type=source_type,
                    source_id=source_id,
                    description=description,
                )
            )
            self.balances[leg.account] = self.balances.get(leg.account, 0) + leg.amount_eur
        return entry_id

    def balance(self, account: str) -> int:
        """Signed balance (debit positive)."""
        return self.balances.get(account, 0)

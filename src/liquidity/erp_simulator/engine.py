"""Day-by-day simulation of a mid-size distributor's order-to-cash, procure-to-pay,
payroll, tax and financing cycles, booked in a double-entry ledger.

Every cash movement goes through the bank account (512000) and produces a bank
statement line, so the ledger, the sub-ledgers (AR, AP) and the bank always reconcile.
Cash events dated after ``as_of`` are simply never booked: they stay open items,
exactly as in a real ERP extract.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

import numpy as np

from liquidity.erp_simulator import chart as coa
from liquidity.erp_simulator.business_calendar import (
    days,
    following,
    is_business_day,
    month_end,
    months,
    preceding,
)
from liquidity.erp_simulator.config import SimulationConfig
from liquidity.erp_simulator.ledger import Ledger, Leg
from liquidity.erp_simulator.market import FxTable
from liquidity.erp_simulator.masterdata import (
    SEGMENTS,
    Customer,
    Supplier,
    make_customers,
    make_suppliers,
)
from liquidity.erp_simulator.money import (
    allocate,
    apply_rate,
    eur_to_fx,
    fx_to_eur,
    round_cents,
    to_cents,
)

SEASONALITY = (0.92, 0.95, 1.03, 1.00, 1.02, 1.00, 0.94, 0.68, 1.05, 1.08, 1.10, 1.08)
WEEKDAY = (1.06, 1.02, 1.00, 1.00, 0.92, 0.0, 0.0)
INVOICE_SIGMA = 0.8
MIN_INVOICE_CENTS = 5_000
OPENING_LOOKBACK_DAYS = 150  # history used to build the open items at ``start``
BANK_ACCOUNT_ID = "BNK-EUR-01"


@dataclass
class ArInvoice:
    invoice_id: str
    customer_id: str
    issue_date: date
    due_date: date
    currency: str
    fx_rate: Decimal
    net_fx: int
    vat_fx: int
    net_eur: int
    vat_eur: int
    settled_eur: int = 0
    received_fx: int = 0
    written_off_eur: int = 0
    written_off_date: date | None = None

    @property
    def gross_fx(self) -> int:
        return self.net_fx + self.vat_fx

    @property
    def gross_eur(self) -> int:
        return self.net_eur + self.vat_eur

    @property
    def open_eur(self) -> int:
        return self.gross_eur - self.settled_eur


@dataclass(frozen=True)
class ArReceipt:
    receipt_id: str
    invoice_id: str
    customer_id: str
    receipt_date: date
    currency: str
    amount_fx: int
    fx_rate: Decimal
    amount_eur: int
    cleared_eur: int
    bank_tx_id: str


@dataclass
class ApInvoice:
    invoice_id: str
    supplier_id: str
    supplier_ref: str
    invoice_date: date
    due_date: date
    currency: str
    fx_rate: Decimal
    net_fx: int
    vat_fx: int
    net_eur: int
    vat_eur: int
    expense_account: str
    paid: bool = False

    @property
    def gross_fx(self) -> int:
        return self.net_fx + self.vat_fx

    @property
    def gross_eur(self) -> int:
        return self.net_eur + self.vat_eur


@dataclass(frozen=True)
class ApPayment:
    payment_id: str
    invoice_id: str
    supplier_id: str
    payment_date: date
    currency: str
    amount_fx: int
    fx_rate: Decimal
    amount_eur: int
    cleared_eur: int
    bank_tx_id: str


@dataclass(frozen=True)
class BankTransaction:
    bank_tx_id: str
    value_date: date
    amount_eur: int
    counterparty: str
    reference: str
    description: str
    category: str


@dataclass
class SimulationResult:
    config: SimulationConfig
    customers: list[Customer]
    suppliers: list[Supplier]
    fx: FxTable
    ledger: Ledger
    ar_invoices: list[ArInvoice] = field(default_factory=list)
    ar_receipts: list[ArReceipt] = field(default_factory=list)
    ap_invoices: list[ApInvoice] = field(default_factory=list)
    ap_payments: list[ApPayment] = field(default_factory=list)
    bank_transactions: list[BankTransaction] = field(default_factory=list)
    inventory_eur: int = 0


def _fx_leg(debit_amount: int) -> Leg:
    """Realised FX result: a debit is a loss, a credit is a gain."""
    return Leg(coa.FX_LOSS if debit_amount > 0 else coa.FX_GAIN, debit_amount)


class Simulation:
    def __init__(self, cfg: SimulationConfig) -> None:
        cfg = cfg.sized()
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.customers = make_customers(self.rng, cfg.n_customers)
        self.suppliers = make_suppliers(self.rng, cfg.n_suppliers)
        self.fx = FxTable(self.rng, cfg.start, cfg.as_of)
        self.ledger = Ledger()
        self.result = SimulationResult(cfg, self.customers, self.suppliers, self.fx, self.ledger)

        self.key_account = next(c for c in self.customers if c.segment == "strategic")
        self._customers_by_id = {c.customer_id: c for c in self.customers}
        self._suppliers_by_id = {s.supplier_id: s for s in self.suppliers}
        self._segments: list[tuple[str, list[Customer], np.ndarray]] = []
        for seg in SEGMENTS:
            members = [c for c in self.customers if c.segment == seg]
            w = np.array([c.weight for c in members])
            self._segments.append((seg, members, w / w.sum()))
        self._by_category: dict[str, tuple[list[Supplier], np.ndarray]] = {}
        for cat in sorted({s.category for s in self.suppliers}):
            vendors = [s for s in self.suppliers if s.category == cat]
            vw = np.array([s.weight for s in vendors])
            self._by_category[cat] = (vendors, vw / vw.sum())

        self._receipts_due: dict[date, list[tuple[int, int, int]]] = defaultdict(list)
        self._writeoffs_due: dict[date, list[int]] = defaultdict(list)
        self._open_ap: list[int] = []
        self._seq: dict[str, int] = defaultdict(int)

        self._month_sales: dict[tuple[int, int], int] = defaultdict(int)
        self._month_receipts: dict[tuple[int, int], int] = defaultdict(int)
        self._vat_collected: dict[tuple[int, int], int] = defaultdict(int)
        self._vat_deductible: dict[tuple[int, int], int] = defaultdict(int)

        self.inventory = to_cents(cfg.opening_inventory_eur)
        self._inventory_booked = self.inventory
        self._recent_cogs: deque[int] = deque(maxlen=20)
        expected_daily_sales = sum(s[1] * s[2] for s in SEGMENTS.values()) * cfg.scale
        self._cogs_estimate = int(expected_daily_sales * (1 - cfg.gross_margin) * 100)

        self.loan_outstanding = to_cents(cfg.loan_outstanding_eur)
        self._loan_payments_left = cfg.loan_remaining_months
        r = cfg.loan_rate / 12
        n = cfg.loan_remaining_months
        self._loan_annuity = round_cents(Decimal(self.loan_outstanding) * r / (1 - (1 + r) ** (-n)))
        self._calendar = self._build_calendar()

    # ------------------------------------------------------------------ helpers
    def _next_id(self, prefix: str, year: int | None = None) -> str:
        key = f"{prefix}{year or ''}"
        self._seq[key] += 1
        n = self._seq[key]
        return f"{prefix}-{year}-{n:06d}" if year else f"{prefix}-{n:07d}"

    def _years_since_start(self, d: date) -> float:
        return (d - self.cfg.start).days / 365.25

    def _cogs_ratio(self, d: date) -> float:
        ratio = 1 - self.cfg.gross_margin
        inflation = self.cfg.scenario.supplier_inflation
        if inflation.enabled and d >= inflation.start:
            ratio *= 1 + inflation.price_increase
        return ratio

    def _bank(
        self,
        d: date,
        journal: str,
        legs: list[Leg],
        *,
        source_type: str,
        source_id: str,
        description: str,
        counterparty: str,
        category: str,
    ) -> str:
        """Post an entry with a bank leg and record the matching bank statement line."""
        bank_amount = sum(leg.amount_eur for leg in legs if leg.account == coa.BANK)
        tx_id = self._next_id("BTX")
        self.ledger.post(
            d,
            journal,
            legs,
            source_type=source_type,
            source_id=source_id,
            description=description,
        )
        self.result.bank_transactions.append(
            BankTransaction(tx_id, d, bank_amount, counterparty, source_id, description, category)
        )
        return tx_id

    def _build_calendar(self) -> dict[date, list[str]]:
        cal: dict[date, list[str]] = defaultdict(list)
        for y, m in months(self.cfg.start, self.cfg.as_of):
            cal[following(date(y, m, 5))].append("loan")
            cal[following(date(y, m, 10))].append("ap_run")
            cal[following(date(y, m, 19))].append("vat")
            cal[following(date(y, m, 25))].append("ap_run")
            cal[preceding(date(y, m, 28))].append("payroll")
            cal[preceding(month_end(y, m))].append("bank_fees")
            if m in (1, 4, 7, 10):
                cal[following(date(y, m, 1))].append("rent")
            if m in (3, 6, 9, 12):
                cal[following(date(y, m, 15))].append("tax")
            cal[month_end(y, m)].append("month_close")
        self._ap_runs = sorted(d for d, tags in cal.items() if "ap_run" in tags)
        return cal

    # ---------------------------------------------------------------------- run
    def run(self) -> SimulationResult:
        cfg = self.cfg
        self._opening()
        for d in days(cfg.start, cfg.as_of):
            for idx, amount_fx, cleared in self._receipts_due.pop(d, []):
                self._receive(d, idx, amount_fx, cleared)
            for idx in self._writeoffs_due.pop(d, []):
                self._write_off(d, idx)
            if is_business_day(d):
                self._recent_cogs.append(self._sales(d))
                self._purchase_goods(d)
            for tag in self._calendar.get(d, []):
                getattr(self, f"_{tag}")(d)
        if cfg.as_of != month_end(cfg.as_of.year, cfg.as_of.month):
            self._book_stock_variation(cfg.as_of)
        self.result.inventory_eur = self.inventory
        return self.result

    def _opening(self) -> None:
        """Opening balance sheet, including the open receivables and payables migrated
        from the previous system (invoices issued before ``start`` and not yet settled).
        Without them the first months would show collections ramping up from zero."""
        cfg = self.cfg
        for d in days(cfg.start - timedelta(days=OPENING_LOOKBACK_DAYS), cfg.start):
            if d < cfg.start and is_business_day(d):
                self._sales(d, opening=True)
                self._purchase_goods(d, opening=True)
            if d < cfg.start and d == month_end(d.year, d.month):
                self._service_invoices(d, opening=True)
        open_ar = sum(i.gross_eur for i in self.result.ar_invoices)
        open_ap = sum(i.gross_eur for i in self.result.ap_invoices)

        cash = to_cents(cfg.opening_cash_eur)
        loan = to_cents(cfg.loan_outstanding_eur)
        capital = to_cents(cfg.opening_capital_eur)
        reserves = cash + self.inventory + open_ar - open_ap - loan - capital
        self.ledger.post(
            cfg.start,
            "AN",
            [
                Leg(coa.BANK, cash),
                Leg(coa.INVENTORY, self.inventory),
                Leg(coa.CUSTOMERS, open_ar),
                Leg(coa.SUPPLIERS, -open_ap),
                Leg(coa.BANK_LOAN, -loan),
                Leg(coa.CAPITAL, -capital),
                Leg(coa.RESERVES, -reserves),
            ],
            source_type="opening",
            source_id="AN-OPENING",
            description="Opening balances",
        )

    # ------------------------------------------------------------ order to cash
    def _sales(self, d: date, *, opening: bool = False) -> int:
        cfg = self.cfg
        factor = (
            SEASONALITY[d.month - 1]
            * WEEKDAY[d.weekday()]
            * (1 + cfg.annual_growth) ** self._years_since_start(d)
            * cfg.scale
        )
        distress = cfg.scenario.key_account_distress
        volume_drop_from = distress.start + timedelta(days=60)
        cogs = 0
        for seg, members, probs in self._segments:
            _, per_day, mean_invoice, _, _ = SEGMENTS[seg]
            n = int(self.rng.poisson(per_day * factor))
            if n == 0:
                continue
            picks = self.rng.choice(len(members), size=n, p=probs)
            mu = math.log(mean_invoice) - INVOICE_SIGMA**2 / 2
            amounts = self.rng.lognormal(mu, INVOICE_SIGMA, size=n)
            for pick, amount in zip(picks, amounts, strict=True):
                customer = members[int(pick)]
                if (
                    distress.enabled
                    and customer is self.key_account
                    and d >= volume_drop_from
                    and self.rng.random() < distress.volume_drop
                ):
                    continue
                net_eur = max(MIN_INVOICE_CENTS, round(float(amount) * 100))
                cogs += self._issue_invoice(d, customer, net_eur, opening=opening)
        return cogs

    def _issue_invoice(
        self, d: date, customer: Customer, list_price_eur: int, *, opening: bool = False
    ) -> int:
        """Book a sales invoice and return its cost of goods sold. With ``opening``, the
        invoice predates the period: it is kept as an open item only if it is still
        unpaid at ``start``, and it is carried in the opening entry instead of the VE
        journal."""
        rate = self.fx.rate(customer.currency, d)
        net_fx = eur_to_fx(list_price_eur, rate)
        vat_fx = apply_rate(net_fx, customer.vat_rate)
        inv = ArInvoice(
            invoice_id="",  # numbered once the invoice is kept
            customer_id=customer.customer_id,
            issue_date=d,
            due_date=d + timedelta(days=customer.payment_terms_days),
            currency=customer.currency,
            fx_rate=rate,
            net_fx=net_fx,
            vat_fx=vat_fx,
            net_eur=fx_to_eur(net_fx, rate),
            vat_eur=fx_to_eur(vat_fx, rate),
        )
        receipts, write_off = self._plan_collection(inv, customer)
        if opening:
            first_event = min([r[0] for r in receipts] + ([write_off] if write_off else []))
            if first_event < self.cfg.start:
                return 0  # settled (or partly settled) before the period: not an open item
            inv.invoice_id = self._next_id("INV", d.year)
        else:
            inv.invoice_id = self._next_id("INV", d.year)
            ccy = customer.currency
            self.ledger.post(
                d,
                "VE",
                [
                    Leg(coa.CUSTOMERS, inv.gross_eur, ccy, inv.gross_fx, rate),
                    Leg(coa.SALES_GOODS, -inv.net_eur, ccy, -inv.net_fx, rate),
                    Leg(coa.VAT_COLLECTED, -inv.vat_eur, ccy, -inv.vat_fx, rate),
                ],
                source_type="ar_invoice",
                source_id=inv.invoice_id,
                description=f"Invoice {inv.invoice_id} {customer.name}",
            )
            self._month_sales[(d.year, d.month)] += inv.net_eur
            self._vat_collected[(d.year, d.month)] += inv.vat_eur

        idx = len(self.result.ar_invoices)
        self.result.ar_invoices.append(inv)
        for pay_date, amount_fx, cleared in receipts:
            self._receipts_due[pay_date].append((idx, amount_fx, cleared))
        if write_off:
            self._writeoffs_due[write_off].append(idx)
        if opening:
            return 0

        noise = 1 + float(self.rng.normal(0, 0.03))
        cogs = round(inv.net_eur * self._cogs_ratio(d) * noise)
        self.inventory -= cogs
        return cogs

    def _plan_collection(
        self, inv: ArInvoice, customer: Customer
    ) -> tuple[list[tuple[date, int, int]], date | None]:
        """Decide when the customer will pay: (receipt date, amount in invoice currency,
        historical EUR cleared) instalments, or a write-off date for a default."""
        distress = self.cfg.scenario.key_account_distress
        distressed = (
            distress.enabled
            and customer is self.key_account
            and inv.issue_date >= distress.start - timedelta(days=30)
        )
        default_prob = customer.default_prob + (distress.default_prob if distressed else 0.0)
        if self.rng.random() < default_prob:
            return [], following(inv.due_date + timedelta(days=180))

        delay = float(self.rng.gamma(2.0, customer.mean_delay_days / 2)) - 3
        if distressed:
            delay += distress.extra_delay_days
        earliest = following(inv.issue_date + timedelta(days=1))
        pay_date = max(following(inv.due_date + timedelta(days=round(delay))), earliest)

        partial_prob = (
            distress.partial_payment_prob if distressed else (customer.partial_payment_prob)
        )
        if self.rng.random() < partial_prob:
            fx_parts = allocate(inv.gross_fx, [1, 1])
            eur_parts = allocate(inv.gross_eur, [1, 1])
            second = following(pay_date + timedelta(days=int(self.rng.integers(15, 46))))
            return [
                (pay_date, fx_parts[0], eur_parts[0]),
                (second, fx_parts[1], eur_parts[1]),
            ], None
        return [(pay_date, inv.gross_fx, inv.gross_eur)], None

    def _receive(self, d: date, idx: int, amount_fx: int, cleared_eur: int) -> None:
        inv = self.result.ar_invoices[idx]
        rate = self.fx.rate(inv.currency, d)
        received_eur = fx_to_eur(amount_fx, rate)
        receipt_id = self._next_id("RCP")
        customer = self._customers_by_id[inv.customer_id]
        tx_id = self._bank(
            d,
            "BQ",
            [
                Leg(coa.BANK, received_eur, inv.currency, amount_fx, rate),
                Leg(coa.CUSTOMERS, -cleared_eur, inv.currency, -amount_fx, inv.fx_rate),
                _fx_leg(cleared_eur - received_eur),
            ],
            source_type="ar_receipt",
            source_id=receipt_id,
            description=f"Receipt {inv.invoice_id}",
            counterparty=customer.name,
            category="customer_receipt",
        )
        inv.settled_eur += cleared_eur
        inv.received_fx += amount_fx
        self._month_receipts[(d.year, d.month)] += received_eur
        self.result.ar_receipts.append(
            ArReceipt(
                receipt_id,
                inv.invoice_id,
                inv.customer_id,
                d,
                inv.currency,
                amount_fx,
                rate,
                received_eur,
                cleared_eur,
                tx_id,
            )
        )

    def _write_off(self, d: date, idx: int) -> None:
        inv = self.result.ar_invoices[idx]
        remaining = inv.open_eur
        if remaining <= 0:
            return
        remaining_fx = inv.gross_fx - inv.received_fx
        self.ledger.post(
            d,
            "OD",
            [
                Leg(coa.BAD_DEBT, remaining),
                Leg(coa.CUSTOMERS, -remaining, inv.currency, -remaining_fx, inv.fx_rate),
            ],
            source_type="ar_write_off",
            source_id=inv.invoice_id,
            description=f"Bad debt write-off {inv.invoice_id}",
        )
        inv.settled_eur += remaining
        inv.written_off_eur = remaining
        inv.written_off_date = d

    # ---------------------------------------------------------- procure to pay
    def _purchase_goods(self, d: date, *, opening: bool = False) -> None:
        """Daily replenishment: replace what was sold and close a quarter of the gap to
        the inventory target, spread over a few goods suppliers."""
        daily_cogs = (
            sum(self._recent_cogs) / len(self._recent_cogs)
            if self._recent_cogs
            else self._cogs_estimate
        )
        target = daily_cogs * 252 * self.cfg.inventory_target_days / 365
        need = int(daily_cogs + (target - self.inventory) * 0.05)
        if opening:
            need = int(daily_cogs)
        if need <= 0:
            return
        members, probs = self._by_category["goods"]
        n = int(self.rng.integers(1, 5))
        picks = self.rng.choice(len(members), size=n, p=probs)
        shares = [float(x) for x in self.rng.dirichlet(np.ones(n))]
        for pick, amount in zip(picks, allocate(need, shares), strict=True):
            if amount > 0:
                inv = self._supplier_invoice(d, members[int(pick)], amount, opening=opening)
                if inv and not opening:
                    self.inventory += inv.net_eur

    def _supplier_invoice(
        self, d: date, supplier: Supplier, list_price_eur: int, *, opening: bool = False
    ) -> ApInvoice | None:
        """Book a supplier invoice. With ``opening``, keep it only if it was still unpaid
        at ``start`` (the first payment run pays everything already due)."""
        if opening and d + timedelta(days=supplier.payment_terms_days) < self.cfg.start:
            return None
        rate = self.fx.rate(supplier.currency, d)
        net_fx = eur_to_fx(list_price_eur, rate)
        vat_fx = apply_rate(net_fx, supplier.vat_rate)
        inv = ApInvoice(
            invoice_id=self._next_id("SIN", d.year),
            supplier_id=supplier.supplier_id,
            supplier_ref=f"{supplier.supplier_id[1:]}-{int(self.rng.integers(100000, 999999))}",
            invoice_date=d,
            due_date=d + timedelta(days=supplier.payment_terms_days),
            currency=supplier.currency,
            fx_rate=rate,
            net_fx=net_fx,
            vat_fx=vat_fx,
            net_eur=fx_to_eur(net_fx, rate),
            vat_eur=fx_to_eur(vat_fx, rate),
            expense_account=supplier.expense_account,
        )
        if not opening:
            ccy = supplier.currency
            self.ledger.post(
                d,
                "AC",
                [
                    Leg(supplier.expense_account, inv.net_eur, ccy, inv.net_fx, rate),
                    Leg(coa.VAT_DEDUCTIBLE, inv.vat_eur, ccy, inv.vat_fx, rate),
                    Leg(coa.SUPPLIERS, -inv.gross_eur, ccy, -inv.gross_fx, rate),
                ],
                source_type="ap_invoice",
                source_id=inv.invoice_id,
                description=f"Supplier invoice {inv.supplier_ref} {supplier.name}",
            )
            self._vat_deductible[(d.year, d.month)] += inv.vat_eur
        self._open_ap.append(len(self.result.ap_invoices))
        self.result.ap_invoices.append(inv)
        return inv

    def _ap_run(self, d: date) -> None:
        later = [r for r in self._ap_runs if r > d]
        horizon = later[0] if later else d + timedelta(days=15)
        suppliers = self._suppliers_by_id
        still_open: list[int] = []
        for idx in self._open_ap:
            inv = self.result.ap_invoices[idx]
            if inv.due_date >= horizon:
                still_open.append(idx)
                continue
            rate = self.fx.rate(inv.currency, d)
            paid_eur = fx_to_eur(inv.gross_fx, rate)
            payment_id = self._next_id("PAY")
            tx_id = self._bank(
                d,
                "BQ",
                [
                    Leg(coa.SUPPLIERS, inv.gross_eur, inv.currency, inv.gross_fx, inv.fx_rate),
                    Leg(coa.BANK, -paid_eur, inv.currency, -inv.gross_fx, rate),
                    _fx_leg(paid_eur - inv.gross_eur),
                ],
                source_type="ap_payment",
                source_id=payment_id,
                description=f"Payment {inv.invoice_id}",
                counterparty=suppliers[inv.supplier_id].name,
                category="supplier_payment",
            )
            inv.paid = True
            self.result.ap_payments.append(
                ApPayment(
                    payment_id,
                    inv.invoice_id,
                    inv.supplier_id,
                    d,
                    inv.currency,
                    inv.gross_fx,
                    rate,
                    paid_eur,
                    inv.gross_eur,
                    tx_id,
                )
            )
        self._open_ap = still_open

    # ---------------------------------------------------- recurring cash items
    def _payroll(self, d: date) -> None:
        cfg = self.cfg
        years = self._years_since_start(d)
        headcount = round(cfg.headcount * 1.03**years)
        raise_factor = (1 + cfg.annual_salary_raise) ** (d.year - cfg.start.year)
        salary = cfg.avg_monthly_salary_eur * raise_factor
        gross = to_cents(salary * headcount * (2 if d.month == 12 else 1))  # 13th month
        social = apply_rate(gross, cfg.social_charges_rate)
        self._bank(
            d,
            "PA",
            [
                Leg(coa.SALARIES, gross),
                Leg(coa.SOCIAL_CHARGES, social),
                Leg(coa.BANK, -(gross + social)),
            ],
            source_type="payroll",
            source_id=f"PAIE-{d:%Y-%m}",
            description=f"Payroll {d:%Y-%m} ({headcount} employees)",
            counterparty="Payroll and social contributions",
            category="payroll",
        )

    def _rent(self, d: date) -> None:
        indexation = Decimal("1.02") ** (d.year - self.cfg.start.year)
        net = to_cents(self.cfg.quarterly_rent_eur * indexation)
        vat = apply_rate(net, Decimal("0.20"))
        self._bank(
            d,
            "BQ",
            [Leg(coa.RENT, net), Leg(coa.VAT_DEDUCTIBLE, vat), Leg(coa.BANK, -(net + vat))],
            source_type="rent",
            source_id=f"LOYER-{d:%Y-%m}",
            description=f"Quarterly rent {d:%Y-%m}",
            counterparty="SCI Parc des Varennes",
            category="rent",
        )
        self._vat_deductible[(d.year, d.month)] += vat

    def _vat(self, d: date) -> None:
        prev = (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)
        collected = self._vat_collected.pop(prev, 0)
        deductible = self._vat_deductible.pop(prev, 0)
        if collected == 0 and deductible == 0:
            return
        self._bank(
            d,
            "BQ",
            [
                Leg(coa.VAT_COLLECTED, collected),
                Leg(coa.VAT_DEDUCTIBLE, -deductible),
                Leg(coa.BANK, deductible - collected),
            ],
            source_type="vat_return",
            source_id=f"TVA-{prev[0]}-{prev[1]:02d}",
            description=f"VAT return {prev[0]}-{prev[1]:02d}",
            counterparty="DGFiP",
            category="tax",
        )

    def _loan(self, d: date) -> None:
        if self.loan_outstanding <= 0:
            return
        interest = apply_rate(self.loan_outstanding, self.cfg.loan_rate / 12)
        principal = min(self._loan_annuity - interest, self.loan_outstanding)
        self._loan_payments_left -= 1
        if self._loan_payments_left <= 0:
            principal = self.loan_outstanding
        self.loan_outstanding -= principal
        self._bank(
            d,
            "BQ",
            [
                Leg(coa.BANK_LOAN, principal),
                Leg(coa.INTEREST, interest),
                Leg(coa.BANK, -(principal + interest)),
            ],
            source_type="loan_repayment",
            source_id=f"PRET-{d:%Y-%m}",
            description=f"Term loan instalment {d:%Y-%m}",
            counterparty="Banque Exemple",
            category="debt_service",
        )

    def _tax(self, d: date) -> None:
        trailing = sum(
            v
            for (y, m), v in self._month_sales.items()
            if 0 < (d.year - y) * 12 + (d.month - m) <= 12
        )
        instalment = round(trailing * 0.07 * 0.25 / 4)
        if instalment <= 0:
            return
        self._bank(
            d,
            "BQ",
            [Leg(coa.INCOME_TAX, instalment), Leg(coa.BANK, -instalment)],
            source_type="income_tax",
            source_id=f"IS-{d:%Y-%m}",
            description=f"Corporate income tax instalment {d:%Y-%m}",
            counterparty="DGFiP",
            category="tax",
        )

    def _bank_fees(self, d: date) -> None:
        fees = round(95_000 * self.cfg.scale) + round(
            self._month_receipts[(d.year, d.month)] * 0.0004
        )
        self._bank(
            d,
            "BQ",
            [Leg(coa.BANK_CHARGES, fees), Leg(coa.BANK, -fees)],
            source_type="bank_fees",
            source_id=f"FRAIS-{d:%Y-%m}",
            description=f"Bank fees {d:%Y-%m}",
            counterparty="Banque Exemple",
            category="bank_fees",
        )

    def _month_close(self, d: date) -> None:
        self._service_invoices(d)
        self._book_stock_variation(d)

    def _service_invoices(self, d: date, *, opening: bool = False) -> None:
        """Month-end invoices from freight, advisory, telecom and utility suppliers."""
        cfg = self.cfg
        month_sales = self._month_sales[(d.year, d.month)]
        if opening:
            month_sales = round(self._cogs_estimate / (1 - cfg.gross_margin) * 21)
        freight = apply_rate(month_sales, cfg.freight_rate_of_sales)
        noise = Decimal(str(round(1 + float(self.rng.normal(0, 0.03)), 4)))
        services = {
            "freight": freight,
            "professional_services": to_cents(cfg.monthly_fees_eur * noise),
            "telecom": to_cents(cfg.monthly_telecom_eur),
            "utilities": to_cents(cfg.monthly_utilities_eur * noise),
        }
        for category, amount in services.items():
            members, probs = self._by_category[category]
            if amount > 0:
                supplier = members[int(self.rng.choice(len(members), p=probs))]
                self._supplier_invoice(d, supplier, amount, opening=opening)

    def _book_stock_variation(self, d: date) -> None:
        variation = self.inventory - self._inventory_booked
        if variation == 0:
            return
        self.ledger.post(
            d,
            "OD",
            [Leg(coa.INVENTORY, variation), Leg(coa.STOCK_VARIATION, -variation)],
            source_type="stock_variation",
            source_id=f"STOCK-{d:%Y-%m}",
            description=f"Inventory variation {d:%Y-%m}",
        )
        self._inventory_booked = self.inventory


def simulate(cfg: SimulationConfig | None = None) -> SimulationResult:
    return Simulation(cfg or SimulationConfig()).run()

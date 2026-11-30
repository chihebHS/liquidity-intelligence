"""13-week cash forecast, receipts-and-disbursements method (what treasurers use).

The forecast is the sum of explainable components, each tagged so that a treasurer (or
an agent) can say *why* a week looks the way it does:

- ``open_ar``: each open sales invoice is collected at due date + the customer's observed
  payment delay (shrunk toward its segment). Invoices already later than usual are spread
  over the next two weeks; 90+ day overdue items are collected at the historical
  recovery rate.
- ``future_sales``: sales not yet invoiced, from a business-day sales model (seasonal or
  naive), turned into receipts with the empirical collection curve.
- ``open_ap``: open supplier invoices, paid at the payment run before their due date
  (policy: runs on the 10th and 25th).
- ``future_purchases``: purchases in proportion to forecast sales, paid by the same policy.
- ``recurring``: payroll, rent, loan instalments, VAT and corporate tax, bank fees on their
  contractual calendar, at their last observed amount.

No statistical package is needed: every number can be traced to an invoice or a rule.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

import numpy as np
import polars as pl

from liquidity.common.business_calendar import following, is_business_day, month_end, preceding
from liquidity.forecast.data import Snapshot

HORIZON_WEEKS = 13
HORIZON_DAYS = HORIZON_WEEKS * 7
CURVE_DAYS = 182
DELAY_SHRINKAGE = 5.0  # pseudo-observations of the segment mean in each customer's estimate
SalesModel = Literal["seasonal", "naive"]

CATEGORIES = (
    "customer_receipt",
    "supplier_payment",
    "payroll",
    "rent",
    "tax",
    "debt_service",
    "bank_fees",
)


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    extra_collection_delay_days: int = 0
    sales_factor: float = 1.0
    key_account_haircut: float = 0.0
    key_account_extra_delay_days: int = 0
    key_account_stops_buying: bool = False


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in (
        Scenario("base", "Observed payment behaviour and sales trend continue."),
        Scenario(
            "late_payers",
            "Every customer pays 10 days later than observed.",
            extra_collection_delay_days=10,
        ),
        Scenario("sales_down_15", "New sales 15% below the base forecast.", sales_factor=0.85),
        Scenario(
            "key_account_default",
            "The largest debtor pays half of its open invoices 60 days late, never pays the "
            "rest and stops ordering.",
            key_account_haircut=0.5,
            key_account_extra_delay_days=60,
            key_account_stops_buying=True,
        ),
    )
}


@dataclass
class Assumptions:
    """Parameters estimated at the origin, reported with the forecast."""

    sales_model: str
    sales_per_business_day_eur: float
    seasonal_index: dict[int, float]
    collection_curve_share: float  # share of a sales euro collected within CURVE_DAYS
    recovery_rate_90_plus: float
    purchases_to_sales_ratio: float
    supplier_terms_days: float
    key_account_id: str | None
    key_account_open_eur: float
    customer_delay_days: dict[str, float] = field(default_factory=dict)


@dataclass
class Forecast:
    origin: date
    scenario: Scenario
    events: pl.DataFrame  # date, category, component, amount_eur
    weekly: pl.DataFrame
    assumptions: Assumptions


def num(value: object, default: float = 0.0) -> float:
    """Polars aggregates are typed loosely; coerce to float (None -> default)."""
    return float(value) if isinstance(value, int | float) else default


def _days(start: date, n: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def _months(start: date, end: date) -> Iterator[tuple[int, int]]:
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _days_between(later: str, earlier: str) -> pl.Expr:
    return (pl.col(later) - pl.col(earlier)).dt.total_days()


# ----------------------------------------------------------------- estimates
def customer_delays(snap: Snapshot) -> tuple[dict[str, float], dict[str, float], float]:
    """Amount-weighted days paid after due date over the last 180 days, per customer
    (shrunk toward the segment mean), per segment, and overall."""
    recent = (
        snap.ar_receipts.filter(pl.col("receipt_date") > snap.origin - timedelta(days=180))
        .join(
            snap.ar_invoices.select("invoice_id", "customer_id", "segment", "due_date"),
            on="invoice_id",
        )
        .with_columns(late=_days_between("receipt_date", "due_date").cast(pl.Float64))
    )
    if recent.is_empty():
        return {}, {}, 0.0
    overall = num((recent["late"] * recent["cleared_eur"]).sum()) / num(
        recent["cleared_eur"].sum(), 1.0
    )
    seg = recent.group_by("segment").agg(
        ((pl.col("late") * pl.col("cleared_eur")).sum() / pl.col("cleared_eur").sum()).alias("d")
    )
    segment = dict(zip(seg["segment"], seg["d"], strict=True))
    cust = recent.group_by("customer_id", "segment").agg(
        ((pl.col("late") * pl.col("cleared_eur")).sum() / pl.col("cleared_eur").sum()).alias("d"),
        pl.len().alias("n"),
    )
    customer = {
        row["customer_id"]: (row["n"] * row["d"] + DELAY_SHRINKAGE * segment[row["segment"]])
        / (row["n"] + DELAY_SHRINKAGE)
        for row in cust.iter_rows(named=True)
    }
    return customer, segment, overall


def recovery_rate_90_plus(snap: Snapshot) -> float:
    """Share of the value of invoices that reached 90 days overdue that was eventually
    collected, measured on invoices old enough to know the outcome."""
    lo, hi = snap.origin - timedelta(days=540), snap.origin - timedelta(days=270)
    inv = snap.ar_invoices.filter(pl.col("due_date").is_between(lo, hi))
    if inv.is_empty():
        return 0.5
    late = snap.ar_receipts.join(
        inv.select("invoice_id", "due_date"), on="invoice_id"
    ).with_columns(days=_days_between("receipt_date", "due_date"))
    after_90 = (
        late.filter(pl.col("days") > 90)
        .group_by("invoice_id")
        .agg(pl.col("cleared_eur").sum().alias("late_cleared"))
    )
    before_90 = (
        late.filter(pl.col("days") <= 90)
        .group_by("invoice_id")
        .agg(pl.col("cleared_eur").sum().alias("early_cleared"))
    )
    reached = (
        inv.join(before_90, on="invoice_id", how="left")
        .join(after_90, on="invoice_id", how="left")
        .with_columns(remaining_at_90=pl.col("gross_eur") - pl.col("early_cleared").fill_null(0.0))
        .filter(pl.col("remaining_at_90") > 0.005)
    )
    exposure = float(reached["remaining_at_90"].sum())
    if exposure <= 0:
        return 0.5
    return min(1.0, float(reached["late_cleared"].fill_null(0.0).sum()) / exposure)


def collection_curve(snap: Snapshot) -> np.ndarray:
    """Share of an invoiced euro collected k days after issue (k = 0..CURVE_DAYS-1),
    from invoices issued 6 to 18 months before the origin (outcome fully observed)."""
    lo = snap.origin - timedelta(days=365 + CURVE_DAYS)
    hi = snap.origin - timedelta(days=CURVE_DAYS)
    inv = snap.ar_invoices.filter(pl.col("issue_date").is_between(lo, hi))
    curve = np.zeros(CURVE_DAYS)
    total = float(inv["gross_eur"].sum()) if not inv.is_empty() else 0.0
    if total <= 0:
        curve[60] = 1.0  # no history: everything collected after 60 days
        return curve
    lags = (
        snap.ar_receipts.join(inv.select("invoice_id", "issue_date"), on="invoice_id")
        .with_columns(lag=_days_between("receipt_date", "issue_date"))
        .filter(pl.col("lag") < CURVE_DAYS)
        .group_by("lag")
        .agg(pl.col("cleared_eur").sum())
    )
    for lag, amount in lags.iter_rows():
        curve[int(lag)] += amount / total
    return curve


def daily_sales(snap: Snapshot) -> pl.DataFrame:
    """Gross invoiced sales per business day up to the origin (zeros included)."""
    start = snap.origin - timedelta(days=730)
    days = [d for d in _days(start, 731) if is_business_day(d)]
    sales = snap.ar_invoices.group_by("issue_date").agg(pl.col("gross_eur").sum())
    return (
        pl.DataFrame({"day": days})
        .join(sales.rename({"issue_date": "day"}), on="day", how="left")
        .with_columns(pl.col("gross_eur").fill_null(0.0), month=pl.col("day").dt.month())
    )


def seasonal_index(history: pl.DataFrame, origin: date) -> dict[int, float]:
    """Sales per business day of each calendar month over the last 12 complete months,
    relative to their average. Flat (1.0) without a full year of history."""
    last_full = origin.replace(day=1) - timedelta(days=1)
    first = (last_full.replace(day=1) - timedelta(days=330)).replace(day=1)
    year = history.filter(pl.col("day").is_between(first, last_full))
    by_month = year.group_by("month").agg(pl.col("gross_eur").mean().alias("per_bd"))
    if by_month.height < 12 or num(by_month["per_bd"].mean()) <= 0:
        return {m: 1.0 for m in range(1, 13)}
    mean = num(by_month["per_bd"].mean(), 1.0)
    return {int(m): float(v) / mean for m, v in by_month.iter_rows()}


def sales_forecast(
    snap: Snapshot, model: SalesModel
) -> tuple[dict[date, float], float, dict[int, float]]:
    """Gross sales per future business day."""
    history = daily_sales(snap)
    recent = history.filter(pl.col("day") > snap.origin - timedelta(days=91))
    index = (
        seasonal_index(history, snap.origin)
        if model == "seasonal"
        else {m: 1.0 for m in range(1, 13)}
    )
    level = num(
        recent.with_columns(
            adj=pl.col("gross_eur") / pl.col("month").replace_strict(index, default=1.0)
        )["adj"].mean()
        or 0.0
    )
    future = {
        d: level * index[d.month]
        for d in _days(snap.origin + timedelta(days=1), HORIZON_DAYS)
        if is_business_day(d)
    }
    return future, level, index


# ------------------------------------------------------------------ components
def _payment_run_dates(origin: date, until: date) -> list[date]:
    runs = sorted(
        {
            following(date(y, m, day))
            for y, m in _months(origin, until + timedelta(days=31))
            for day in (10, 25)
        }
    )
    return [r for r in runs if r > origin]


def _paid_at_run(due: date, runs: list[date]) -> date:
    """Policy: an invoice is paid at the last run before its due date, i.e. at the first
    run whose next run would be too late."""
    for current, nxt in zip(runs, [*runs[1:], runs[-1] + timedelta(days=15)], strict=True):
        if due < nxt:
            return current
    return runs[-1]


def _event(day: date, category: str, component: str, amount: float) -> dict[str, object]:
    return {"date": day, "category": category, "component": component, "amount_eur": amount}


def build_forecast(snap: Snapshot, scenario: Scenario, model: SalesModel = "seasonal") -> Forecast:
    origin = snap.origin
    end = origin + timedelta(days=HORIZON_DAYS)
    events: list[dict[str, object]] = []

    # --- receivables already invoiced
    delays, seg_delays, overall_delay = customer_delays(snap)
    recovery = recovery_rate_90_plus(snap)
    exposure = (
        snap.open_ar.group_by("customer_id")
        .agg(pl.col("open_eur").sum())
        .sort("open_eur", descending=True)
    )
    key_id = exposure["customer_id"][0] if exposure.height else None
    key_open = float(exposure["open_eur"][0]) if exposure.height else 0.0
    for row in snap.open_ar.iter_rows(named=True):
        is_key = row["customer_id"] == key_id
        delay = delays.get(row["customer_id"], seg_delays.get(row["segment"], overall_delay))
        delay += scenario.extra_collection_delay_days
        amount = row["open_eur"]
        overdue = (origin - row["due_date"]).days
        if overdue > 90:
            dates, amount = [origin + timedelta(days=30)], amount * recovery
        else:
            expected = row["due_date"] + timedelta(days=round(delay))
            # already later than this customer usually pays: spread over the next 2 weeks
            dates = [expected] if expected > origin else _days(origin + timedelta(days=1), 14)
        if is_key and scenario.key_account_haircut:
            amount *= 1 - scenario.key_account_haircut
            dates = [d + timedelta(days=scenario.key_account_extra_delay_days) for d in dates]
        for d in dates:
            day = following(d)
            if day <= end and amount > 0:
                events.append(_event(day, "customer_receipt", "open_ar", amount / len(dates)))

    # --- sales not yet invoiced, collected along the empirical curve
    sales, level, index = sales_forecast(snap, model)
    factor = scenario.sales_factor
    if scenario.key_account_stops_buying and key_id:
        recent = snap.ar_invoices.filter(pl.col("issue_date") > origin - timedelta(days=91))
        total = float(recent["gross_eur"].sum()) or 1.0
        key_sales = float(recent.filter(pl.col("customer_id") == key_id)["gross_eur"].sum())
        factor *= 1 - key_sales / total
    curve = collection_curve(snap)
    receipts = np.zeros(HORIZON_DAYS + 1)
    for day, amount in sales.items():
        offset = (day - origin).days
        span = min(CURVE_DAYS, HORIZON_DAYS + 1 - offset)
        receipts[offset : offset + span] += amount * factor * curve[:span]
    for idx in np.nonzero(receipts > 0)[0]:
        day = following(origin + timedelta(days=int(idx)))
        if day <= end:
            events.append(_event(day, "customer_receipt", "future_sales", float(receipts[idx])))

    # --- payables already received, then future purchases, paid at payment runs
    runs = _payment_run_dates(origin, end + timedelta(days=90))
    for row in snap.open_ap.iter_rows(named=True):
        pay = _paid_at_run(row["due_date"], runs)
        if pay <= end:
            events.append(_event(pay, "supplier_payment", "open_ap", -row["gross_eur"]))
    window = origin - timedelta(days=91)
    recent_ap = snap.ap_invoices.filter(pl.col("invoice_date") > window)
    recent_ar = snap.ar_invoices.filter(pl.col("issue_date") > window)
    ratio = float(recent_ap["gross_eur"].sum()) / (float(recent_ar["gross_eur"].sum()) or 1.0)
    terms = float(
        recent_ap.select(
            (_days_between("due_date", "invoice_date") * pl.col("gross_eur")).sum()
            / pl.col("gross_eur").sum()
        ).item()
        or 45.0
    )
    for day, amount in sales.items():
        pay = _paid_at_run(day + timedelta(days=round(terms)), runs)
        if pay <= end:
            events.append(
                _event(
                    pay,
                    "supplier_payment",
                    "future_purchases",
                    -amount * scenario.sales_factor * ratio,
                )
            )

    events += recurring_items(snap, end)

    frame = pl.DataFrame(
        events,
        schema={
            "date": pl.Date,
            "category": pl.String,
            "component": pl.String,
            "amount_eur": pl.Float64,
        },
    )
    assumptions = Assumptions(
        sales_model=model,
        sales_per_business_day_eur=level,
        seasonal_index=index,
        collection_curve_share=float(curve.sum()),
        recovery_rate_90_plus=recovery,
        purchases_to_sales_ratio=ratio,
        supplier_terms_days=terms,
        key_account_id=key_id,
        key_account_open_eur=key_open,
        customer_delay_days=delays,
    )
    return Forecast(origin, scenario, frame, weekly(frame, snap), assumptions)


def recurring_items(snap: Snapshot, end: date) -> list[dict[str, object]]:
    """Contractual and statutory flows on their calendar, at the last observed amount."""
    bank = snap.bank.sort("value_date")
    origin = snap.origin

    def last(prefix: str, *, exclude_december: bool = False) -> float | None:
        rows = bank.filter(pl.col("reference").str.starts_with(prefix))
        if exclude_december:
            rows = rows.filter(pl.col("value_date").dt.month() != 12)
        return float(rows["amount_eur"][-1]) if rows.height else None

    def mean_last(prefix: str, n: int) -> float | None:
        rows = bank.filter(pl.col("reference").str.starts_with(prefix)).tail(n)
        return num(rows["amount_eur"].mean()) if rows.height else None

    payroll = last("PAIE-", exclude_december=True)
    december_ratio = 1.0
    dec = bank.filter(
        pl.col("reference").str.starts_with("PAIE-")
        & (pl.col("value_date").dt.month().is_in([11, 12]))
    )
    if dec.height >= 2:
        last_dec = dec.filter(pl.col("value_date").dt.month() == 12).tail(1)
        if last_dec.height:
            nov = dec.filter(
                (pl.col("value_date").dt.month() == 11)
                & (pl.col("value_date").dt.year() == last_dec["value_date"][0].year)
            )
            if nov.height:
                december_ratio = float(last_dec["amount_eur"][0]) / float(nov["amount_eur"][0])

    schedule: list[tuple[date, str, float | None]] = []
    for y, m in _months(origin, end):
        if payroll is not None:
            schedule.append(
                (
                    preceding(date(y, m, 28)),
                    "payroll",
                    payroll * (december_ratio if m == 12 else 1.0),
                )
            )
        schedule.append((following(date(y, m, 5)), "debt_service", last("PRET-")))
        schedule.append((following(date(y, m, 19)), "tax", mean_last("TVA-", 3)))
        schedule.append((preceding(month_end(y, m)), "bank_fees", last("FRAIS-")))
        if m in (1, 4, 7, 10):
            schedule.append((following(date(y, m, 1)), "rent", last("LOYER-")))
        if m in (3, 6, 9, 12):
            schedule.append((following(date(y, m, 15)), "tax", last("IS-")))
    return [
        _event(day, category, "recurring", amount)
        for day, category, amount in schedule
        if amount is not None and origin < day <= end
    ]


def weekly(events: pl.DataFrame, snap: Snapshot) -> pl.DataFrame:
    """Aggregate events into 13 weeks after the origin, with the cash walk."""
    origin = snap.origin
    weeks = pl.DataFrame(
        {
            "week": list(range(1, HORIZON_WEEKS + 1)),
            "week_start": [origin + timedelta(days=7 * k + 1) for k in range(HORIZON_WEEKS)],
            "week_end": [origin + timedelta(days=7 * (k + 1)) for k in range(HORIZON_WEEKS)],
        }
    )
    tagged = events.with_columns(
        week=((pl.col("date") - pl.lit(origin)).dt.total_days() - 1) // 7 + 1
    )
    pivot = (
        tagged.group_by("week", "category")
        .agg(pl.col("amount_eur").sum())
        .pivot(on="category", index="week", values="amount_eur")
    )
    for c in CATEGORIES:
        if c not in pivot.columns:
            pivot = pivot.with_columns(pl.lit(0.0).alias(c))
    out = (
        weeks.join(pivot.select("week", *CATEGORIES), on="week", how="left")
        .with_columns([pl.col(c).fill_null(0.0) for c in CATEGORIES])
        .with_columns(net_flow_eur=pl.sum_horizontal(*CATEGORIES))
        .with_columns(closing_cash_eur=snap.cash_eur + pl.col("net_flow_eur").cum_sum())
        .with_columns(
            opening_cash_eur=pl.col("closing_cash_eur") - pl.col("net_flow_eur"),
            liquidity_eur=pl.col("closing_cash_eur") + snap.rcf_undrawn_eur,
        )
    )
    return out.rename({c: f"{c}_eur" for c in CATEGORIES})

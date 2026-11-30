"""Point-in-time views of the treasury data.

The forecaster must only see what a treasurer knew at the forecast date (the *origin*):
invoices issued by then, payments received by then, the bank balance that evening.
``History`` loads the full extract once; ``as_of(origin)`` returns that knowledge,
which is what makes backtests honest (no look-ahead).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import polars as pl

from liquidity.common.config import Settings
from liquidity.common.sql import connect

QUERIES = {
    "ar_invoices": """
        SELECT i.invoice_id, i.customer_id, c.segment, i.issue_date, i.due_date,
               CAST(i.gross_amount_eur AS FLOAT) AS gross_eur, i.written_off_date
        FROM staging.stg_erp__ar_invoices i
        JOIN staging.stg_erp__customers c ON c.customer_id = i.customer_id""",
    "ar_receipts": """
        SELECT invoice_id, receipt_date, CAST(cleared_amount_eur AS FLOAT) AS cleared_eur,
               CAST(amount_eur AS FLOAT) AS amount_eur
        FROM staging.stg_erp__ar_receipts""",
    "ap_invoices": """
        SELECT invoice_id, supplier_id, invoice_date, due_date,
               CAST(gross_amount_eur AS FLOAT) AS gross_eur
        FROM staging.stg_erp__ap_invoices""",
    "ap_payments": """
        SELECT invoice_id, payment_date, CAST(amount_eur AS FLOAT) AS amount_eur
        FROM staging.stg_erp__ap_payments""",
    "bank": """
        SELECT value_date, CAST(amount_eur AS FLOAT) AS amount_eur, cash_category, reference
        FROM staging.stg_erp__bank_transactions""",
    "facts": """
        SELECT e.extract_id, e.as_of_date,
               (SELECT CAST(SUM(opening_balance_eur) AS FLOAT)
                  FROM staging.stg_erp__bank_accounts) AS opening_cash_eur,
               (SELECT MIN(opening_date) FROM staging.stg_erp__bank_accounts) AS opening_date,
               (SELECT CAST(SUM(undrawn_eur) AS FLOAT) FROM staging.stg_erp__credit_facilities
                 WHERE facility_type = 'revolving_credit_facility') AS rcf_undrawn_eur
        FROM staging.stg_erp__current_extract e""",
}


def _frame(cursor: Any, sql: str) -> pl.DataFrame:
    cursor.execute(sql)
    columns = [d[0] for d in cursor.description]
    rows = [tuple(r) for r in cursor.fetchall()]
    return pl.DataFrame(rows, schema=columns, orient="row", infer_schema_length=None)


@dataclass(frozen=True)
class Snapshot:
    """What was known at ``origin`` (end of day)."""

    origin: date
    open_ar: pl.DataFrame  # invoice_id, customer_id, segment, issue_date, due_date, open_eur
    ar_invoices: pl.DataFrame  # issued <= origin
    ar_receipts: pl.DataFrame  # received <= origin
    open_ap: pl.DataFrame  # invoice_id, due_date, gross_eur
    ap_invoices: pl.DataFrame
    ap_payments: pl.DataFrame
    bank: pl.DataFrame  # value_date <= origin
    cash_eur: float
    rcf_undrawn_eur: float


@dataclass
class History:
    extract_id: str
    as_of: date
    opening_date: date
    opening_cash_eur: float
    rcf_undrawn_eur: float
    ar_invoices: pl.DataFrame
    ar_receipts: pl.DataFrame
    ap_invoices: pl.DataFrame
    ap_payments: pl.DataFrame
    bank: pl.DataFrame

    @classmethod
    def load(cls, settings: Settings) -> History:
        with connect(settings) as conn:
            cur = conn.cursor()
            frames = {name: _frame(cur, sql) for name, sql in QUERIES.items()}
        facts = frames.pop("facts").row(0, named=True)
        return cls(
            extract_id=facts["extract_id"],
            as_of=facts["as_of_date"],
            opening_date=facts["opening_date"],
            opening_cash_eur=facts["opening_cash_eur"],
            rcf_undrawn_eur=facts["rcf_undrawn_eur"] or 0.0,
            **frames,
        )

    @classmethod
    def from_simulation(cls, result: Any) -> History:
        """Build the same history straight from an ERP simulation (tests, notebooks):
        no warehouse needed, and the simulator is the ground truth."""
        cfg = result.config
        segments = {c.customer_id: c.segment for c in result.customers}

        def eur(cents: int) -> float:
            return cents / 100

        return cls(
            extract_id=f"simulation-seed{cfg.seed}",
            as_of=cfg.as_of,
            opening_date=cfg.start,
            opening_cash_eur=float(cfg.opening_cash_eur),
            rcf_undrawn_eur=float(cfg.rcf_limit_eur),
            ar_invoices=pl.DataFrame(
                [
                    (
                        i.invoice_id,
                        i.customer_id,
                        segments[i.customer_id],
                        i.issue_date,
                        i.due_date,
                        eur(i.gross_eur),
                        i.written_off_date,
                    )
                    for i in result.ar_invoices
                ],
                schema={
                    "invoice_id": pl.String,
                    "customer_id": pl.String,
                    "segment": pl.String,
                    "issue_date": pl.Date,
                    "due_date": pl.Date,
                    "gross_eur": pl.Float64,
                    "written_off_date": pl.Date,
                },
                orient="row",
            ),
            ar_receipts=pl.DataFrame(
                [
                    (r.invoice_id, r.receipt_date, eur(r.cleared_eur), eur(r.amount_eur))
                    for r in result.ar_receipts
                ],
                schema={
                    "invoice_id": pl.String,
                    "receipt_date": pl.Date,
                    "cleared_eur": pl.Float64,
                    "amount_eur": pl.Float64,
                },
                orient="row",
            ),
            ap_invoices=pl.DataFrame(
                [
                    (i.invoice_id, i.supplier_id, i.invoice_date, i.due_date, eur(i.gross_eur))
                    for i in result.ap_invoices
                ],
                schema={
                    "invoice_id": pl.String,
                    "supplier_id": pl.String,
                    "invoice_date": pl.Date,
                    "due_date": pl.Date,
                    "gross_eur": pl.Float64,
                },
                orient="row",
            ),
            ap_payments=pl.DataFrame(
                [(p.invoice_id, p.payment_date, eur(p.amount_eur)) for p in result.ap_payments],
                schema={"invoice_id": pl.String, "payment_date": pl.Date, "amount_eur": pl.Float64},
                orient="row",
            ),
            bank=pl.DataFrame(
                [
                    (t.value_date, eur(t.amount_eur), t.category, t.reference)
                    for t in result.bank_transactions
                ],
                schema={
                    "value_date": pl.Date,
                    "amount_eur": pl.Float64,
                    "cash_category": pl.String,
                    "reference": pl.String,
                },
                orient="row",
            ),
        )

    def snapshot(self, origin: date) -> Snapshot:
        if origin > self.as_of:
            raise ValueError(f"origin {origin} is after the extract date {self.as_of}")
        inv = self.ar_invoices.filter(pl.col("issue_date") <= origin)
        rec = self.ar_receipts.filter(pl.col("receipt_date") <= origin)
        cleared = rec.group_by("invoice_id").agg(pl.col("cleared_eur").sum())
        open_ar = (
            inv.join(cleared, on="invoice_id", how="left")
            .with_columns(
                written_off=pl.col("written_off_date").is_not_null()
                & (pl.col("written_off_date") <= origin)
            )
            .with_columns(
                open_eur=pl.when(pl.col("written_off"))
                .then(0.0)
                .otherwise(pl.col("gross_eur") - pl.col("cleared_eur").fill_null(0.0))
            )
            .filter(pl.col("open_eur") > 0.005)
            .select("invoice_id", "customer_id", "segment", "issue_date", "due_date", "open_eur")
        )
        ap_inv = self.ap_invoices.filter(pl.col("invoice_date") <= origin)
        ap_pay = self.ap_payments.filter(pl.col("payment_date") <= origin)
        open_ap = ap_inv.join(ap_pay.select("invoice_id"), on="invoice_id", how="anti")
        bank = self.bank.filter(pl.col("value_date") <= origin)
        cash = self.opening_cash_eur + float(bank["amount_eur"].sum())
        return Snapshot(
            origin=origin,
            open_ar=open_ar,
            ar_invoices=inv,
            ar_receipts=rec,
            open_ap=open_ap.select("invoice_id", "due_date", "gross_eur"),
            ap_invoices=ap_inv,
            ap_payments=ap_pay,
            bank=bank,
            cash_eur=cash,
            rcf_undrawn_eur=self.rcf_undrawn_eur,
        )

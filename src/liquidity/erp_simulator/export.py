"""Write a simulation as an ERP extract: one UTF-8 CSV per table plus ``manifest.json``
(row counts, SHA-256 checksums, schema version). The ingestion layer verifies the
manifest before loading anything, as it would with a real ERP export."""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from liquidity.erp_simulator import chart as coa
from liquidity.erp_simulator.engine import BANK_ACCOUNT_ID, SimulationResult
from liquidity.erp_simulator.money import fmt, to_cents

SCHEMA_VERSION = "1.0.0"
SOURCE_SYSTEM = "arvel-erp"

Row = Sequence[Any]


def _d(value: date | None) -> str:
    return value.isoformat() if value else ""


def _tables(r: SimulationResult) -> dict[str, tuple[list[str], Iterable[Row]]]:
    cfg = r.config
    as_of = cfg.as_of

    def ar_status(settled: int, gross: int, written_off: int) -> str:
        if written_off:
            return "written_off"
        if settled == gross:
            return "paid"
        return "partially_paid" if settled else "open"

    return {
        "chart_of_accounts": (
            ["account_number", "account_name", "statement", "category", "normal_balance"],
            ((a.number, a.name, a.statement, a.category, a.normal_balance) for a in coa.ACCOUNTS),
        ),
        "customers": (
            [
                "customer_id",
                "customer_name",
                "country",
                "currency",
                "segment",
                "payment_terms_days",
                "credit_limit_eur",
                "vat_rate",
            ],
            (
                (
                    c.customer_id,
                    c.name,
                    c.country,
                    c.currency,
                    c.segment,
                    c.payment_terms_days,
                    fmt(to_cents(c.credit_limit_eur)),
                    str(c.vat_rate),
                )
                for c in r.customers
            ),
        ),
        "suppliers": (
            [
                "supplier_id",
                "supplier_name",
                "country",
                "currency",
                "category",
                "payment_terms_days",
                "vat_rate",
            ],
            (
                (
                    s.supplier_id,
                    s.name,
                    s.country,
                    s.currency,
                    s.category,
                    s.payment_terms_days,
                    str(s.vat_rate),
                )
                for s in r.suppliers
            ),
        ),
        "ar_invoices": (
            [
                "invoice_id",
                "customer_id",
                "issue_date",
                "due_date",
                "currency",
                "net_amount",
                "vat_amount",
                "gross_amount",
                "fx_rate",
                "net_amount_eur",
                "vat_amount_eur",
                "gross_amount_eur",
                "status",
                "written_off_date",
                "written_off_amount_eur",
            ],
            (
                (
                    i.invoice_id,
                    i.customer_id,
                    _d(i.issue_date),
                    _d(i.due_date),
                    i.currency,
                    fmt(i.net_fx),
                    fmt(i.vat_fx),
                    fmt(i.gross_fx),
                    str(i.fx_rate),
                    fmt(i.net_eur),
                    fmt(i.vat_eur),
                    fmt(i.gross_eur),
                    ar_status(i.settled_eur, i.gross_eur, i.written_off_eur),
                    _d(i.written_off_date),
                    fmt(i.written_off_eur) if i.written_off_eur else "",
                )
                for i in r.ar_invoices
            ),
        ),
        "ar_receipts": (
            [
                "receipt_id",
                "invoice_id",
                "customer_id",
                "receipt_date",
                "currency",
                "amount",
                "fx_rate",
                "amount_eur",
                "cleared_amount_eur",
                "bank_tx_id",
            ],
            (
                (
                    p.receipt_id,
                    p.invoice_id,
                    p.customer_id,
                    _d(p.receipt_date),
                    p.currency,
                    fmt(p.amount_fx),
                    str(p.fx_rate),
                    fmt(p.amount_eur),
                    fmt(p.cleared_eur),
                    p.bank_tx_id,
                )
                for p in r.ar_receipts
            ),
        ),
        "ap_invoices": (
            [
                "invoice_id",
                "supplier_id",
                "supplier_invoice_ref",
                "invoice_date",
                "due_date",
                "currency",
                "net_amount",
                "vat_amount",
                "gross_amount",
                "fx_rate",
                "net_amount_eur",
                "vat_amount_eur",
                "gross_amount_eur",
                "expense_account",
                "status",
            ],
            (
                (
                    i.invoice_id,
                    i.supplier_id,
                    i.supplier_ref,
                    _d(i.invoice_date),
                    _d(i.due_date),
                    i.currency,
                    fmt(i.net_fx),
                    fmt(i.vat_fx),
                    fmt(i.gross_fx),
                    str(i.fx_rate),
                    fmt(i.net_eur),
                    fmt(i.vat_eur),
                    fmt(i.gross_eur),
                    i.expense_account,
                    "paid" if i.paid else "open",
                )
                for i in r.ap_invoices
            ),
        ),
        "ap_payments": (
            [
                "payment_id",
                "invoice_id",
                "supplier_id",
                "payment_date",
                "currency",
                "amount",
                "fx_rate",
                "amount_eur",
                "cleared_amount_eur",
                "bank_tx_id",
            ],
            (
                (
                    p.payment_id,
                    p.invoice_id,
                    p.supplier_id,
                    _d(p.payment_date),
                    p.currency,
                    fmt(p.amount_fx),
                    str(p.fx_rate),
                    fmt(p.amount_eur),
                    fmt(p.cleared_eur),
                    p.bank_tx_id,
                )
                for p in r.ap_payments
            ),
        ),
        "gl_entries": (
            [
                "entry_id",
                "line_no",
                "posting_date",
                "journal_code",
                "account_number",
                "debit_eur",
                "credit_eur",
                "currency",
                "amount_fx",
                "fx_rate",
                "source_type",
                "source_id",
                "description",
            ],
            (
                (
                    g.entry_id,
                    g.line_no,
                    _d(g.posting_date),
                    g.journal,
                    g.account,
                    fmt(g.debit_eur),
                    fmt(g.credit_eur),
                    g.currency,
                    fmt(g.amount_fx),
                    str(g.fx_rate),
                    g.source_type,
                    g.source_id,
                    g.description,
                )
                for g in r.ledger.lines
            ),
        ),
        "bank_accounts": (
            ["bank_account_id", "bank_name", "currency", "opening_date", "opening_balance_eur"],
            [
                (
                    BANK_ACCOUNT_ID,
                    "Banque Exemple",
                    "EUR",
                    _d(cfg.start),
                    fmt(to_cents(cfg.opening_cash_eur)),
                )
            ],
        ),
        "bank_transactions": (
            [
                "bank_tx_id",
                "bank_account_id",
                "value_date",
                "amount_eur",
                "counterparty",
                "reference",
                "description",
                "category",
            ],
            (
                (
                    t.bank_tx_id,
                    BANK_ACCOUNT_ID,
                    _d(t.value_date),
                    fmt(t.amount_eur),
                    t.counterparty,
                    t.reference,
                    t.description,
                    t.category,
                )
                for t in r.bank_transactions
            ),
        ),
        "fx_rates": (
            ["rate_date", "currency", "rate_per_eur"],
            (
                (_d(d), ccy, str(rate))
                for ccy, series in sorted(r.fx.published.items())
                for d, rate in sorted(series.items())
            ),
        ),
        "credit_facilities": (
            [
                "facility_id",
                "facility_type",
                "lender",
                "currency",
                "limit_eur",
                "drawn_eur",
                "interest_rate",
                "commitment_fee_bps",
                "maturity_date",
                "as_of",
            ],
            [
                (
                    "TL-2021-01",
                    "term_loan",
                    "Banque Exemple",
                    "EUR",
                    fmt(to_cents(cfg.loan_outstanding_eur)),
                    fmt(-r.ledger.balance(coa.BANK_LOAN)),
                    str(cfg.loan_rate),
                    0,
                    _d(_add_months(cfg.start, cfg.loan_remaining_months)),
                    _d(as_of),
                ),
                (
                    "RCF-2023-01",
                    "revolving_credit_facility",
                    "Banque Exemple",
                    "EUR",
                    fmt(to_cents(cfg.rcf_limit_eur)),
                    fmt(0),
                    "EURIBOR3M+1.50%",
                    35,
                    _d(cfg.rcf_maturity),
                    _d(as_of),
                ),
            ],
        ),
    }


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def write_extract(result: SimulationResult, out_dir: Path | str) -> Path:
    """Write the extract under ``out_dir/<as_of>/`` and return that directory."""
    target = Path(out_dir) / result.config.as_of.isoformat()
    target.mkdir(parents=True, exist_ok=True)
    tables: dict[str, dict[str, Any]] = {}
    for name, (header, rows) in _tables(result).items():
        path = target / f"{name}.csv"
        count = 0
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(header)
            for row in rows:
                writer.writerow(row)
                count += 1
        tables[name] = {
            "file": path.name,
            "rows": count,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "columns": header,
        }
    cfg = result.config
    manifest = {
        "source_system": SOURCE_SYSTEM,
        "company": cfg.company_name,
        "schema_version": SCHEMA_VERSION,
        "extract_id": f"{SOURCE_SYSTEM}-{cfg.as_of.isoformat()}-seed{cfg.seed}",
        "as_of": cfg.as_of.isoformat(),
        "period_start": cfg.start.isoformat(),
        "functional_currency": "EUR",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "generator": {"seed": cfg.seed, "scale": cfg.scale},
        "tables": tables,
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=_json_default), encoding="utf-8"
    )
    return target


def _json_default(value: object) -> str:
    if isinstance(value, Decimal | date):
        return str(value)
    raise TypeError(type(value).__name__)

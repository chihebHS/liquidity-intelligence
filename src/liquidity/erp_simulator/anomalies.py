"""Inject realistic data-quality defects into an extract, to exercise the quarantine.

Real ERP exports contain re-sent rows, blank mandatory fields, wrong number formats,
orphan references and impossible dates. This rewrites a few tables of an extract
directory with such defects and refreshes the manifest (the defects are in the data the
source system shipped, not a transport corruption), then returns what was injected so
tests can assert that every defect is caught.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np

TABLES = ("ar_invoices", "ap_invoices", "ar_receipts", "bank_transactions", "customers")


def _defects(table: str) -> list[str]:
    common = ["duplicate_row", "blank_required", "bad_number"]
    specific = {
        "ar_invoices": ["orphan_customer", "due_before_issue", "bad_currency", "future_date"],
        "ap_invoices": ["orphan_supplier", "gross_mismatch"],
        "ar_receipts": ["orphan_invoice", "zero_amount"],
        "bank_transactions": ["bad_date"],
        "customers": ["bad_country"],
    }
    return common + specific.get(table, [])


def _apply(defect: str, row: dict[str, str], as_of: str) -> dict[str, str] | None:
    r = dict(row)
    key = next(iter(r))  # first column is the identifier in every table
    if defect == "blank_required":
        r[key if len(r) < 3 else list(r)[1]] = ""
    elif defect == "bad_number":
        money = next(c for c in r if c.startswith(("amount", "net_amount", "credit_limit")))
        r[money] = r[money].replace(".", ",")  # decimal comma from a localised export
    elif defect == "orphan_customer":
        r["customer_id"] = "C99999"
    elif defect == "orphan_supplier":
        r["supplier_id"] = "S99999"
    elif defect == "orphan_invoice":
        r["invoice_id"] = "INV-1999-000001"
    elif defect == "due_before_issue":
        r["due_date"] = "2000-01-01"
    elif defect == "bad_currency":
        r["currency"] = "EURO"
    elif defect == "future_date":
        r["issue_date"] = f"{int(as_of[:4]) + 1}{as_of[4:]}"
    elif defect == "gross_mismatch":
        r["gross_amount"] = f"{float(r['gross_amount']) + 10:.2f}"
    elif defect == "zero_amount":
        r["amount"] = "0.00"
    elif defect == "bad_date":
        r["value_date"] = "31/12/2025"
    elif defect == "bad_country":
        r["country"] = "France"
    else:
        return None
    return r


def inject_anomalies(extract_dir: Path, *, rate: float = 0.001, seed: int = 7) -> Counter[str]:
    """Corrupt about ``rate`` of the rows of a few tables. Returns ``table:defect`` counts."""
    rng = np.random.default_rng(seed)
    manifest_path = extract_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    as_of = manifest["as_of"]
    injected: Counter[str] = Counter()
    for table in TABLES:
        path = extract_dir / f"{table}.csv"
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            header = list(reader.fieldnames or [])
            rows = list(reader)
        defects = _defects(table)
        n = max(len(defects), round(len(rows) * rate))
        targets = rng.choice(len(rows), size=min(n, len(rows)), replace=False)
        out = list(rows)
        for i, idx in enumerate(sorted(int(t) for t in targets)):
            defect = defects[i % len(defects)]
            if defect == "duplicate_row":
                out.append(rows[idx])
            else:
                changed = _apply(defect, rows[idx], as_of)
                if changed is None:
                    continue
                out[idx] = changed
            injected[f"{table}:{defect}"] += 1
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
            writer.writeheader()
            writer.writerows(out)
        meta = manifest["tables"][table]
        meta["rows"] = len(out)
        meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest["anomalies_injected"] = dict(sorted(injected.items()))
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return injected

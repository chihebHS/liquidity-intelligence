from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from liquidity.erp_simulator import SimulationConfig, simulate, write_extract

CFG = SimulationConfig(
    start=date(2025, 1, 1), as_of=date(2025, 3, 31), scale=0.1, n_customers=40, n_suppliers=20
)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_extract_matches_manifest(tmp_path: Path) -> None:
    out = write_extract(simulate(CFG), tmp_path)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["as_of"] == "2025-03-31"
    assert set(manifest["tables"]) >= {"gl_entries", "ar_invoices", "bank_transactions"}
    for meta in manifest["tables"].values():
        path = out / meta["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == meta["sha256"]
        rows = _rows(path)
        assert len(rows) == meta["rows"]
        assert list(rows[0].keys()) == meta["columns"]


def test_exported_gl_balances(tmp_path: Path) -> None:
    out = write_extract(simulate(CFG), tmp_path)
    rows = _rows(out / "gl_entries.csv")
    debit = sum(Decimal(r["debit_eur"]) for r in rows)
    credit = sum(Decimal(r["credit_eur"]) for r in rows)
    assert debit == credit > 0


def test_extract_content_is_reproducible(tmp_path: Path) -> None:
    a = json.loads((write_extract(simulate(CFG), tmp_path / "a") / "manifest.json").read_text())
    b = json.loads((write_extract(simulate(CFG), tmp_path / "b") / "manifest.json").read_text())
    assert {k: v["sha256"] for k, v in a["tables"].items()} == {
        k: v["sha256"] for k, v in b["tables"].items()
    }

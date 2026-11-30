"""The ERP contract against real simulator output: clean extracts pass entirely, every
injected defect is caught, transport problems reject the whole extract."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from liquidity.erp_simulator import SimulationConfig, simulate, write_extract
from liquidity.erp_simulator.anomalies import inject_anomalies
from liquidity.ingestion.contracts import ContractViolation
from liquidity.ingestion.erp import validate_extract

CFG = SimulationConfig(
    start=date(2025, 1, 1), as_of=date(2025, 6, 30), scale=0.1, n_customers=60, n_suppliers=25
)


@pytest.fixture(scope="module")
def clean_extract(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_extract(simulate(CFG), tmp_path_factory.mktemp("erp"))


def _copy(src: Path, tmp_path: Path) -> Path:
    dst = tmp_path / src.name
    shutil.copytree(src, dst)
    return dst


def test_clean_extract_passes_entirely(clean_extract: Path) -> None:
    results = validate_extract(clean_extract)
    assert len(results) == 12
    for res in results.values():
        assert res.rows_quarantined == 0, (res.table, res.rule_counts)
        assert res.rows_valid == res.rows_in


def test_every_injected_defect_is_caught(clean_extract: Path, tmp_path: Path) -> None:
    extract = _copy(clean_extract, tmp_path)
    injected = inject_anomalies(extract, rate=0.01, seed=3)
    results = validate_extract(extract)
    for key, count in injected.items():
        table, defect = key.split(":")
        res = results[table]
        if defect == "duplicate_row":
            assert res.rule_counts.get("duplicate_row", 0) >= count
        else:
            assert res.rows_quarantined >= 1, key
    total_defects = sum(v for k, v in injected.items() if not k.endswith("duplicate_row"))
    assert sum(r.rows_quarantined for r in results.values()) >= total_defects


def test_children_of_quarantined_rows_are_quarantined(clean_extract: Path, tmp_path: Path) -> None:
    extract = _copy(clean_extract, tmp_path)
    inject_anomalies(extract, rate=0.01, seed=3)
    results = validate_extract(extract)
    valid_invoices = set(results["ar_invoices"].valid["invoice_id"].to_list())
    assert set(results["ar_receipts"].valid["invoice_id"].to_list()) <= valid_invoices


def test_tampered_file_rejects_extract(clean_extract: Path, tmp_path: Path) -> None:
    extract = _copy(clean_extract, tmp_path)
    with (extract / "ar_invoices.csv").open("a", encoding="utf-8") as fh:
        fh.write(
            "INV-2025-999999,C00001,2025-01-02,2025-02-01,EUR,1.00,0.20,1.20,1,1.00,"
            "0.20,1.20,open,,\n"
        )
    with pytest.raises(ContractViolation, match="checksum"):
        validate_extract(extract)


def test_incompatible_schema_version_rejects_extract(clean_extract: Path, tmp_path: Path) -> None:
    extract = _copy(clean_extract, tmp_path)
    manifest = json.loads((extract / "manifest.json").read_text())
    manifest["schema_version"] = "2.0.0"
    (extract / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ContractViolation, match="schema version"):
        validate_extract(extract)


def test_missing_table_rejects_extract(clean_extract: Path, tmp_path: Path) -> None:
    extract = _copy(clean_extract, tmp_path)
    manifest = json.loads((extract / "manifest.json").read_text())
    del manifest["tables"]["gl_entries"]
    (extract / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ContractViolation, match="missing"):
        validate_extract(extract)

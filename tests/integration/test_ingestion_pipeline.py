"""End-to-end ingestion against the Docker stack, in a dedicated ``liquidity_test`` database
so that the development warehouse is never touched."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest

from liquidity.common.config import Settings, SqlSettings
from liquidity.common.sql import connect, ensure_database
from liquidity.erp_simulator import SimulationConfig, simulate, write_extract
from liquidity.erp_simulator.anomalies import inject_anomalies
from liquidity.ingestion.contracts import ContractViolation
from liquidity.ingestion.erp import QualityGateError, ingest_extract
from liquidity.ingestion.http import HttpClient
from liquidity.ingestion.market import EcbFx, ingest_source

pytestmark = pytest.mark.integration

CFG = SimulationConfig(
    seed=991,
    start=date(2025, 1, 1),
    as_of=date(2025, 4, 30),
    scale=0.08,
    n_customers=40,
    n_suppliers=20,
)


@pytest.fixture(scope="module")
def settings() -> Settings:
    s = Settings(sql=SqlSettings(database="liquidity_test"))
    ensure_database(s)
    with connect(s, autocommit=True) as conn:
        cur = conn.cursor()
        for schema, table in cur.execute(
            "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES"
            " WHERE TABLE_SCHEMA IN ('raw', 'audit')"
        ).fetchall():
            cur.execute(f"DROP TABLE [{schema}].[{table}]")
    return s


def scalar(settings: Settings, sql: str, *params: object) -> int:
    with connect(settings) as conn:
        return int(conn.cursor().execute(sql, *params).fetchone()[0])


def test_erp_ingestion_is_idempotent(settings: Settings, tmp_path: Path) -> None:
    extract = write_extract(simulate(CFG), tmp_path)
    first = ingest_extract(settings, extract)
    assert first.status == "succeeded" and first.rows_quarantined == 0
    gl = next(t for t in first.tables if t.dataset == "erp.gl_entries")
    assert scalar(settings, "SELECT COUNT(*) FROM raw.erp_gl_entries") == gl.rows_loaded

    again = ingest_extract(settings, extract)
    assert again.status == "skipped"

    forced = ingest_extract(settings, extract, force=True)
    assert forced.status == "succeeded"
    assert scalar(settings, "SELECT COUNT(*) FROM raw.erp_gl_entries") == gl.rows_loaded
    debit_minus_credit = scalar(
        settings, "SELECT CAST(SUM(debit_eur - credit_eur) * 100 AS BIGINT) FROM raw.erp_gl_entries"
    )
    assert debit_minus_credit == 0


def test_defects_are_quarantined_and_audited(settings: Settings, tmp_path: Path) -> None:
    cfg = CFG.model_copy(update={"seed": 992})
    extract = write_extract(simulate(cfg), tmp_path)
    inject_anomalies(extract, rate=0.01)
    # the tiny test company has 40 customers: a few defects exceed the default 5% gate
    run = ingest_extract(settings, extract, max_quarantine_rate=0.25)
    assert run.status == "succeeded" and run.rows_quarantined > 0
    audited = scalar(
        settings, "SELECT SUM(failed_rows) FROM audit.dq_results WHERE run_id = ?", run.run_id
    )
    assert audited > 0
    orphans = scalar(
        settings,
        "SELECT COUNT(*) FROM raw.erp_ar_receipts r WHERE r._extract_id = ? AND NOT EXISTS ("
        " SELECT 1 FROM raw.erp_ar_invoices i WHERE i.invoice_id = r.invoice_id"
        " AND i._extract_id = r._extract_id)",
        f"arvel-erp-{cfg.as_of}-seed{cfg.seed}",
    )
    assert orphans == 0


def test_quality_gate_stops_a_broken_export(settings: Settings, tmp_path: Path) -> None:
    cfg = CFG.model_copy(update={"seed": 994})
    extract = write_extract(simulate(cfg), tmp_path)
    inject_anomalies(extract, rate=0.2)
    with pytest.raises(QualityGateError):
        ingest_extract(settings, extract)
    extract_id = f"arvel-erp-{cfg.as_of}-seed{cfg.seed}"
    assert (
        scalar(
            settings, "SELECT COUNT(*) FROM raw.erp_gl_entries WHERE _extract_id = ?", extract_id
        )
        == 0
    )


def test_rejected_extract_loads_nothing(settings: Settings, tmp_path: Path) -> None:
    cfg = CFG.model_copy(update={"seed": 993})
    extract = write_extract(simulate(cfg), tmp_path)
    (extract / "customers.csv").write_text("customer_id\nC1\n", encoding="utf-8")
    with pytest.raises(ContractViolation):
        ingest_extract(settings, extract)
    extract_id = f"arvel-erp-{cfg.as_of}-seed{cfg.seed}"
    assert (
        scalar(settings, "SELECT COUNT(*) FROM raw.erp_customers WHERE _extract_id = ?", extract_id)
        == 0
    )
    assert (
        scalar(
            settings,
            "SELECT COUNT(*) FROM audit.ingestion_runs WHERE source = ? AND status = 'failed'",
            extract_id,
        )
        == 1
    )


def test_market_upsert_is_idempotent(settings: Settings) -> None:
    csv = (
        "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE\n"
        "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-26,1.0911\n"
        "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-27,1.0934\n"
    )
    http = HttpClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=csv)))
    for _ in range(2):
        run = ingest_source(settings, EcbFx(), http=http, today=date(2026, 11, 30))
        assert run.status == "succeeded"
    assert scalar(settings, "SELECT COUNT(*) FROM raw.market_ecb_fx_rates") == 2

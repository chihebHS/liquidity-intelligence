"""Run log and data-quality results, kept in the warehouse ``audit`` schema.

Every ingestion run leaves one ``ingestion_runs`` row (whatever its outcome), one
``ingestion_tables`` row per dataset and one ``dq_results`` row per broken rule. The run
log is also what makes ingestion idempotent: a content fingerprint already loaded
successfully is skipped.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

DDL = {
    "ingestion_runs": """
        CREATE TABLE audit.ingestion_runs (
          run_id CHAR(36) NOT NULL PRIMARY KEY,
          pipeline NVARCHAR(40) NOT NULL,
          source NVARCHAR(100) NOT NULL,
          fingerprint CHAR(64) NULL,
          status NVARCHAR(20) NOT NULL,
          rows_in BIGINT NULL,
          rows_valid BIGINT NULL,
          rows_quarantined BIGINT NULL,
          started_at DATETIME2(0) NOT NULL,
          finished_at DATETIME2(0) NULL,
          message NVARCHAR(2000) NULL
        )""",
    "ingestion_tables": """
        CREATE TABLE audit.ingestion_tables (
          run_id CHAR(36) NOT NULL,
          dataset NVARCHAR(100) NOT NULL,
          rows_in BIGINT NOT NULL,
          rows_valid BIGINT NOT NULL,
          rows_quarantined BIGINT NOT NULL,
          rows_loaded BIGINT NOT NULL,
          dropped_columns NVARCHAR(400) NULL,
          CONSTRAINT pk_ingestion_tables PRIMARY KEY (run_id, dataset)
        )""",
    "dq_results": """
        CREATE TABLE audit.dq_results (
          run_id CHAR(36) NOT NULL,
          dataset NVARCHAR(100) NOT NULL,
          rule_name NVARCHAR(200) NOT NULL,
          failed_rows BIGINT NOT NULL,
          CONSTRAINT pk_dq_results PRIMARY KEY (run_id, dataset, rule_name)
        )""",
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def ensure_audit_tables(cur: Any) -> None:
    for name, ddl in DDL.items():
        exists = cur.execute(
            "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='audit' AND TABLE_NAME=?",
            name,
        ).fetchone()
        if exists is None:
            cur.execute(ddl)


@dataclass
class TableStats:
    dataset: str
    rows_in: int
    rows_valid: int
    rows_quarantined: int
    rows_loaded: int
    rule_counts: dict[str, int] = field(default_factory=dict)
    dropped_columns: list[str] = field(default_factory=list)


@dataclass
class Run:
    pipeline: str
    source: str
    fingerprint: str | None = None
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    started_at: datetime = field(default_factory=_now)
    tables: list[TableStats] = field(default_factory=list)
    status: str = "running"
    message: str = ""

    @property
    def rows_in(self) -> int:
        return sum(t.rows_in for t in self.tables)

    @property
    def rows_valid(self) -> int:
        return sum(t.rows_valid for t in self.tables)

    @property
    def rows_quarantined(self) -> int:
        return sum(t.rows_quarantined for t in self.tables)


def already_loaded(cur: Any, pipeline: str, fingerprint: str) -> str | None:
    row = cur.execute(
        "SELECT TOP 1 run_id FROM audit.ingestion_runs WHERE pipeline = ? AND fingerprint = ?"
        " AND status = 'succeeded' ORDER BY started_at DESC",
        pipeline,
        fingerprint,
    ).fetchone()
    return str(row[0]) if row else None


def start(cur: Any, run: Run) -> None:
    cur.execute(
        "INSERT INTO audit.ingestion_runs (run_id, pipeline, source, fingerprint, status,"
        " started_at) VALUES (?, ?, ?, ?, ?, ?)",
        run.run_id,
        run.pipeline,
        run.source,
        run.fingerprint,
        run.status,
        run.started_at,
    )


def finish(cur: Any, run: Run) -> None:
    cur.execute(
        "UPDATE audit.ingestion_runs SET status = ?, rows_in = ?, rows_valid = ?,"
        " rows_quarantined = ?, finished_at = ?, message = ? WHERE run_id = ?",
        run.status,
        run.rows_in,
        run.rows_valid,
        run.rows_quarantined,
        _now(),
        run.message[:2000],
        run.run_id,
    )
    for t in run.tables:
        cur.execute(
            "INSERT INTO audit.ingestion_tables (run_id, dataset, rows_in, rows_valid,"
            " rows_quarantined, rows_loaded, dropped_columns) VALUES (?, ?, ?, ?, ?, ?, ?)",
            run.run_id,
            t.dataset,
            t.rows_in,
            t.rows_valid,
            t.rows_quarantined,
            t.rows_loaded,
            ",".join(t.dropped_columns) or None,
        )
        for rule, failed in t.rule_counts.items():
            cur.execute(
                "INSERT INTO audit.dq_results (run_id, dataset, rule_name, failed_rows)"
                " VALUES (?, ?, ?, ?)",
                run.run_id,
                t.dataset,
                rule,
                failed,
            )

"""Audit trail of agent activity: every question, query, answer, grounding result, token
count and latency (``audit.agent_runs``), and every treasury note
(``forecast.treasury_notes``). Written with the platform login, never the agent's."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from liquidity.agents.forecaster import TreasuryNote
from liquidity.agents.sql_agent import AnalystAnswer
from liquidity.common.config import Settings
from liquidity.common.sql import connect

DDL = {
    ("audit", "agent_runs"): """CREATE TABLE audit.agent_runs (
  run_id CHAR(36) NOT NULL PRIMARY KEY,
  agent NVARCHAR(40) NOT NULL,
  created_at DATETIME2(0) NOT NULL,
  model NVARCHAR(80) NOT NULL,
  question NVARCHAR(1000) NULL,
  status NVARCHAR(20) NOT NULL,
  sql_text NVARCHAR(MAX) NULL,
  answer NVARCHAR(MAX) NULL,
  grounded BIT NOT NULL,
  ungrounded NVARCHAR(1000) NULL,
  attempts INT NOT NULL,
  prompt_tokens INT NOT NULL,
  completion_tokens INT NOT NULL,
  latency_ms INT NOT NULL,
  error NVARCHAR(1000) NULL)""",
    ("forecast", "treasury_notes"): """CREATE TABLE forecast.treasury_notes (
  run_id CHAR(36) NOT NULL PRIMARY KEY,
  created_at DATETIME2(0) NOT NULL,
  origin DATE NULL,
  language NVARCHAR(5) NOT NULL,
  markdown NVARCHAR(MAX) NOT NULL,
  grounded BIT NOT NULL,
  issues NVARCHAR(1000) NULL,
  relevant_news NVARCHAR(MAX) NULL)""",
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def _ensure(cur: Any) -> None:
    for (schema, name), ddl in DDL.items():
        exists = cur.execute(
            "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
            schema,
            name,
        ).fetchone()
        if exists is None:
            cur.execute(ddl)


def log_answer(settings: Settings, agent: str, answer: AnalystAnswer) -> str:
    run_id = str(uuid.uuid4())
    with connect(settings) as conn:
        cur = conn.cursor()
        _ensure(cur)
        cur.execute(
            "INSERT INTO audit.agent_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            run_id,
            agent,
            _now(),
            settings.llm.model,
            answer.question[:1000],
            answer.status,
            answer.sql,
            answer.answer,
            int(answer.grounded),
            ", ".join(answer.ungrounded)[:1000] or None,
            answer.attempts,
            answer.prompt_tokens,
            answer.completion_tokens,
            answer.latency_ms,
            (answer.error or "")[:1000] or None,
        )
        conn.commit()
    return run_id


def save_note(settings: Settings, note: TreasuryNote) -> str:
    run_id = str(uuid.uuid4())
    issues = [f"ungrounded: {x}" for x in note.ungrounded] + [
        f"missing section: {x}" for x in note.missing_sections
    ]
    with connect(settings) as conn:
        cur = conn.cursor()
        _ensure(cur)
        cur.execute(
            "INSERT INTO forecast.treasury_notes VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            run_id,
            _now(),
            note.origin,
            note.language,
            note.markdown,
            int(note.grounded),
            "; ".join(issues)[:1000] or None,
            json.dumps(note.relevant_news, ensure_ascii=False),
        )
        cur.execute(
            "INSERT INTO audit.agent_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            run_id,
            "forecaster",
            _now(),
            settings.llm.model,
            None,
            note.status,
            None,
            note.markdown,
            int(note.grounded),
            "; ".join(issues)[:1000] or None,
            1,
            note.prompt_tokens,
            note.completion_tokens,
            note.latency_ms,
            None,
        )
        conn.commit()
    return run_id

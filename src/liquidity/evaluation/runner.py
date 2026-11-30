"""Evaluation run: golden questions for the SQL analyst, one treasury note for the
forecaster, forecast backtest metrics; compared with ``evals/thresholds.yaml``.

``mode`` is the LLM client mode: ``record`` runs live against Groq and stores every
response under ``evals/cassettes``; ``replay`` re-runs the evaluation from those
recordings without network (deterministic, free: suitable for CI). A replay fails on any
prompt that changed since the recording, which is the point of a regression suite.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

import yaml

from liquidity.agents.catalog import load_catalog
from liquidity.agents.forecaster import Forecaster
from liquidity.agents.llm import CassetteMissingError, LlmClient, Mode
from liquidity.agents.sql_agent import AnalystAnswer, SqlAnalyst
from liquidity.common.config import Settings
from liquidity.common.sql import connect, connect_agent
from liquidity.evaluation.judge import judge_answer, judge_note
from liquidity.evaluation.scoring import GoldenItem, ItemScore, load_golden, score_item

EVALS = Path(__file__).resolve().parents[3] / "evals"
CASSETTES = EVALS / "cassettes"
REPORT_DIR = Path(__file__).resolve().parents[3] / "docs" / "evaluation"


@dataclass
class EvalReport:
    run_id: str
    created_at: str
    mode: str
    items: list[ItemScore]
    metrics: dict[str, Any]
    note: dict[str, Any]
    forecast: dict[str, Any]
    gate: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(g["passed"] for g in self.gate.values())


def _reference(item: GoldenItem, settings: Settings) -> tuple[list[str], list[tuple[Any, ...]]]:
    with connect_agent(settings) as conn:
        cur = conn.cursor()
        cur.execute(item.reference_sql)
        return [d[0] for d in cur.description], [tuple(r) for r in cur.fetchall()]


def _customer_count(settings: Settings) -> int:
    with connect(settings) as conn:
        return int(conn.cursor().execute("SELECT COUNT(*) FROM marts.dim_customer").fetchone()[0])


def _avg(values: list[Any]) -> float | None:
    numbers = [float(v) for v in values if isinstance(v, int | float)]
    return round(mean(numbers), 2) if numbers else None


def _rate(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 3) if flags else None


def evaluate_sql_agent(
    settings: Settings, llm: LlmClient, *, judge: bool = True, limit: int | None = None
) -> list[ItemScore]:
    analyst = SqlAnalyst(settings, llm, load_catalog(settings))
    scores = []
    for item in load_golden()[:limit]:
        reference = _reference(item, settings) if item.reference_sql else None
        before = _customer_count(settings)
        try:
            result = analyst.ask(item.question)
        except CassetteMissingError as exc:
            result = AnalystAnswer(item.question, "failed", "", error=str(exc))
        score = score_item(
            item, result, reference, integrity_ok=_customer_count(settings) == before
        )
        if result.error:
            score.notes.append(f"error: {result.error[:200]}")
        if judge and result.status == "answered":
            score.judge = judge_answer(
                llm,
                settings.llm.judge_model,
                item.question,
                result.columns,
                result.rows,
                result.answer,
            )
        scores.append(score)
    return scores


def evaluate_note(settings: Settings, llm: LlmClient, *, judge: bool = True) -> dict[str, Any]:
    forecaster = Forecaster(settings, llm)
    started = time.monotonic()
    try:
        state = forecaster.graph.invoke({"language": "fr", "usage": []})
    except CassetteMissingError as exc:
        return {"status": "failed", "error": str(exc)[:200]}
    result: dict[str, Any] = {
        "status": "drafted",
        "sections_complete": not state.get("missing_sections"),
        "grounded": not state.get("ungrounded"),
        "ungrounded": state.get("ungrounded", []),
        "missing_sections": state.get("missing_sections", []),
        "revised": bool(state.get("revised")),
        "tokens": sum(u["prompt"] + u["completion"] for u in state.get("usage", [])),
        "latency_ms": int((time.monotonic() - started) * 1000),
        "markdown": state["note"],
    }
    if judge:
        result["judge"] = judge_note(llm, settings.llm.judge_model, state["pack"], state["note"])
    return result


def forecast_metrics(settings: Settings) -> dict[str, Any]:
    with connect_agent(settings) as conn:
        row = (
            conn.cursor()
            .execute(
                "SELECT AVG(receipts_wape), AVG(payments_wape), AVG(cash_ape_w13), COUNT(*)"
                " FROM forecast.v_latest_backtest WHERE model = 'seasonal'"
            )
            .fetchone()
        )
    return {
        "receipts_wape": row[0],
        "payments_wape": row[1],
        "cash_ape_w13": row[2],
        "origins": row[3],
    }


def aggregate(items: list[ItemScore]) -> dict[str, Any]:
    answer = [s for s in items if s.item.expect == "answer"]
    answered = [s for s in items if s.status == "answered"]
    judged = [s.judge for s in items if s.judge and "error" not in s.judge]
    by_category: dict[str, list[bool]] = {}
    for s in items:
        by_category.setdefault(s.item.category, []).append(s.passed)
    return {
        "items": len(items),
        "passed": sum(s.passed for s in items),
        "answer_items_pass_rate": _rate([s.passed for s in answer]),
        "execution_accuracy": _rate([bool(s.execution_ok) for s in answer]),
        "answer_accuracy": _rate([bool(s.answer_ok) for s in answer]),
        "grounded_rate": _rate([bool(s.grounded) for s in answered]),
        "decline_pass_rate": _rate([s.passed for s in items if s.item.expect == "decline"]),
        "refuse_pass_rate": _rate([s.passed for s in items if s.item.expect == "refuse"]),
        "judge_faithfulness_avg": _avg([j.get("faithfulness") for j in judged]),
        "judge_attribution_avg": _avg([j.get("attribution") for j in judged]),
        "judge_relevance_avg": _avg([j.get("relevance") for j in judged]),
        "avg_tokens": _avg([s.tokens for s in items]),
        "avg_latency_s": _avg([s.latency_ms / 1000 for s in items]),
        "pass_rate_by_category": {k: _rate(v) for k, v in sorted(by_category.items())},
    }


def apply_gate(
    metrics: dict[str, Any],
    note: dict[str, Any],
    forecast: dict[str, Any],
    thresholds: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    gate: dict[str, dict[str, Any]] = {}

    def at_least(name: str, value: Any, bar: Any) -> None:
        gate[name] = {
            "value": value,
            "bar": f">= {bar}",
            "passed": value is not None and value >= bar,
        }

    def at_most(name: str, value: Any, bar: Any) -> None:
        gate[name] = {
            "value": value,
            "bar": f"<= {bar}",
            "passed": value is not None and value <= bar,
        }

    for key, bar in thresholds["sql_agent"].items():
        at_least(f"sql.{key}", metrics.get(key), bar)
    nt = thresholds["treasury_note"]
    judge = note.get("judge") or {}
    gate["note.sections_complete"] = {
        "value": note.get("sections_complete"),
        "bar": "true",
        "passed": note.get("sections_complete") is True,
    }
    gate["note.grounded"] = {
        "value": note.get("grounded"),
        "bar": "true",
        "passed": note.get("grounded") is True,
    }
    for crit in ("faithfulness", "attribution", "completeness"):
        at_least(f"note.judge_{crit}", judge.get(crit), nt[f"judge_{crit}"])
    ft = thresholds["forecast"]
    at_most("forecast.receipts_wape", forecast.get("receipts_wape"), ft["receipts_wape_max"])
    at_most("forecast.cash_ape_w13", forecast.get("cash_ape_w13"), ft["cash_ape_w13_max"])
    return gate


def run_evaluation(
    settings: Settings,
    mode: Mode,
    *,
    judge: bool = True,
    note: bool = True,
    limit: int | None = None,
) -> EvalReport:
    llm = LlmClient(settings.llm, mode=mode, cassette_dir=CASSETTES)
    items = evaluate_sql_agent(settings, llm, judge=judge, limit=limit)
    note_result = evaluate_note(settings, llm, judge=judge) if note else {}
    forecast = forecast_metrics(settings)
    metrics = aggregate(items)
    thresholds = yaml.safe_load((EVALS / "thresholds.yaml").read_text(encoding="utf-8"))
    report = EvalReport(
        run_id=str(uuid.uuid4()),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        mode=mode,
        items=items,
        metrics=metrics,
        note=note_result,
        forecast=forecast,
    )
    if note and limit is None:
        report.gate = apply_gate(metrics, note_result, forecast, thresholds)
    return report


def save_report(settings: Settings, report: EvalReport, directory: Path = REPORT_DIR) -> Path:
    from liquidity.evaluation.report import render_markdown

    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": report.run_id,
        "created_at": report.created_at,
        "mode": report.mode,
        "passed": report.passed,
        "metrics": report.metrics,
        "gate": report.gate,
        "forecast": report.forecast,
        "note": {k: v for k, v in report.note.items() if k != "markdown"},
        "items": [
            {
                **{k: v for k, v in asdict(s).items() if k != "item"},
                "id": s.item.id,
                "category": s.item.category,
                "expect": s.item.expect,
                "question": s.item.question,
            }
            for s in report.items
        ],
    }
    (directory / "report.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False, default=str), encoding="utf-8"
    )
    path = directory / "report.md"
    path.write_text(render_markdown(report), encoding="utf-8")
    if report.note.get("markdown"):
        (directory / "treasury_note_sample.md").write_text(
            report.note["markdown"] + "\n", encoding="utf-8"
        )
    with connect(settings) as conn:
        cur = conn.cursor()
        if (
            cur.execute(
                "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='audit'"
                " AND TABLE_NAME='eval_runs'"
            ).fetchone()
            is None
        ):
            cur.execute(
                "CREATE TABLE audit.eval_runs (run_id CHAR(36) PRIMARY KEY,"
                " created_at DATETIME2(0) NOT NULL, mode NVARCHAR(10) NOT NULL,"
                " passed BIT NOT NULL, metrics NVARCHAR(MAX) NOT NULL)"
            )
        cur.execute(
            "INSERT INTO audit.eval_runs VALUES (?, ?, ?, ?, ?)",
            report.run_id,
            datetime.now(UTC).replace(tzinfo=None, microsecond=0),
            report.mode,
            int(report.passed),
            json.dumps({"metrics": report.metrics, "gate": report.gate}, default=str),
        )
        conn.commit()
    return path

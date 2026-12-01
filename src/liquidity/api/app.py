"""HTTP API behind the web interface (frontend/).

Business data is read with the agents' read-only login (marts and forecast schemas only),
so the interface can display data but never change it. The operations page reads the
audit schema with the platform login, and the analyst endpoint writes its audit row with
it, exactly as the command line does. The frontend calls this API from the Next.js server
(React Server Components and a Server Action): the browser never talks to the database or
this API directly.

    uv run liquidity api            (port 8030)
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from liquidity.common.config import get_settings
from liquidity.common.sql import connect, connect_agent

app = FastAPI(
    title="Liquidity Intelligence API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

SCENARIO_ORDER = ("base", "late_payers", "sales_down_15", "key_account_default")


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def _query(connector: Callable[..., Any], sql: str) -> list[dict[str, Any]]:
    with connector(get_settings()) as conn:
        cur = conn.cursor()
        cur.execute(sql)
        columns = [d[0] for d in cur.description]
        return [{c: _plain(v) for c, v in zip(columns, r, strict=True)} for r in cur.fetchall()]


def _rows(sql: str) -> list[dict[str, Any]]:
    """Business data, read with the agents' read-only login."""
    return _query(connect_agent, sql)


def _audit_rows(sql: str) -> list[dict[str, Any]]:
    """Audit trail, read with the platform login. A table that does not exist yet (no run
    of that kind so far) reads as empty rather than failing the whole page."""
    try:
        return _query(connect, sql)
    except Exception as exc:
        if "Invalid object name" in str(exc):
            return []
        raise


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        run = _rows("SELECT origin, created_at FROM forecast.v_latest_run")
    except Exception as exc:  # database unreachable or not built yet
        raise HTTPException(503, f"warehouse unavailable: {type(exc).__name__}") from exc
    return {"status": "ok", "forecast_origin": run[0]["origin"] if run else None}


@app.get("/api/treasury")
def treasury() -> dict[str, Any]:
    """Everything the treasury page needs, in one round trip."""
    position = _rows(
        """SELECT TOP 2 l.month_start, l.period_end, l.cash_eur, l.total_liquidity_eur,
           l.rcf_undrawn_eur, l.net_debt_eur, l.liquidity_cover_months, w.dso_days,
           w.cash_conversion_cycle_days, w.trade_working_capital_eur
           FROM marts.mart_liquidity_monthly l
           JOIN marts.mart_working_capital_monthly w ON w.month_start = l.month_start
           ORDER BY l.month_start DESC"""
    )
    if not position:
        raise HTTPException(404, "no liquidity data: run the pipeline first")
    run = _rows("SELECT origin, created_at FROM forecast.v_latest_run")
    scenarios = _rows("SELECT * FROM forecast.v_latest_scenarios")
    weekly = _rows(
        """SELECT scenario, week, week_start, week_end, closing_cash_eur, liquidity_eur,
           net_flow_eur FROM forecast.v_latest_cash_weekly ORDER BY scenario, week"""
    )
    components = _rows(
        """SELECT scenario, week, category, component, amount_eur
           FROM forecast.v_latest_cash_components ORDER BY scenario, week"""
    )
    backtest = _rows(
        """SELECT model, AVG(receipts_wape) AS receipts_wape, AVG(cash_ape_w13) AS cash_ape_w13,
           AVG(cash_error_w13_eur) AS bias_w13_eur, COUNT(*) AS origins
           FROM forecast.v_latest_backtest GROUP BY model"""
    )

    weeks: dict[int, dict[str, Any]] = {}
    for row in weekly:
        w = weeks.setdefault(
            row["week"],
            {
                "week": row["week"],
                "week_start": row["week_start"],
                "week_end": row["week_end"],
                "closing": {},
                "net_flow": {},
            },
        )
        w["closing"][row["scenario"]] = row["closing_cash_eur"]
        w["net_flow"][row["scenario"]] = row["net_flow_eur"]
    breakdown: dict[str, dict[int, list[dict[str, Any]]]] = {}
    for row in components:
        breakdown.setdefault(row["scenario"], {}).setdefault(row["week"], []).append(
            {
                "category": row["category"],
                "component": row["component"],
                "amount_eur": row["amount_eur"],
            }
        )
    order = {s: i for i, s in enumerate(SCENARIO_ORDER)}
    now, before = position[0], position[-1]
    return {
        "position": {**now, "previous": before},
        "forecast": {
            "origin": run[0]["origin"] if run else None,
            "created_at": run[0]["created_at"] if run else None,
            "cash_buffer_eur": scenarios[0]["cash_buffer_eur"] if scenarios else None,
            "scenarios": sorted(scenarios, key=lambda s: order.get(s["scenario"], 99)),
            "weeks": [weeks[k] for k in sorted(weeks)],
            "components": breakdown,
        },
        "reliability": backtest,
    }


@app.get("/api/working-capital")
def working_capital() -> dict[str, Any]:
    """Working capital ratios (rolling 90 days) and the monthly income statement."""
    months = _rows(
        """SELECT month_start, dso_days, dpo_days, dio_days, cash_conversion_cycle_days,
           trade_working_capital_eur FROM marts.mart_working_capital_monthly
           WHERE is_full_window = 1 ORDER BY month_start"""
    )
    if not months:
        raise HTTPException(404, "no working capital data: run the pipeline first")
    income = _rows(
        """SELECT month_start, revenue_eur, gross_margin_pct, ebitda_eur, net_income_eur
           FROM marts.mart_income_statement_monthly ORDER BY month_start"""
    )
    return {"months": months, "income": income}


@app.get("/api/risk")
def risk() -> dict[str, Any]:
    """Receivables aging and every customer with an open balance, riskiest first."""
    aging = _rows(
        """SELECT SUM(not_due_eur) AS not_due, SUM(overdue_01_30_eur) AS d01_30,
           SUM(overdue_31_60_eur) AS d31_60, SUM(overdue_61_90_eur) AS d61_90,
           SUM(overdue_90_plus_eur) AS d90_plus FROM marts.mart_ar_aging"""
    )
    customers = _rows(
        """SELECT customer_id, customer_name, segment, risk_level, open_amount_eur,
           overdue_eur, overdue_share_pct, share_of_total_ar_pct, delay_trend_days,
           risk_reasons FROM marts.mart_customer_risk WHERE open_amount_eur > 0
           ORDER BY CASE risk_level WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
           open_amount_eur DESC"""
    )
    if not customers or not aging or aging[0]["not_due"] is None:
        raise HTTPException(404, "no receivables data: run the pipeline first")
    return {"aging": aging[0], "customers": customers}


@app.get("/api/note")
def note() -> dict[str, Any]:
    """The latest treasury note written by the forecaster agent, if any."""
    rows = _rows(
        """SELECT TOP 1 created_at, origin, language, markdown, grounded, issues
           FROM forecast.treasury_notes ORDER BY created_at DESC"""
    )
    return {"note": rows[0] if rows else None}


@app.get("/api/operations")
def operations() -> dict[str, Any]:
    """Agent evaluation, ingestion runs, failed data quality rules and agent activity."""
    evals = _audit_rows(
        """SELECT TOP 10 created_at, mode, passed, metrics
           FROM audit.eval_runs ORDER BY created_at DESC"""
    )
    for row in evals:
        row["metrics"] = json.loads(row["metrics"]).get("metrics", {})
    return {
        "evaluations": evals,
        "ingestion_runs": _audit_rows(
            """SELECT TOP 30 started_at, pipeline, source, status, rows_in, rows_valid,
               rows_quarantined, message FROM audit.ingestion_runs ORDER BY started_at DESC"""
        ),
        "dq_results": _audit_rows(
            """SELECT TOP 30 r.started_at, d.dataset, d.rule_name, d.failed_rows
               FROM audit.dq_results d JOIN audit.ingestion_runs r ON r.run_id = d.run_id
               ORDER BY r.started_at DESC, d.failed_rows DESC"""
        ),
        "agent_runs": _audit_rows(
            """SELECT TOP 30 created_at, agent, status, grounded, question,
               prompt_tokens + completion_tokens AS tokens, latency_ms
               FROM audit.agent_runs ORDER BY created_at DESC"""
        ),
    }


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.get("/api/analyst")
def analyst_status() -> dict[str, Any]:
    return {"enabled": get_settings().llm.enabled}


@app.post("/api/analyst")
def analyst(body: Question) -> dict[str, Any]:
    """Answer one question with the SQL analyst agent; every answer is audited."""
    settings = get_settings()
    if not settings.llm.enabled:
        raise HTTPException(503, "no LLM key configured (LIQ_LLM__API_KEY): the agent is off")
    from liquidity.agents.audit import log_answer
    from liquidity.agents.catalog import load_catalog
    from liquidity.agents.llm import LlmClient
    from liquidity.agents.sql_agent import SqlAnalyst

    answer = SqlAnalyst(settings, LlmClient(settings.llm), load_catalog(settings)).ask(
        body.question
    )
    log_answer(settings, "sql_analyst_ui", answer)
    return {
        "question": answer.question,
        "status": answer.status,
        "answer": answer.answer,
        "grounded": answer.grounded,
        "ungrounded": answer.ungrounded,
        "sql": answer.sql,
        "columns": answer.columns,
        "rows": [[_plain(v) for v in r] for r in answer.rows[:50]],
        "row_count": len(answer.rows),
        "tokens": answer.prompt_tokens + answer.completion_tokens,
        "latency_ms": answer.latency_ms,
    }

"""Queries behind the interface. Business data is read with the agents' read-only login
(marts and forecast schemas only); the operations page reads the audit schema with the
platform login."""

from __future__ import annotations

from typing import Any

import polars as pl

from liquidity.common.config import Settings
from liquidity.common.sql import connect, connect_agent


def _frame(cursor: Any, sql: str, params: tuple[Any, ...] = ()) -> pl.DataFrame:
    cursor.execute(sql, *params)
    columns = [d[0] for d in cursor.description]
    rows = [
        tuple(float(v) if type(v).__name__ == "Decimal" else v for v in r)
        for r in cursor.fetchall()
    ]
    return pl.DataFrame(rows, schema=columns, orient="row", infer_schema_length=None)


def read(settings: Settings, sql: str, *params: Any) -> pl.DataFrame:
    with connect_agent(settings) as conn:
        return _frame(conn.cursor(), sql, params)


def read_audit(settings: Settings, sql: str, *params: Any) -> pl.DataFrame:
    with connect(settings) as conn:
        return _frame(conn.cursor(), sql, params)


QUERIES = {
    "position": """SELECT TOP 2 l.month_start, l.period_end, l.cash_eur, l.total_liquidity_eur,
        l.rcf_undrawn_eur, l.net_debt_eur, l.liquidity_cover_months, w.dso_days, w.dpo_days,
        w.dio_days, w.cash_conversion_cycle_days, w.trade_working_capital_eur
        FROM marts.mart_liquidity_monthly l
        JOIN marts.mart_working_capital_monthly w ON w.month_start = l.month_start
        ORDER BY l.month_start DESC""",
    "forecast": """SELECT scenario, week, week_start, closing_cash_eur, liquidity_eur,
        net_flow_eur, customer_receipt_eur, supplier_payment_eur, payroll_eur, tax_eur,
        rent_eur, debt_service_eur, bank_fees_eur
        FROM forecast.v_latest_cash_weekly""",
    "scenarios": "SELECT * FROM forecast.v_latest_scenarios",
    "run": "SELECT origin, created_at FROM forecast.v_latest_run",
    "working_capital": """SELECT month_start, dso_days, dpo_days, dio_days,
        cash_conversion_cycle_days, trade_working_capital_eur
        FROM marts.mart_working_capital_monthly WHERE is_full_window = 1""",
    "income": """SELECT month_start, revenue_eur, gross_margin_pct, ebitda_eur, net_income_eur
        FROM marts.mart_income_statement_monthly""",
    "risk": """SELECT customer_id, customer_name, segment, risk_level, open_amount_eur,
        overdue_eur, overdue_share_pct, share_of_total_ar_pct, delay_trend_days, risk_reasons
        FROM marts.mart_customer_risk WHERE open_amount_eur > 0""",
    "aging": """SELECT SUM(not_due_eur) AS not_due, SUM(overdue_01_30_eur) AS d01_30,
        SUM(overdue_31_60_eur) AS d31_60, SUM(overdue_61_90_eur) AS d61_90,
        SUM(overdue_90_plus_eur) AS d90_plus FROM marts.mart_ar_aging""",
    "backtest": """SELECT model, AVG(receipts_wape) AS receipts_wape,
        AVG(cash_ape_w13) AS cash_ape_w13, AVG(cash_error_w13_eur) AS bias_w13_eur
        FROM forecast.v_latest_backtest GROUP BY model""",
}

AUDIT_QUERIES = {
    "ingestion_runs": """SELECT TOP 30 started_at, pipeline, source, status, rows_in,
        rows_valid, rows_quarantined, message FROM audit.ingestion_runs
        ORDER BY started_at DESC""",
    "dq_results": """SELECT TOP 30 r.started_at, d.dataset, d.rule_name, d.failed_rows
        FROM audit.dq_results d JOIN audit.ingestion_runs r ON r.run_id = d.run_id
        ORDER BY r.started_at DESC, d.failed_rows DESC""",
    "agent_runs": """SELECT TOP 30 created_at, agent, status, grounded, question,
        prompt_tokens + completion_tokens AS tokens, latency_ms
        FROM audit.agent_runs ORDER BY created_at DESC""",
    "eval_runs": """SELECT TOP 10 created_at, mode, passed, metrics
        FROM audit.eval_runs ORDER BY created_at DESC""",
    "note": """SELECT TOP 1 created_at, origin, language, markdown, grounded, issues
        FROM forecast.treasury_notes ORDER BY created_at DESC""",
}

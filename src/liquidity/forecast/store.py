"""Persists forecasts and backtests in the warehouse ``forecast`` schema.

Every run is kept (``run_id``) so forecasts can be compared over time; ``v_latest_*``
views expose the latest run to users and to the agents (read-only)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import polars as pl

from liquidity.common.config import Settings
from liquidity.common.sql import connect
from liquidity.forecast.backtest import BacktestResult
from liquidity.forecast.engine import CATEGORIES, Forecast, num

MONEY = "DECIMAL(18,2)"
CATEGORY_COLUMNS = ",\n  ".join(f"{c}_eur {MONEY} NOT NULL" for c in CATEGORIES)

TABLES = {
    "runs": """CREATE TABLE forecast.runs (
  run_id CHAR(36) NOT NULL PRIMARY KEY,
  run_type NVARCHAR(20) NOT NULL,
  created_at DATETIME2(0) NOT NULL,
  extract_id NVARCHAR(100) NOT NULL,
  origin DATE NOT NULL,
  sales_model NVARCHAR(20) NOT NULL,
  assumptions NVARCHAR(MAX) NULL)""",
    "scenarios": f"""CREATE TABLE forecast.scenarios (
  run_id CHAR(36) NOT NULL,
  scenario NVARCHAR(40) NOT NULL,
  description NVARCHAR(400) NOT NULL,
  ending_cash_eur {MONEY} NOT NULL,
  min_closing_cash_eur {MONEY} NOT NULL,
  min_cash_week INT NOT NULL,
  min_liquidity_eur {MONEY} NOT NULL,
  weeks_below_buffer INT NOT NULL,
  cash_buffer_eur {MONEY} NOT NULL,
  CONSTRAINT pk_forecast_scenarios PRIMARY KEY (run_id, scenario))""",
    "cash_weekly": f"""CREATE TABLE forecast.cash_weekly (
  run_id CHAR(36) NOT NULL,
  scenario NVARCHAR(40) NOT NULL,
  week INT NOT NULL,
  week_start DATE NOT NULL,
  week_end DATE NOT NULL,
  {CATEGORY_COLUMNS},
  net_flow_eur {MONEY} NOT NULL,
  opening_cash_eur {MONEY} NOT NULL,
  closing_cash_eur {MONEY} NOT NULL,
  liquidity_eur {MONEY} NOT NULL,
  CONSTRAINT pk_forecast_cash_weekly PRIMARY KEY (run_id, scenario, week))""",
    "cash_components": f"""CREATE TABLE forecast.cash_components (
  run_id CHAR(36) NOT NULL,
  scenario NVARCHAR(40) NOT NULL,
  week INT NOT NULL,
  category NVARCHAR(40) NOT NULL,
  component NVARCHAR(40) NOT NULL,
  amount_eur {MONEY} NOT NULL,
  CONSTRAINT pk_forecast_cash_components PRIMARY KEY (run_id, scenario, week, category,
    component))""",
    "backtest_metrics": f"""CREATE TABLE forecast.backtest_metrics (
  run_id CHAR(36) NOT NULL,
  origin DATE NOT NULL,
  model NVARCHAR(20) NOT NULL,
  receipts_wape FLOAT NOT NULL,
  payments_wape FLOAT NOT NULL,
  net_flow_mae_eur {MONEY} NOT NULL,
  cash_error_w4_eur {MONEY} NOT NULL,
  cash_error_w13_eur {MONEY} NOT NULL,
  cash_ape_w13 FLOAT NOT NULL,
  CONSTRAINT pk_forecast_backtest PRIMARY KEY (run_id, origin, model))""",
}

VIEWS = {
    "v_latest_run": """SELECT TOP 1 * FROM forecast.runs WHERE run_type = 'forecast'
        ORDER BY created_at DESC""",
    "v_latest_cash_weekly": """SELECT w.* FROM forecast.cash_weekly w
        JOIN forecast.v_latest_run r ON r.run_id = w.run_id""",
    "v_latest_cash_components": """SELECT c.* FROM forecast.cash_components c
        JOIN forecast.v_latest_run r ON r.run_id = c.run_id""",
    "v_latest_scenarios": """SELECT s.* FROM forecast.scenarios s
        JOIN forecast.v_latest_run r ON r.run_id = s.run_id""",
    "v_latest_backtest": """SELECT m.* FROM forecast.backtest_metrics m
        WHERE m.run_id = (SELECT TOP 1 run_id FROM forecast.runs WHERE run_type = 'backtest'
                          ORDER BY created_at DESC)""",
}


def ensure_schema(cur: Any) -> None:
    if cur.execute("SELECT 1 FROM sys.schemas WHERE name = 'forecast'").fetchone() is None:
        cur.execute("EXEC('CREATE SCHEMA forecast')")
    for name, ddl in TABLES.items():
        exists = cur.execute(
            "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA='forecast'"
            " AND TABLE_NAME=?",
            name,
        ).fetchone()
        if exists is None:
            cur.execute(ddl)
    for name, body in VIEWS.items():
        cur.execute(f"CREATE OR ALTER VIEW forecast.{name} AS {body}")


def _insert(cur: Any, table: str, df: pl.DataFrame) -> None:
    if df.is_empty():
        return
    cols = ", ".join(df.columns)
    marks = ", ".join("?" for _ in df.columns)
    cur.fast_executemany = True
    # table names come from this module's TABLES, never from user input
    sql = f"INSERT INTO forecast.{table} ({cols}) VALUES ({marks})"  # noqa: S608
    cur.executemany(sql, df.rows())


def _round_money(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(pl.col(pl.Float64).round(2))


def save_forecasts(
    settings: Settings, extract_id: str, forecasts: list[Forecast], cash_buffer_eur: float
) -> str:
    run_id = str(uuid.uuid4())
    base = forecasts[0]
    assumptions = asdict(base.assumptions)
    assumptions["customer_delay_days"] = {
        k: round(v, 1) for k, v in sorted(assumptions["customer_delay_days"].items())
    }
    scenario_rows, weekly_frames, component_frames = [], [], []
    for fc in forecasts:
        w = fc.weekly
        low = w.sort("closing_cash_eur").row(0, named=True)
        scenario_rows.append(
            {
                "run_id": run_id,
                "scenario": fc.scenario.name,
                "description": fc.scenario.description,
                "ending_cash_eur": float(w["closing_cash_eur"][-1]),
                "min_closing_cash_eur": float(low["closing_cash_eur"]),
                "min_cash_week": int(low["week"]),
                "min_liquidity_eur": num(w["liquidity_eur"].min()),
                "weeks_below_buffer": int((w["closing_cash_eur"] < cash_buffer_eur).sum()),
                "cash_buffer_eur": cash_buffer_eur,
            }
        )
        weekly_frames.append(
            w.with_columns(run_id=pl.lit(run_id), scenario=pl.lit(fc.scenario.name))
        )
        component_frames.append(
            fc.events.with_columns(
                week=((pl.col("date") - pl.lit(fc.origin)).dt.total_days() - 1) // 7 + 1
            )
            .group_by("week", "category", "component")
            .agg(pl.col("amount_eur").sum())
            .with_columns(run_id=pl.lit(run_id), scenario=pl.lit(fc.scenario.name))
        )
    with connect(settings) as conn:
        cur = conn.cursor()
        ensure_schema(cur)
        cur.execute(
            "INSERT INTO forecast.runs VALUES (?, 'forecast', ?, ?, ?, ?, ?)",
            run_id,
            datetime.now(UTC).replace(tzinfo=None, microsecond=0),
            extract_id,
            base.origin,
            base.assumptions.sales_model,
            json.dumps(assumptions, default=str),
        )
        _insert(cur, "scenarios", _round_money(pl.DataFrame(scenario_rows)))
        weekly_cols = [
            "run_id",
            "scenario",
            "week",
            "week_start",
            "week_end",
            *[f"{c}_eur" for c in CATEGORIES],
            "net_flow_eur",
            "opening_cash_eur",
            "closing_cash_eur",
            "liquidity_eur",
        ]
        _insert(cur, "cash_weekly", _round_money(pl.concat(weekly_frames).select(weekly_cols)))
        _insert(
            cur,
            "cash_components",
            _round_money(
                pl.concat(component_frames).select(
                    "run_id", "scenario", "week", "category", "component", "amount_eur"
                )
            ),
        )
        conn.commit()
    return run_id


def save_backtest(settings: Settings, extract_id: str, result: BacktestResult) -> str:
    run_id = str(uuid.uuid4())
    last_origin = result.metrics["origin"].max()
    with connect(settings) as conn:
        cur = conn.cursor()
        ensure_schema(cur)
        cur.execute(
            "INSERT INTO forecast.runs VALUES (?, 'backtest', ?, ?, ?, ?, ?)",
            run_id,
            datetime.now(UTC).replace(tzinfo=None, microsecond=0),
            extract_id,
            last_origin,
            ",".join(result.summary["model"].to_list()),
            json.dumps(result.summary.to_dicts(), default=str),
        )
        _insert(
            cur,
            "backtest_metrics",
            _round_money(
                result.metrics.with_columns(run_id=pl.lit(run_id)).select(
                    "run_id",
                    "origin",
                    "model",
                    "receipts_wape",
                    "payments_wape",
                    "net_flow_mae_eur",
                    "cash_error_w4_eur",
                    "cash_error_w13_eur",
                    "cash_ape_w13",
                )
            ),
        )
        conn.commit()
    return run_id

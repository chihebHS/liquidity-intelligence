"""Rolling-origin backtest: forecast from past dates with only the data known then, and
compare with what the bank statement actually showed over the next 13 weeks.

Metrics (per origin, then averaged):
- ``receipts_wape`` / ``payments_wape``: weighted absolute percentage error of weekly
  customer receipts / all disbursements (sum |forecast - actual| / sum |actual|);
- ``net_flow_mae_eur``: mean absolute error of the weekly net cash flow;
- ``cash_error_w4_eur`` / ``cash_error_w13_eur``: closing cash error at week 4 and 13
  (forecast - actual, signed: positive = too optimistic);
- ``cash_ape_w13``: absolute closing-cash error at week 13 relative to actual cash.

The seasonal sales model is compared with a naive benchmark (recent average sales per
business day): a model is only worth its complexity if it beats the benchmark.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import polars as pl

from liquidity.forecast.data import History
from liquidity.forecast.engine import (
    CATEGORIES,
    HORIZON_DAYS,
    HORIZON_WEEKS,
    SCENARIOS,
    SalesModel,
    build_forecast,
)

MIN_HISTORY_DAYS = 365


@dataclass
class BacktestResult:
    detail: pl.DataFrame  # one row per origin, model and week
    metrics: pl.DataFrame  # one row per origin and model
    summary: pl.DataFrame  # one row per model


def origins(history: History, count: int = 12, step_days: int = 28) -> list[date]:
    last = history.as_of - timedelta(days=HORIZON_DAYS)
    earliest = history.opening_date + timedelta(days=MIN_HISTORY_DAYS)
    out = [last - timedelta(days=step_days * k) for k in range(count)]
    return sorted(o for o in out if o >= earliest)


def actual_weekly(history: History, origin: date) -> pl.DataFrame:
    bank = history.bank.filter(
        (pl.col("value_date") > origin)
        & (pl.col("value_date") <= origin + timedelta(days=HORIZON_DAYS))
    ).with_columns(week=((pl.col("value_date") - pl.lit(origin)).dt.total_days() - 1) // 7 + 1)
    weeks = pl.DataFrame({"week": list(range(1, HORIZON_WEEKS + 1))})
    agg = bank.group_by("week").agg(
        pl.col("amount_eur")
        .filter(pl.col("cash_category") == "customer_receipt")
        .sum()
        .alias("actual_receipts_eur"),
        pl.col("amount_eur")
        .filter(pl.col("cash_category") != "customer_receipt")
        .sum()
        .alias("actual_disbursements_eur"),
        pl.col("amount_eur").sum().alias("actual_net_flow_eur"),
    )
    opening = history.opening_cash_eur + float(
        history.bank.filter(pl.col("value_date") <= origin)["amount_eur"].sum()
    )
    return (
        weeks.join(agg, on="week", how="left")
        .with_columns(pl.exclude("week").fill_null(0.0))
        .with_columns(actual_closing_cash_eur=opening + pl.col("actual_net_flow_eur").cum_sum())
    )


def run_backtest(
    history: History, models: tuple[SalesModel, ...] = ("seasonal", "naive"), count: int = 12
) -> BacktestResult:
    rows: list[pl.DataFrame] = []
    for origin in origins(history, count):
        snap = history.snapshot(origin)
        actual = actual_weekly(history, origin)
        for model in models:
            fc = build_forecast(snap, SCENARIOS["base"], model).weekly
            disbursements = [f"{c}_eur" for c in CATEGORIES if c != "customer_receipt"]
            rows.append(
                fc.select(
                    "week",
                    pl.col("customer_receipt_eur").alias("forecast_receipts_eur"),
                    pl.sum_horizontal(disbursements).alias("forecast_disbursements_eur"),
                    pl.col("net_flow_eur").alias("forecast_net_flow_eur"),
                    pl.col("closing_cash_eur").alias("forecast_closing_cash_eur"),
                )
                .join(actual, on="week")
                .with_columns(origin=pl.lit(origin), model=pl.lit(model))
            )
    detail = pl.concat(rows)

    def wape(f: str, a: str) -> pl.Expr:
        return (pl.col(f) - pl.col(a)).abs().sum() / pl.col(a).abs().sum()

    metrics = (
        detail.group_by("origin", "model")
        .agg(
            wape("forecast_receipts_eur", "actual_receipts_eur").alias("receipts_wape"),
            wape("forecast_disbursements_eur", "actual_disbursements_eur").alias("payments_wape"),
            (pl.col("forecast_net_flow_eur") - pl.col("actual_net_flow_eur"))
            .abs()
            .mean()
            .alias("net_flow_mae_eur"),
            (pl.col("forecast_closing_cash_eur") - pl.col("actual_closing_cash_eur"))
            .filter(pl.col("week") == 4)
            .first()
            .alias("cash_error_w4_eur"),
            (pl.col("forecast_closing_cash_eur") - pl.col("actual_closing_cash_eur"))
            .filter(pl.col("week") == HORIZON_WEEKS)
            .first()
            .alias("cash_error_w13_eur"),
            (
                (pl.col("forecast_closing_cash_eur") - pl.col("actual_closing_cash_eur")).abs()
                / pl.col("actual_closing_cash_eur").abs()
            )
            .filter(pl.col("week") == HORIZON_WEEKS)
            .first()
            .alias("cash_ape_w13"),
        )
        .sort("model", "origin")
    )
    summary = (
        metrics.group_by("model")
        .agg(
            pl.len().alias("origins"),
            pl.col("receipts_wape").mean(),
            pl.col("payments_wape").mean(),
            pl.col("net_flow_mae_eur").mean(),
            pl.col("cash_error_w4_eur").abs().mean().alias("cash_abs_error_w4_eur"),
            pl.col("cash_error_w13_eur").abs().mean().alias("cash_abs_error_w13_eur"),
            pl.col("cash_error_w13_eur").mean().alias("cash_bias_w13_eur"),
            pl.col("cash_ape_w13").mean(),
        )
        .sort("model")
    )
    return BacktestResult(detail=detail, metrics=metrics, summary=summary)

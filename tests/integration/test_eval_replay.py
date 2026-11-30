"""Replays the recorded evaluation (evals/cassettes) against the local warehouse and
requires the gate to pass: no network, no tokens, same verdict as the live run.

Skipped when the warehouse is not built (e.g. a fresh CI database): the replay needs the
same data the cassettes were recorded on (default simulation seed, `liquidity ingest`,
`transform build`, `forecast`, `backtest`).
"""

from __future__ import annotations

import pytest

from liquidity.common.config import Settings
from liquidity.common.sql import connect
from liquidity.evaluation.runner import CASSETTES, run_evaluation

pytestmark = pytest.mark.integration


def _warehouse_ready(settings: Settings) -> bool:
    try:
        with connect(settings) as conn:
            row = (
                conn.cursor()
                .execute(
                    "SELECT OBJECT_ID('forecast.v_latest_backtest'),"
                    " OBJECT_ID('marts.dim_customer')"
                )
                .fetchone()
            )
        return all(row)
    except Exception:
        return False


def test_recorded_evaluation_still_passes_the_gate() -> None:
    settings = Settings()
    if not CASSETTES.exists() or not any(CASSETTES.iterdir()):
        pytest.skip("no recorded evaluation")
    if not _warehouse_ready(settings):
        pytest.skip("warehouse not built")
    report = run_evaluation(settings, "replay")
    missing = [s.item.id for s in report.items if any("no recorded response" in n for n in s.notes)]
    assert not missing, f"prompts changed since the recording, re-record: {missing}"
    failed = {k: v for k, v in report.gate.items() if not v["passed"]}
    assert report.passed, failed

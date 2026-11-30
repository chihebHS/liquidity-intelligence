"""Forecast persistence and the agent's read access to it (``liquidity_test`` database)."""

from __future__ import annotations

from datetime import date

import pytest

from liquidity.common.config import Settings, SqlSettings
from liquidity.common.sql import connect, ensure_database
from liquidity.erp_simulator import SimulationConfig, simulate
from liquidity.forecast.data import History
from liquidity.forecast.engine import SCENARIOS, build_forecast
from liquidity.forecast.store import save_forecasts

pytestmark = pytest.mark.integration


def test_latest_forecast_is_readable_by_the_agent() -> None:
    settings = Settings(sql=SqlSettings(database="liquidity_test"))
    ensure_database(settings)
    cfg = SimulationConfig(
        seed=21,
        start=date(2025, 1, 1),
        as_of=date(2026, 6, 30),
        scale=0.1,
        n_customers=50,
        n_suppliers=20,
    )
    history = History.from_simulation(simulate(cfg))
    snap = history.snapshot(history.as_of)
    forecasts = [build_forecast(snap, s) for s in SCENARIOS.values()]
    run_id = save_forecasts(settings, history.extract_id, forecasts, cash_buffer_eur=1e6)

    with connect(settings, autocommit=True) as conn:
        cur = conn.cursor()
        cur.execute("EXECUTE AS USER = ?", settings.sql.agent_user)
        try:
            weeks = cur.execute(
                "SELECT COUNT(*) FROM forecast.v_latest_cash_weekly WHERE run_id = ?", run_id
            ).fetchone()[0]
            scenarios = cur.execute("SELECT COUNT(*) FROM forecast.v_latest_scenarios").fetchone()[
                0
            ]
            can_write = cur.execute(
                "SELECT HAS_PERMS_BY_NAME('forecast', 'SCHEMA', 'INSERT')"
            ).fetchone()[0]
        finally:
            cur.execute("REVERT")
    assert weeks == 13 * len(SCENARIOS)
    assert scenarios == len(SCENARIOS)
    assert can_write == 0

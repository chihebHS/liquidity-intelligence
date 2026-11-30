"""Runs the dbt project with the platform settings (same database, same credentials).

dbt reads its connection from environment variables (dbt/profiles.yml); this module sets
them from ``Settings`` so that there is one source of configuration, then invokes dbt
in-process.
"""

from __future__ import annotations

import os
from pathlib import Path

from liquidity.common.config import Settings
from liquidity.common.observability import traced
from liquidity.common.sql import odbc_driver

DBT_DIR = Path(__file__).resolve().parents[2] / "dbt"


def dbt_env(settings: Settings) -> dict[str, str]:
    sql = settings.sql
    env = {
        "LIQ_ENV": settings.env,
        "LIQ_SQL__DRIVER": odbc_driver(sql.driver),
        "LIQ_SQL__SERVER": sql.server,
        "LIQ_SQL__PORT": str(sql.port),
        "LIQ_SQL__DATABASE": sql.database,
        "LIQ_SQL__USER": sql.user,
    }
    if sql.password is not None:
        env["LIQ_SQL__PASSWORD"] = sql.password.get_secret_value()
    return env


@traced("dbt", lambda ok: {"liquidity.success": ok})
def run_dbt(settings: Settings, args: list[str]) -> bool:
    """Run a dbt command (e.g. ``["build"]``); returns True on success."""
    from dbt.cli.main import dbtRunner

    os.environ.update(dbt_env(settings))
    dirs = ["--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    result = dbtRunner().invoke([*args, *dirs])
    return bool(result.success)

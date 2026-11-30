"""Needs ``docker compose -f docker/compose.yaml up -d --wait`` and ``liquidity bootstrap``."""

from __future__ import annotations

import pytest

from liquidity.common.config import Settings
from liquidity.common.sql import SCHEMAS, connect
from liquidity.common.storage import blob_service

pytestmark = pytest.mark.integration


def test_lake_containers_exist() -> None:
    settings = Settings()
    names = {c.name for c in blob_service(settings).list_containers()}
    assert set(settings.storage.containers) <= names


def test_warehouse_schemas_exist() -> None:
    with connect(Settings()) as conn:
        rows = conn.cursor().execute("SELECT name FROM sys.schemas").fetchall()
    assert set(SCHEMAS) <= {r[0] for r in rows}


def test_agent_login_is_read_only_on_marts() -> None:
    settings = Settings()
    with connect(settings, autocommit=True) as conn:
        cur = conn.cursor()
        cur.execute("EXECUTE AS USER = ?", settings.sql.agent_user)
        try:
            can = cur.execute(
                "SELECT HAS_PERMS_BY_NAME('marts', 'SCHEMA', 'SELECT'),"
                " HAS_PERMS_BY_NAME('marts', 'SCHEMA', 'INSERT'),"
                " HAS_PERMS_BY_NAME('raw', 'SCHEMA', 'SELECT')"
            ).fetchone()
        finally:
            cur.execute("REVERT")
    assert tuple(can) == (1, 0, 0)

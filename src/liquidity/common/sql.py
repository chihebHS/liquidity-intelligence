"""SQL Server / Azure SQL connections through ODBC."""

from __future__ import annotations

import re
from typing import Any

import pyodbc

from liquidity.common.config import Settings

SCHEMAS = ("raw", "staging", "intermediate", "marts", "forecast", "audit")


def odbc_driver(preferred: str = "") -> str:
    if preferred:
        return preferred
    found: list[str] = [
        d for d in pyodbc.drivers() if re.fullmatch(r"ODBC Driver \d+ for SQL Server", d)
    ]
    if not found:
        raise RuntimeError(
            "No 'ODBC Driver NN for SQL Server' found. Install Microsoft ODBC Driver 18."
        )
    return max(found, key=lambda d: int(re.findall(r"\d+", d)[0]))


def connection_string(settings: Settings, *, database: str | None = None) -> str:
    sql = settings.sql
    parts = [
        f"DRIVER={{{odbc_driver(sql.driver)}}}",
        f"SERVER={sql.server},{sql.port}",
        f"DATABASE={database or sql.database}",
    ]
    if settings.is_local:
        password = sql.password.get_secret_value() if sql.password else ""
        parts += [f"UID={sql.user}", f"PWD={password}", "TrustServerCertificate=yes"]
    else:
        parts += ["Authentication=ActiveDirectoryMsi", "Encrypt=yes"]
        if sql.managed_identity_client_id:  # several identities: say which one
            parts.append(f"UID={sql.managed_identity_client_id}")
    return ";".join(parts)


def connect(settings: Settings, *, database: str | None = None, autocommit: bool = False) -> Any:
    return pyodbc.connect(
        connection_string(settings, database=database), autocommit=autocommit, timeout=15
    )


def connect_agent(settings: Settings, *, query_timeout_s: int = 30) -> Any:
    """Read-only connection used by the agents: the database itself enforces what the
    agent may read (marts and forecast schemas), whatever SQL the model writes."""
    sql = settings.sql
    if settings.is_local:
        auth = (
            f"UID={sql.agent_user};PWD={sql.agent_password.get_secret_value()};"
            "TrustServerCertificate=yes"
        )
    else:
        auth = "Authentication=ActiveDirectoryMsi;Encrypt=yes"
        if sql.agent_managed_identity_client_id:
            auth += f";UID={sql.agent_managed_identity_client_id}"
    conn = pyodbc.connect(
        f"DRIVER={{{odbc_driver(sql.driver)}}};SERVER={sql.server},{sql.port};"
        f"DATABASE={sql.database};{auth};ApplicationIntent=ReadOnly",
        autocommit=True,
        timeout=15,
    )
    conn.timeout = query_timeout_s  # per-query timeout
    return conn


def ensure_database(settings: Settings) -> bool:
    """Create the warehouse schemas; locally also the database and the agent's read-only
    login. On Azure the database comes from Terraform and the agent is a managed identity
    granted by infra/sql/grant_managed_identities.sql (Azure SQL has no server logins)."""
    name = settings.sql.database
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"invalid database name {name!r}")
    if not settings.is_local:
        with connect(settings, autocommit=True) as conn:
            cur = conn.cursor()
            for schema in SCHEMAS:
                if (
                    cur.execute("SELECT 1 FROM sys.schemas WHERE name = ?", schema).fetchone()
                    is None
                ):
                    cur.execute(f"EXEC('CREATE SCHEMA [{schema}]')")
        return False
    created = False
    with connect(settings, database="master", autocommit=True) as conn:
        cur = conn.cursor()
        if cur.execute("SELECT 1 FROM sys.databases WHERE name = ?", name).fetchone() is None:
            cur.execute(f"CREATE DATABASE [{name}]")
            created = True
    with connect(settings, autocommit=True) as conn:
        cur = conn.cursor()
        for schema in SCHEMAS:
            if cur.execute("SELECT 1 FROM sys.schemas WHERE name = ?", schema).fetchone() is None:
                cur.execute(f"EXEC('CREATE SCHEMA [{schema}]')")
        _ensure_agent_login(cur, settings)
    return created


def _ensure_agent_login(cur: Any, settings: Settings) -> None:
    user = settings.sql.agent_user
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", user):
        raise ValueError(f"invalid agent user {user!r}")
    password = settings.sql.agent_password.get_secret_value().replace("'", "''")
    exists = cur.execute("SELECT 1 FROM sys.server_principals WHERE name = ?", user).fetchone()
    if exists is None:
        cur.execute(f"CREATE LOGIN [{user}] WITH PASSWORD = '{password}'")
    if cur.execute("SELECT 1 FROM sys.database_principals WHERE name = ?", user).fetchone() is None:
        cur.execute(f"CREATE USER [{user}] FOR LOGIN [{user}]")
    # The agent only ever reads curated marts and forecasts, never raw data or audit tables.
    for schema in ("marts", "forecast"):
        cur.execute(f"GRANT SELECT ON SCHEMA::{schema} TO [{user}]")
        cur.execute(f"DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE ON SCHEMA::{schema} TO [{user}]")

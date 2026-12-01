"""SQL Server / Azure SQL connections through ODBC."""

from __future__ import annotations

import re
import struct
from typing import Any

import pyodbc

from liquidity.common.config import Settings

SCHEMAS = ("raw", "staging", "intermediate", "marts", "forecast", "audit")

SQL_COPT_SS_ACCESS_TOKEN = 1256  # msodbcsql pre-connect attribute: an Entra ID access token
SQL_SCOPE = "https://database.windows.net/.default"


def access_token_attrs(client_id: str | None) -> dict[int, bytes]:
    """Entra ID token for Azure SQL, fetched with azure-identity and handed to the ODBC
    driver. The driver's own ``ActiveDirectoryMsi`` mode only knows the VM metadata
    endpoint and hangs on Container Apps, whose managed identity endpoint differs."""
    from azure.identity import ManagedIdentityCredential

    credential = (
        ManagedIdentityCredential(client_id=client_id) if client_id else ManagedIdentityCredential()
    )
    token = credential.get_token(SQL_SCOPE).token.encode("utf-16-le")
    return {SQL_COPT_SS_ACCESS_TOKEN: struct.pack(f"<I{len(token)}s", len(token), token)}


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
        parts.append("Encrypt=yes")  # the identity's access token is passed at connect time
    return ";".join(parts)


def connect(settings: Settings, *, database: str | None = None, autocommit: bool = False) -> Any:
    attrs = {} if settings.is_local else access_token_attrs(settings.sql.managed_identity_client_id)
    return pyodbc.connect(
        connection_string(settings, database=database),
        autocommit=autocommit,
        timeout=15,
        attrs_before=attrs,
    )


def connect_agent(settings: Settings, *, query_timeout_s: int = 30) -> Any:
    """Read-only connection used by the agents: the database itself enforces what the
    agent may read (marts and forecast schemas), whatever SQL the model writes."""
    sql = settings.sql
    attrs: dict[int, bytes] = {}
    if settings.is_local:
        auth = (
            f"UID={sql.agent_user};PWD={sql.agent_password.get_secret_value()};"
            "TrustServerCertificate=yes"
        )
    else:
        auth = "Encrypt=yes"
        attrs = access_token_attrs(sql.agent_managed_identity_client_id)
    conn = pyodbc.connect(
        f"DRIVER={{{odbc_driver(sql.driver)}}};SERVER={sql.server},{sql.port};"
        f"DATABASE={sql.database};{auth};ApplicationIntent=ReadOnly",
        autocommit=True,
        timeout=15,
        attrs_before=attrs,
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

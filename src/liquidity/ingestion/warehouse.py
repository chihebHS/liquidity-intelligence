"""Loads typed DataFrames into the warehouse ``raw`` schema.

Table DDL is generated from the data contract, so the contract stays the single source
of truth for column names and types. Every write runs in one transaction: a failed load
leaves the previous state intact.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any

import polars as pl

from liquidity.ingestion.contracts import Column, Table

CHUNK_ROWS = 20_000
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

LINEAGE_COLUMNS = (
    ("_extract_id", "NVARCHAR(100) NOT NULL"),
    ("_run_id", "CHAR(36) NOT NULL"),
    ("_ingested_at", "DATETIME2(0) NOT NULL"),
)


def ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe SQL identifier {name!r}")
    return f"[{name}]"


def qualified(schema: str, table: str) -> str:
    return f"{ident(schema)}.{ident(table)}"


def sql_type(col: Column) -> str:
    if col.type == "int":
        return "BIGINT"
    if col.type == "date":
        return "DATE"
    if col.type == "datetime":
        return "DATETIME2(0)"
    if col.type == "decimal":
        return f"DECIMAL({col.precision},{col.scale})"
    length = col.max_length or max([len(v) for v in col.enum or []] + [60])
    return f"NVARCHAR({length})"


def ensure_table(cur: Any, schema: str, name: str, table: Table) -> None:
    """Create the table, or add columns that appeared in the contract (additive schema
    evolution only: a removed or retyped column needs a migration, not a silent change)."""
    target = qualified(schema, name)
    exists = cur.execute(
        "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
        schema,
        name,
    ).fetchone()
    columns = [(c.name, f"{sql_type(c)} NULL") for c in table.columns] + list(LINEAGE_COLUMNS)
    if exists is None:
        body = ",\n  ".join(f"{ident(n)} {t}" for n, t in columns)
        cur.execute(f"CREATE TABLE {target} (\n  {body}\n)")
        return
    current = {
        r[0]
        for r in cur.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
            schema,
            name,
        ).fetchall()
    }
    for col_name, col_type in columns:
        if col_name not in current:
            nullable = col_type.replace("NOT NULL", "NULL")
            cur.execute(f"ALTER TABLE {target} ADD {ident(col_name)} {nullable}")


def _rows(df: pl.DataFrame) -> Iterator[list[tuple[Any, ...]]]:
    for start in range(0, df.height, CHUNK_ROWS):
        yield df.slice(start, CHUNK_ROWS).rows()


def _insert(cur: Any, target: str, columns: Sequence[str], df: pl.DataFrame) -> int:
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {target} ({', '.join(ident(c) for c in columns)}) VALUES ({placeholders})"
    cur.fast_executemany = True
    total = 0
    for chunk in _rows(df.select(list(columns))):
        if chunk:
            cur.executemany(sql, chunk)
            total += len(chunk)
    return total


def with_lineage(df: pl.DataFrame, extract_id: str, run_id: str) -> pl.DataFrame:
    return df.with_columns(
        pl.lit(extract_id).alias("_extract_id"),
        pl.lit(run_id).alias("_run_id"),
        pl.lit(datetime.now(UTC).replace(tzinfo=None, microsecond=0)).alias("_ingested_at"),
    )


def replace_partition(
    conn: Any,
    schema: str,
    name: str,
    table: Table,
    df: pl.DataFrame,
    *,
    extract_id: str,
    run_id: str,
) -> int:
    """Idempotent snapshot load: the rows of ``extract_id`` are replaced atomically."""
    cur = conn.cursor()
    ensure_table(cur, schema, name, table)
    target = qualified(schema, name)
    cur.execute(f"DELETE FROM {target} WHERE _extract_id = ?", extract_id)
    data = with_lineage(df, extract_id, run_id)
    return _insert(cur, target, data.columns, data)


def upsert(
    conn: Any,
    schema: str,
    name: str,
    table: Table,
    df: pl.DataFrame,
    *,
    extract_id: str,
    run_id: str,
) -> int:
    """Idempotent incremental load keyed on the contract's primary key: rows with the same
    key are replaced (late corrections from the source win), others are inserted."""
    cur = conn.cursor()
    ensure_table(cur, schema, name, table)
    target = qualified(schema, name)
    data = with_lineage(df, extract_id, run_id)
    staging = f"#stage_{name}"
    cur.execute(f"SELECT TOP 0 * INTO {staging} FROM {target}")
    _insert(cur, staging, data.columns, data)
    on = " AND ".join(f"t.{ident(k)} = s.{ident(k)}" for k in table.primary_key)
    cur.execute(f"DELETE t FROM {target} t JOIN {staging} s ON {on}")
    cols = ", ".join(ident(c) for c in data.columns)
    cur.execute(f"INSERT INTO {target} ({cols}) SELECT {cols} FROM {staging}")
    cur.execute(f"DROP TABLE {staging}")
    return data.height

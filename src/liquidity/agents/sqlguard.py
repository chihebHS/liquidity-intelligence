"""Static checks on model-written SQL, before it reaches the database.

Defence in depth: the database login is already read-only on two schemas; this layer
rejects anything that is not a single read query on those schemas, so that a
misbehaving or manipulated model fails early with a clear reason (which is fed back to
the model for a correction).
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

ALLOWED_SCHEMAS = frozenset({"marts", "forecast"})
FORBIDDEN_FUNCTIONS = ("openrowset", "opendatasource", "openquery", "xp_", "sp_", "fn_")
FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.TruncateTable,
    exp.Command,
    exp.Into,
    exp.Grant,
    exp.Transaction,
    exp.Use,
)
QUERY_ROOTS: tuple[type[exp.Expression], ...] = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class UnsafeSqlError(ValueError):
    pass


def validate_sql(sql: str) -> str:
    """Return the query normalised to T-SQL, or raise ``UnsafeSqlError`` with the reason."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="tsql") if s is not None]
    except ParseError as exc:
        raise UnsafeSqlError(f"SQL does not parse: {str(exc).splitlines()[0]}") from None
    if len(statements) != 1:
        raise UnsafeSqlError("exactly one statement is allowed")
    root = statements[0]
    if not isinstance(root, QUERY_ROOTS):
        raise UnsafeSqlError(f"only SELECT queries are allowed (got {root.key.upper()})")
    for node in root.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeSqlError(f"{node.key.upper()} is not allowed")
        if isinstance(node, exp.Func):
            name = (node.name or node.sql_name() or "").lower()
            if name.startswith(FORBIDDEN_FUNCTIONS):
                raise UnsafeSqlError(f"function {name} is not allowed")
    ctes = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    tables = list(root.find_all(exp.Table))
    if not tables:
        raise UnsafeSqlError("the query must read at least one table")
    for table in tables:
        name, schema = table.name.lower(), (table.db or "").lower()
        if not schema and name in ctes:
            continue
        if table.catalog:
            raise UnsafeSqlError("cross-database references are not allowed")
        if schema not in ALLOWED_SCHEMAS:
            raise UnsafeSqlError(
                f"table {table.sql(dialect='tsql')} is outside the allowed schemas "
                f"({', '.join(sorted(ALLOWED_SCHEMAS))}); qualify tables as marts.<name>"
            )
        if name.startswith("sys") or schema == "information_schema":
            raise UnsafeSqlError("system catalogs are not allowed")
    return root.sql(dialect="tsql")


def referenced_tables(sql: str) -> list[str]:
    root = sqlglot.parse_one(sql, read="tsql")
    ctes = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    return sorted(
        {
            f"{t.db}.{t.name}".lower()
            for t in root.find_all(exp.Table)
            if t.db or t.name.lower() not in ctes
        }
    )

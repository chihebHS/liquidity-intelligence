"""Semantic catalog given to the SQL agent.

Columns and types come from the database itself (``INFORMATION_SCHEMA``, read with the
agent's own read-only login, so the agent only ever sees what it may query); descriptions
come from the dbt manifest (the same text as the dbt docs) and, for forecast views, from
this module. Two levels keep prompts within Groq's 8 000 tokens/minute: a one-line index
of all tables for table selection, then full column detail for the chosen tables only.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from liquidity.common.config import Settings
from liquidity.common.sql import connect_agent

# dbt writes its artefacts to DBT_TARGET_PATH in containers (the image is read-only).
MANIFEST = (
    Path(
        os.environ.get("DBT_TARGET_PATH") or Path(__file__).resolve().parents[3] / "dbt" / "target"
    )
    / "manifest.json"
)
SCHEMAS = ("marts", "forecast")

FORECAST_DOCS: dict[str, tuple[str, dict[str, str]]] = {
    "v_latest_run": (
        "The latest 13-week cash forecast run: origin date (forecast date) and assumptions.",
        {
            "origin": "forecast date; week 1 starts the day after",
            "assumptions": "JSON of the estimated parameters",
        },
    ),
    "v_latest_cash_weekly": (
        "Latest 13-week cash forecast, one row per scenario and week (1-13). Amounts in EUR, "
        "outflows negative. Scenarios: base, late_payers, sales_down_15, key_account_default.",
        {
            "closing_cash_eur": "forecast bank balance at the end of the week",
            "liquidity_eur": "closing cash + undrawn revolving credit facility",
            "net_flow_eur": "sum of all flows of the week",
        },
    ),
    "v_latest_cash_components": (
        "Breakdown of the latest forecast by week, category and component (open_ar, "
        "future_sales, open_ap, future_purchases, recurring). Explains why a week moves.",
        {"amount_eur": "EUR, outflows negative"},
    ),
    "v_latest_scenarios": (
        "One row per scenario of the latest forecast: ending cash, lowest cash and its week, "
        "lowest liquidity, weeks below the cash buffer.",
        {},
    ),
    "v_latest_backtest": (
        "Accuracy of the forecast method on past dates: errors as fractions "
        "(receipts_wape 0.10 = 10 %), cash errors in EUR (positive = forecast too high).",
        {},
    ),
}


@dataclass
class TableDoc:
    schema: str
    name: str
    description: str
    columns: list[tuple[str, str, str]] = field(default_factory=list)  # name, type, doc

    @property
    def qualified(self) -> str:
        return f"{self.schema}.{self.name}"

    def index_line(self) -> str:
        first = self.description.split(". ")[0].rstrip(".")
        return f"- {self.qualified}: {first}"

    def detail(self) -> str:
        lines = [f"TABLE {self.qualified} -- {self.description}"]
        for name, sql_type, doc in self.columns:
            lines.append(f"  {name} {sql_type}{' -- ' + doc if doc else ''}")
        return "\n".join(lines)


@dataclass
class Catalog:
    tables: dict[str, TableDoc]

    def index(self) -> str:
        return "\n".join(t.index_line() for t in self.tables.values())

    def details(self, names: list[str]) -> str:
        return "\n\n".join(self.tables[n].detail() for n in names if n in self.tables)


def _manifest_docs(path: Path) -> dict[str, tuple[str, dict[str, str]]]:
    if not path.exists():
        return {}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    docs: dict[str, tuple[str, dict[str, str]]] = {}
    for node in manifest.get("nodes", {}).values():
        if node.get("resource_type") == "model" and node.get("schema") == "marts":
            columns = {c: (v.get("description") or "") for c, v in node["columns"].items()}
            docs[node["name"]] = (" ".join((node.get("description") or "").split()), columns)
    return docs


def _sql_type(row: Any) -> str:
    kind, precision, scale = row[3], row[5], row[6]
    if kind in ("decimal", "numeric"):
        return f"decimal({precision},{scale})"
    if kind in ("varchar", "nvarchar", "char", "nchar"):
        return "text"
    return str(kind)


def load_catalog(settings: Settings, manifest: Path = MANIFEST) -> Catalog:
    docs = {**_manifest_docs(manifest), **FORECAST_DOCS}
    with connect_agent(settings) as conn:
        rows = (
            conn.cursor()
            .execute(
                "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH,"
                " NUMERIC_PRECISION, NUMERIC_SCALE FROM INFORMATION_SCHEMA.COLUMNS"
                " WHERE TABLE_SCHEMA IN ('marts', 'forecast') ORDER BY TABLE_SCHEMA, TABLE_NAME,"
                " ORDINAL_POSITION"
            )
            .fetchall()
        )
    tables: dict[str, TableDoc] = {}
    for row in rows:
        schema, name, column = row[0], row[1], row[2]
        if schema == "forecast" and not name.startswith("v_latest"):
            continue  # agents read the curated latest views, not run history
        key = f"{schema}.{name}"
        description, column_docs = docs.get(name, ("", {}))
        table = tables.setdefault(key, TableDoc(schema, name, description))
        table.columns.append((column, _sql_type(row), column_docs.get(column, "")))
    return Catalog(tables)

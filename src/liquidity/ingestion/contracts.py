"""Data contracts: the YAML files in ``contracts/`` parsed into typed models."""

from __future__ import annotations

import os
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

# Repository checkout by default; deployed packages (Azure Functions) set LIQ_CONTRACTS_DIR.
CONTRACTS_DIR = Path(
    os.environ.get("LIQ_CONTRACTS_DIR") or Path(__file__).resolve().parents[3] / "contracts"
)

ColumnType = Literal["string", "int", "date", "datetime", "decimal"]


class ContractViolation(Exception):
    """The input breaks the contract as a whole (missing table or column, bad checksum):
    nothing from it may be loaded."""


class Column(BaseModel):
    name: str
    type: ColumnType
    required: bool = False
    max_length: int | None = None
    pattern: str | None = None
    enum: list[str] | None = None
    min: Decimal | None = None
    max: Decimal | None = None
    precision: int | None = None
    scale: int | None = None
    references: str | None = None

    @model_validator(mode="after")
    def _decimal_needs_precision(self) -> Column:
        if self.type == "decimal" and (self.precision is None or self.scale is None):
            raise ValueError(f"{self.name}: decimal columns need precision and scale")
        if self.references and self.references.count(".") != 1:
            raise ValueError(f"{self.name}: references must be 'table.column'")
        return self

    @property
    def reference(self) -> tuple[str, str] | None:
        if not self.references:
            return None
        table, column = self.references.split(".")
        return table, column


class Table(BaseModel):
    name: str = ""
    description: str = ""
    primary_key: list[str]
    columns: list[Column]
    row_checks: list[str] = Field(default_factory=list)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)

    @model_validator(mode="after")
    def _pk_columns_exist(self) -> Table:
        missing = set(self.primary_key) - set(self.column_names)
        if missing:
            raise ValueError(f"primary key columns not declared: {sorted(missing)}")
        return self


class Contract(BaseModel):
    contract: str
    version: str
    owner: str
    schema_version: str
    tables: dict[str, Table]

    @model_validator(mode="after")
    def _name_tables_and_check_references(self) -> Contract:
        for name, table in self.tables.items():
            table.name = name
        for table in self.tables.values():
            for col in table.columns:
                if col.reference:
                    ref_table, ref_col = col.reference
                    if ref_table not in self.tables:
                        raise ValueError(f"{table.name}.{col.name}: unknown table {ref_table}")
                    if ref_col not in self.tables[ref_table].column_names:
                        raise ValueError(f"{table.name}.{col.name}: unknown column {ref_col}")
        return self

    def load_order(self) -> list[str]:
        """Tables sorted so that every referenced table comes first."""
        deps = {
            name: {c.reference[0] for c in t.columns if c.reference and c.reference[0] != name}
            for name, t in self.tables.items()
        }
        order: list[str] = []
        while deps:
            ready = sorted(n for n, d in deps.items() if d <= set(order))
            if not ready:
                raise ValueError(f"circular references between {sorted(deps)}")
            order += ready
            for n in ready:
                del deps[n]
        return order


@lru_cache(maxsize=8)
def load_contract(name: str, directory: Path = CONTRACTS_DIR) -> Contract:
    data = yaml.safe_load((directory / f"{name}.yaml").read_text(encoding="utf-8"))
    return Contract.model_validate(data)

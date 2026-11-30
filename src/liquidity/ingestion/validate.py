"""Contract enforcement on one table.

Input: a DataFrame of raw strings, as read from the source file. Output: typed valid rows,
quarantined rows (original strings plus the list of broken rules) and per-rule counts.
Rows are never silently fixed: a value either satisfies the contract or is quarantined.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import polars as pl

from liquidity.ingestion.checks import CheckContext, resolve
from liquidity.ingestion.contracts import Column, ContractViolation, Table

ERRORS = "_errors"
DUPLICATE_ROW = "duplicate_row"


@dataclass
class ValidationResult:
    table: str
    valid: pl.DataFrame
    quarantine: pl.DataFrame
    rule_counts: dict[str, int]
    rows_in: int
    dropped_columns: list[str] = field(default_factory=list)

    @property
    def rows_valid(self) -> int:
        return self.valid.height

    @property
    def rows_quarantined(self) -> int:
        return self.quarantine.height


def polars_type(col: Column) -> pl.DataType:
    if col.type == "int":
        return pl.Int64()
    if col.type == "date":
        return pl.Date()
    if col.type == "datetime":
        return pl.Datetime("us")
    if col.type == "decimal":
        return pl.Decimal(col.precision or 18, col.scale or 0)  # contract enforces both
    return pl.String()


def _typed(col: Column) -> pl.Expr:
    raw = pl.col(col.name)
    if col.type == "int":
        return raw.cast(pl.Int64, strict=False)
    if col.type == "date":
        return raw.str.to_date("%Y-%m-%d", strict=False)
    if col.type == "datetime":
        return raw.str.to_datetime("%Y-%m-%dT%H:%M:%S", strict=False, time_unit="us")
    if col.type == "decimal":
        return raw.cast(polars_type(col), strict=False)
    return raw


def _format_ok(col: Column) -> pl.Expr:
    """True when a non-null raw value has the right lexical form. Decimal casts would
    silently truncate extra digits, so the scale is enforced on the text."""
    raw = pl.col(col.name)
    if col.type == "decimal":
        digits = (col.precision or 18) - (col.scale or 0)
        return raw.str.contains(rf"^-?\d{{1,{digits}}}(\.\d{{1,{col.scale}}})?$")
    if col.type == "int":
        return raw.str.contains(r"^-?\d{1,18}$")
    if col.type in ("date", "datetime"):
        return _typed(col).is_not_null()
    return pl.lit(True)


def _column_rules(col: Column, refs: dict[str, pl.Series]) -> list[tuple[str, pl.Expr]]:
    raw, typed = pl.col(col.name), pl.col(f"__t_{col.name}")
    present = raw.is_not_null()
    rules: list[tuple[str, pl.Expr]] = []
    if col.required:
        rules.append((f"{col.name}:required", ~present))
    rules.append((f"{col.name}:type", present & ~_format_ok(col)))
    if col.pattern:
        rules.append((f"{col.name}:pattern", present & ~raw.str.contains(col.pattern)))
    if col.enum:
        rules.append((f"{col.name}:enum", present & ~raw.is_in(col.enum)))
    if col.max_length:
        rules.append((f"{col.name}:max_length", raw.str.len_chars() > col.max_length))
    if col.min is not None:
        rules.append((f"{col.name}:min", _numeric(col, typed) < float(col.min)))
    if col.max is not None:
        rules.append((f"{col.name}:max", _numeric(col, typed) > float(col.max)))
    if col.reference:
        key = col.references or ""
        if key not in refs:
            raise ContractViolation(f"reference {key} not available for {col.name}")
        rules.append(
            (f"{col.name}:reference", typed.is_not_null() & ~typed.is_in(refs[key].implode()))
        )
    return [(name, expr.fill_null(False)) for name, expr in rules]


def _numeric(col: Column, typed: pl.Expr) -> pl.Expr:
    if col.type not in ("int", "decimal"):
        raise ValueError(f"{col.name}: min/max only apply to numeric columns")
    # Bounds are coarse business limits: comparing as Float64 is exact enough.
    return typed.cast(pl.Float64)


def validate(
    raw: pl.DataFrame, table: Table, *, as_of: date, refs: dict[str, pl.Series] | None = None
) -> ValidationResult:
    refs = refs or {}
    missing = [c for c in table.column_names if c not in raw.columns]
    if missing:
        raise ContractViolation(f"{table.name}: missing columns {missing}")
    dropped = [c for c in raw.columns if c not in table.column_names]
    rows_in = raw.height

    df = raw.select(
        [
            pl.when(pl.col(c).cast(pl.String).str.strip_chars() == "")
            .then(None)
            .otherwise(pl.col(c).cast(pl.String))
            .alias(c)
            for c in table.column_names
        ]
    )
    counts: Counter[str] = Counter()
    deduped = df.unique(maintain_order=True)
    if deduped.height < df.height:
        counts[DUPLICATE_ROW] = df.height - deduped.height
    df = deduped.with_columns([_typed(c).alias(f"__t_{c.name}") for c in table.columns])

    rules = [rule for col in table.columns for rule in _column_rules(col, refs)]
    rules.append(
        (
            "primary_key:conflict",
            pl.struct(table.primary_key).is_duplicated()
            & pl.all_horizontal([pl.col(k).is_not_null() for k in table.primary_key]),
        )
    )
    typed_view = [pl.col(f"__t_{c.name}").alias(c.name) for c in table.columns]
    ctx = CheckContext(as_of=as_of)
    checks = [resolve(spec, ctx) for spec in table.row_checks]

    flags = df.select([expr.alias(name) for name, expr in rules])
    if checks:
        typed_df = df.select(typed_view)
        flags = flags.hstack(typed_df.select([expr.alias(name) for name, expr in checks]))

    for name in flags.columns:
        counts[name] += int(flags[name].sum())
    errors = flags.select(
        pl.concat_list([pl.when(pl.col(n)).then(pl.lit(n)).otherwise(None) for n in flags.columns])
        .list.drop_nulls()
        .alias(ERRORS)
    )[ERRORS]
    bad = errors.list.len() > 0

    valid = df.filter(~bad).select(typed_view)
    quarantine = (
        df.select(table.column_names).with_columns(errors.list.join(";").alias(ERRORS)).filter(bad)
    )
    return ValidationResult(
        table=table.name,
        valid=valid,
        quarantine=quarantine,
        rule_counts={k: v for k, v in sorted(counts.items()) if v},
        rows_in=rows_in,
        dropped_columns=dropped,
    )

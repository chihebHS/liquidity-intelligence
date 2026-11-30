"""Named row checks referenced by contracts (``row_checks``).

Each check returns a boolean expression that is True where the row VIOLATES the rule.
Checks run on typed columns; a null operand never counts as a violation here (nulls are
caught by the ``required`` rules), hence the ``fill_null(False)``.
A check may take one argument: ``not_after_as_of:issue_date``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import polars as pl


@dataclass(frozen=True)
class CheckContext:
    as_of: date


CheckFn = Callable[[str | None, CheckContext], pl.Expr]
REGISTRY: dict[str, CheckFn] = {}


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def register(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn

    return register


def resolve(spec: str, ctx: CheckContext) -> tuple[str, pl.Expr]:
    name, _, arg = spec.partition(":")
    if name not in REGISTRY:
        raise KeyError(f"unknown row check {name!r}")
    return spec, REGISTRY[name](arg or None, ctx).fill_null(False)


@check("due_on_or_after_issue")
def _due_after_issue(_: str | None, __: CheckContext) -> pl.Expr:
    return pl.col("due_date") < pl.col("issue_date")


@check("due_on_or_after_invoice")
def _due_after_invoice(_: str | None, __: CheckContext) -> pl.Expr:
    return pl.col("due_date") < pl.col("invoice_date")


@check("gross_is_net_plus_vat")
def _gross(_: str | None, __: CheckContext) -> pl.Expr:
    return pl.col("gross_amount") != pl.col("net_amount") + pl.col("vat_amount")


@check("gross_eur_is_net_plus_vat_eur")
def _gross_eur(_: str | None, __: CheckContext) -> pl.Expr:
    return pl.col("gross_amount_eur") != pl.col("net_amount_eur") + pl.col("vat_amount_eur")


@check("not_after_as_of")
def _not_after_as_of(column: str | None, ctx: CheckContext) -> pl.Expr:
    if not column:
        raise ValueError("not_after_as_of needs a column: not_after_as_of:<column>")
    return pl.col(column) > pl.lit(ctx.as_of)


@check("write_off_consistent")
def _write_off(_: str | None, __: CheckContext) -> pl.Expr:
    written_off = pl.col("status") == "written_off"
    has_details = (
        pl.col("written_off_date").is_not_null() & pl.col("written_off_amount_eur").is_not_null()
    )
    return written_off != has_details


@check("one_sided_gl_line")
def _one_sided(_: str | None, __: CheckContext) -> pl.Expr:
    debit, credit = pl.col("debit_eur"), pl.col("credit_eur")
    return (debit > 0) == (credit > 0)


@check("non_zero_amount")
def _non_zero(_: str | None, __: CheckContext) -> pl.Expr:
    return pl.col("amount_eur") == 0

"""Exact money arithmetic for the simulator.

Every amount is an ``int`` number of cents. Floats never touch the books: conversion
rates are ``Decimal`` and rounding is explicit (half-up, as accounting systems do).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

ONE = Decimal(1)


def to_cents(amount: Decimal | int | str) -> int:
    """Convert a major-unit amount (e.g. ``Decimal("12.345")``) to cents, half-up."""
    return int((Decimal(amount) * 100).quantize(ONE, rounding=ROUND_HALF_UP))


def round_cents(value: Decimal) -> int:
    return int(value.quantize(ONE, rounding=ROUND_HALF_UP))


def fx_to_eur(amount_fx_cents: int, rate_per_eur: Decimal) -> int:
    """Foreign-currency cents -> EUR cents. ``rate_per_eur`` follows the ECB quotation
    (units of foreign currency for one euro, e.g. 1.0850 USD)."""
    if rate_per_eur == ONE:
        return amount_fx_cents
    return round_cents(Decimal(amount_fx_cents) / rate_per_eur)


def eur_to_fx(amount_eur_cents: int, rate_per_eur: Decimal) -> int:
    if rate_per_eur == ONE:
        return amount_eur_cents
    return round_cents(Decimal(amount_eur_cents) * rate_per_eur)


def apply_rate(amount_cents: int, rate: Decimal) -> int:
    """Percentage-style multiplication (VAT, interest) on cents, half-up."""
    return round_cents(Decimal(amount_cents) * rate)


def allocate(total_cents: int, weights: Sequence[Decimal | float]) -> list[int]:
    """Split ``total_cents`` proportionally to ``weights`` with the largest-remainder
    method, so the parts always add back to the exact total."""
    if not weights:
        raise ValueError("weights must not be empty")
    w = [Decimal(str(x)) for x in weights]
    if any(x < 0 for x in w):
        raise ValueError("weights must be non-negative")
    w_sum = sum(w)
    if w_sum == 0:
        raise ValueError("weights must not all be zero")
    sign = -1 if total_cents < 0 else 1
    total = abs(total_cents)
    raw = [Decimal(total) * x / w_sum for x in w]
    parts = [int(r) for r in raw]  # floor for non-negative values
    remainder = total - sum(parts)
    order = sorted(range(len(raw)), key=lambda i: (raw[i] - parts[i], -i), reverse=True)
    for i in order[:remainder]:
        parts[i] += 1
    return [sign * p for p in parts]


def fmt(cents: int) -> str:
    """Cents -> fixed two-decimal string (``-1234`` -> ``"-12.34"``)."""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}{c // 100}.{c % 100:02d}"

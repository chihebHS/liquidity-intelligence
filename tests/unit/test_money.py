from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from liquidity.erp_simulator.money import allocate, apply_rate, eur_to_fx, fmt, fx_to_eur, to_cents


def test_to_cents_rounds_half_up() -> None:
    assert to_cents(Decimal("0.005")) == 1
    assert to_cents(Decimal("12.344")) == 1234
    assert to_cents("-1.005") == -101


def test_fmt() -> None:
    assert fmt(0) == "0.00"
    assert fmt(5) == "0.05"
    assert fmt(-123456) == "-1234.56"


def test_fx_conversion_uses_ecb_quotation() -> None:
    # 1 EUR = 1.0850 USD -> 108.50 USD is 100.00 EUR
    assert fx_to_eur(10850, Decimal("1.0850")) == 10000
    assert eur_to_fx(10000, Decimal("1.0850")) == 10850
    assert fx_to_eur(12345, Decimal(1)) == 12345


def test_apply_rate() -> None:
    assert apply_rate(10001, Decimal("0.20")) == 2000
    assert apply_rate(10003, Decimal("0.20")) == 2001


@given(
    total=st.integers(min_value=-(10**12), max_value=10**12),
    weights=st.lists(st.integers(min_value=0, max_value=1000), min_size=1, max_size=12).filter(
        lambda w: sum(w) > 0
    ),
)
def test_allocate_always_sums_to_total(total: int, weights: list[int]) -> None:
    parts = allocate(total, weights)
    assert sum(parts) == total
    assert len(parts) == len(weights)
    for part, w in zip(parts, weights, strict=True):
        if w == 0:
            assert part == 0


def test_allocate_rejects_bad_weights() -> None:
    with pytest.raises(ValueError):
        allocate(100, [])
    with pytest.raises(ValueError):
        allocate(100, [0, 0])
    with pytest.raises(ValueError):
        allocate(100, [1, -1])

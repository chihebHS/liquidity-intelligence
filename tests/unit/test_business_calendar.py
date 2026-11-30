from datetime import date

from liquidity.erp_simulator.business_calendar import (
    easter_sunday,
    following,
    is_business_day,
    month_end,
    preceding,
)


def test_easter() -> None:
    assert easter_sunday(2024) == date(2024, 3, 31)
    assert easter_sunday(2025) == date(2025, 4, 20)
    assert easter_sunday(2026) == date(2026, 4, 5)


def test_french_holidays_are_not_business_days() -> None:
    assert not is_business_day(date(2025, 7, 14))  # Bastille Day, Monday
    assert not is_business_day(date(2024, 4, 1))  # Easter Monday
    assert not is_business_day(date(2025, 5, 29))  # Ascension
    assert is_business_day(date(2025, 7, 15))


def test_rolling_conventions() -> None:
    assert following(date(2025, 8, 15)) == date(2025, 8, 18)  # Friday holiday -> Monday
    assert preceding(date(2025, 6, 28)) == date(2025, 6, 27)  # Saturday -> Friday
    assert month_end(2024, 2) == date(2024, 2, 29)
    assert month_end(2025, 12) == date(2025, 12, 31)

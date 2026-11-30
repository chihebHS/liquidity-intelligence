"""Simulation parameters: the fictitious company and the scenario it lives through.

Company: *Arvel Distribution SAS*, a French B2B distributor of industrial supplies,
~85 M EUR revenue, ~420 customers in 8 countries (EUR, USD, GBP, CHF), ~140 suppliers.

Planted events (documented so that analysts and agents can be evaluated against them):

1. ``key_account_distress``: the largest strategic customer starts paying late
   (+45 days), pays more in instalments, defaults on part of its invoices, and orders less.
2. ``supplier_inflation``: goods purchase prices rise, compressing the gross margin.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator


class KeyAccountDistress(BaseModel):
    enabled: bool = True
    start: date = date(2026, 4, 1)
    extra_delay_days: int = 45
    partial_payment_prob: float = 0.5
    default_prob: float = 0.12
    volume_drop: float = 0.35  # share of orders lost from ``start`` + 60 days


class SupplierInflation(BaseModel):
    enabled: bool = True
    start: date = date(2025, 9, 1)
    price_increase: float = 0.06


class Scenario(BaseModel):
    key_account_distress: KeyAccountDistress = Field(default_factory=KeyAccountDistress)
    supplier_inflation: SupplierInflation = Field(default_factory=SupplierInflation)


class SimulationConfig(BaseModel):
    company_name: str = "Arvel Distribution SAS"
    seed: int = 42
    start: date = date(2023, 9, 1)
    as_of: date = date(2026, 10, 31)
    # Multiplies invoice volumes; tests use a small scale to stay fast.
    scale: float = Field(default=1.0, gt=0, le=5)

    n_customers: int = Field(default=420, ge=20)
    n_suppliers: int = Field(default=140, ge=15)

    gross_margin: float = 0.31
    annual_growth: float = 0.05
    inventory_target_days: int = 55

    headcount: int = 180
    avg_monthly_salary_eur: Decimal = Decimal("3900")
    social_charges_rate: Decimal = Decimal("0.42")
    annual_salary_raise: Decimal = Decimal("0.03")

    quarterly_rent_eur: Decimal = Decimal("185000")
    monthly_fees_eur: Decimal = Decimal("46000")
    monthly_telecom_eur: Decimal = Decimal("8500")
    monthly_utilities_eur: Decimal = Decimal("23000")
    freight_rate_of_sales: Decimal = Decimal("0.025")

    opening_cash_eur: Decimal = Decimal("6000000")
    opening_inventory_eur: Decimal = Decimal("10000000")
    opening_capital_eur: Decimal = Decimal("1500000")
    loan_outstanding_eur: Decimal = Decimal("4500000")
    loan_rate: Decimal = Decimal("0.041")
    loan_remaining_months: int = 60

    rcf_limit_eur: Decimal = Decimal("5000000")
    rcf_maturity: date = date(2028, 6, 30)

    scenario: Scenario = Field(default_factory=Scenario)

    def sized(self) -> SimulationConfig:
        """Return the config with the company's fixed costs and balance sheet resized by
        ``scale``, so that a small test company stays as healthy as the full-size one.
        (Invoice volumes are scaled by the engine.)"""
        if self.scale == 1:
            return self
        k = Decimal(str(self.scale))
        money_fields = (
            "quarterly_rent_eur",
            "monthly_fees_eur",
            "monthly_telecom_eur",
            "monthly_utilities_eur",
            "opening_cash_eur",
            "opening_inventory_eur",
            "opening_capital_eur",
            "loan_outstanding_eur",
            "rcf_limit_eur",
        )
        update: dict[str, object] = {
            f: (getattr(self, f) * k).quantize(Decimal("0.01")) for f in money_fields
        }
        update["headcount"] = max(1, round(self.headcount * self.scale))
        return self.model_copy(update=update)

    @model_validator(mode="after")
    def _check_dates(self) -> SimulationConfig:
        if self.as_of <= self.start:
            raise ValueError("as_of must be after start")
        return self

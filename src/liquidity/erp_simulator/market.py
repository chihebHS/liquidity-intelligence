"""Synthetic daily FX reference rates used by the ERP (ECB quotation: foreign units per EUR).

Rates follow a geometric Brownian motion with a mild drift, are published on business
days only and quoted with 4 decimals. Weekend and holiday lookups use the last
published rate, as an ERP rate table does.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal

import numpy as np

from liquidity.erp_simulator.business_calendar import days, is_business_day

# currency -> (rate at start, annual drift, annual volatility)
FX_PARAMS: dict[str, tuple[float, float, float]] = {
    "USD": (1.0850, 0.010, 0.075),
    "GBP": (0.8650, 0.005, 0.055),
    "CHF": (0.9550, -0.015, 0.060),
}

_Q = Decimal("0.0001")


class FxTable:
    def __init__(self, rng: np.random.Generator, start: date, end: date) -> None:
        self.published: dict[str, dict[date, Decimal]] = {}
        dt = 1.0 / 252
        for ccy, (s0, mu, sigma) in FX_PARAMS.items():
            level = s0
            series: dict[date, Decimal] = {}
            for d in days(start, end):
                if series and not is_business_day(d):
                    continue  # the start date always gets a rate so lookups never fail
                if series:
                    z = float(rng.standard_normal())
                    level *= math.exp((mu - 0.5 * sigma**2) * dt + sigma * math.sqrt(dt) * z)
                series[d] = Decimal(str(level)).quantize(_Q)
            self.published[ccy] = series
        self._start = start

    def rate(self, currency: str, on: date) -> Decimal:
        if currency == "EUR":
            return Decimal(1)
        series = self.published[currency]
        # Items that predate the period (opening balances) are carried at the opening rate.
        d = max(on, self._start)
        while d not in series:
            d -= timedelta(days=1)
        return series[d]

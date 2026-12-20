"""Breakeven utilisation: the share of hours a GPU must be rented to cover its costs.

Costs are assumptions (see settings.py). Per GPU-hour:
  fixed = capex / (years * 8760) + capex * cost_of_capital / 8760 + opex   (paid even when idle)
  power = kW * PUE * $/kWh                                                (paid only when rented)
Breakeven u solves  u * (price - power) = fixed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from . import settings as C


@dataclass(frozen=True)
class Assumptions:
    capex: float
    years: float = C.DEPRECIATION_YEARS
    cost_of_capital: float = C.COST_OF_CAPITAL
    power_kw: float = 1.3
    pue: float = C.PUE
    usd_per_kwh: float = C.ELECTRICITY_USD_PER_KWH
    fixed_opex_hr: float = C.FIXED_OPEX_USD_PER_GPU_HR

    @property
    def depreciation_hr(self) -> float:
        return self.capex / (self.years * C.HOURS_PER_YEAR)

    @property
    def financing_hr(self) -> float:
        return self.capex * self.cost_of_capital / C.HOURS_PER_YEAR

    @property
    def fixed_hr(self) -> float:
        return self.depreciation_hr + self.financing_hr + self.fixed_opex_hr

    @property
    def power_hr(self) -> float:
        return self.power_kw * self.pue * self.usd_per_kwh


def assumptions_for(gpu: str, **overrides) -> Assumptions:
    a = Assumptions(capex=C.CAPEX_PER_GPU_USD[gpu], power_kw=C.POWER_KW_PER_GPU[gpu])
    return replace(a, **overrides) if overrides else a


def breakeven_utilisation(price: float, a: Assumptions) -> float:
    """Utilisation at which profit per GPU-hour is zero. >1 means no utilisation can break even."""
    margin = price - a.power_hr
    return np.inf if margin <= 0 else a.fixed_hr / margin


def breakeven_table(list_prices: dict[str, float]) -> pd.DataFrame:
    rows = []
    for gpu, price in list_prices.items():
        a = assumptions_for(gpu)
        band = C.CAPEX_RANGE_PCT
        low, mid, high = (breakeven_utilisation(price, replace(a, capex=a.capex * f)) * 100
                          for f in (1 - band, 1, 1 + band))
        rows.append({"gpu": gpu, "nebius_usd_hr": price, "must_be_rented_pct": mid,
                     f"if_hardware_{band:.0%}_cheaper": low, f"if_hardware_{band:.0%}_dearer": high})
    return pd.DataFrame(rows)

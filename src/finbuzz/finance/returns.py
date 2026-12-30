"""Growth of money over time."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

YEAR_DAYS = 365
# From a loss of 99.99% a year to growth of 100,000 times a year.
LOWEST, HIGHEST, POINTS = math.log(1e-4), math.log(1e5), 4000


class NoRate(ValueError):
    """These payments have no yearly rate, or more than one. `rates` holds what was found."""

    def __init__(self, why: str, rates: tuple[float, ...] = ()) -> None:
        super().__init__(why)
        self.rates = rates


@dataclass(frozen=True)
class Grown:
    value: float
    paid: float
    monthly_rate: float


def monthly_rate(yearly: float, effective: bool = True) -> float:
    return (1 + yearly) ** (1 / 12) - 1 if effective else yearly / 12


def sip_value(
    monthly: float, yearly: float, months: int, *, step_up: float = 0.0, at_start: bool = True,
    effective: bool = True,
) -> Grown:  # fmt: skip
    """Month by month, so a yearly raise and both payment times use one rule."""
    rate = monthly_rate(yearly, effective)
    value = paid = 0.0
    for month in range(months):
        amount = monthly * (1 + step_up) ** (month // 12)
        paid += amount
        value = (value + amount) * (1 + rate) if at_start else value * (1 + rate) + amount
    return Grown(value, paid, rate)


def lump_sum(amount: float, yearly: float, years: float) -> float:
    return amount * (1 + yearly) ** years


def years_between(start: date, end: date) -> float:
    return (end - start).days / YEAR_DAYS


def cagr(start_value: float, end_value: float, years: float) -> float:
    """The steady yearly rate that turns the first value into the last."""
    if start_value <= 0 or end_value < 0 or years <= 0:
        raise ValueError("a yearly growth rate needs a value above zero and a time above zero")
    return (end_value / start_value) ** (1 / years) - 1


def real(nominal: float, inflation: float) -> float:
    """The return after prices rose. Division, not subtraction."""
    return (1 + nominal) / (1 + inflation) - 1


def xirr(flows: Sequence[tuple[date, float]]) -> float:
    """Yearly return on dated payments: money in is negative, money out is positive.

    Every rate that fits is looked for. Payments that change direction more than once can have
    several; then none of them is "the" return, and `NoRate` says so.
    """
    from scipy.optimize import brentq

    if not any(a > 0 for _, a in flows) or not any(a < 0 for _, a in flows):
        raise NoRate("a return needs money that went in and money that came out")
    first = min(day for day, _ in flows)
    years = np.array([(day - first).days / YEAR_DAYS for day, _ in flows])
    amounts = np.array([amount for _, amount in flows], dtype=float)
    if not years.any():
        raise NoRate("all payments are on the same day, so no time passed")

    def worth(log_growth: float) -> float:
        return float(np.sum(amounts * np.exp(-log_growth * years)))

    grid = np.linspace(LOWEST, HIGHEST, POINTS)
    values = [worth(g) for g in grid]
    steps = zip(grid, grid[1:], values, values[1:], strict=False)
    found = [math.expm1(brentq(worth, a, b, xtol=1e-14)) for a, b, x, y in steps if x * y < 0]
    found += [math.expm1(g) for g, v in zip(grid, values, strict=True) if v == 0]
    if not found:
        raise NoRate(_why_none(years, amounts, values))
    if len(found) > 1:
        raise NoRate("these payments fit more than one yearly rate", tuple(sorted(found)))
    return float(found[0])


def _why_none(years: np.ndarray, amounts: np.ndarray, values: list[float]) -> str:
    """Far above the range only the first payments count, far below it only the last."""
    first, last = amounts[years == 0].sum(), amounts[years == years.max()].sum()
    beyond = first * values[-1] < 0 or last * values[0] < 0
    if beyond and years.max() < 1:
        return "the time is too short for a yearly rate: it would be far beyond any real one"
    if last * values[0] < 0:
        return "almost everything was lost, so a yearly rate says nothing"
    if beyond:
        return "the growth is far beyond any real yearly rate, so check the payments"
    return "no yearly rate fits these payments"


def twr(points: Sequence[tuple[float, float]]) -> float:
    """Time-weighted return of the whole period: how the money did, whatever was added.

    Each point is (value just before the payment, payment added at that moment). The payment of
    the last point is not used.
    """
    grown = 1.0
    for (value, added), (after, _) in zip(points, points[1:], strict=False):
        if value + added <= 0:
            raise ValueError("the account was empty, so its return is not defined")
        grown *= after / (value + added)
    return grown - 1


def simple(prices: pd.Series) -> pd.Series:
    """Period returns. The first one does not exist and is left out."""
    return prices.pct_change(fill_method=None).iloc[1:]


def rolling(prices: pd.Series, years: int) -> pd.Series:
    """Yearly return of every holding period of this length, by the day it ended.

    It starts from the last price on or before the same calendar day `years` earlier.
    """
    before = prices.index.searchsorted(prices.index - pd.DateOffset(years=years), side="right") - 1
    held = before >= 0
    ends = prices[held]
    grown = ends.to_numpy() / prices.to_numpy()[before[held]]
    return pd.Series(grown ** (1 / years) - 1, index=ends.index)

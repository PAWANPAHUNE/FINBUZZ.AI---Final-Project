"""What a company may be worth under stated assumptions. Always several cases, never one number."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

YEARS = 10


def cash_value(cash: float, growth: float, discount: float, forever: float) -> float:
    """Today's worth of ten years of cash and of all that comes after, in the money of `cash`.

    Growth holds for five years and then falls in equal steps to `forever`. Cash comes at the end
    of each year. Rates are fractions: 0.12 is 12%.
    """
    if cash <= 0:
        raise ValueError("the company must earn cash")
    worth = 0.0
    for year, rate in enumerate(_rates(growth, discount, forever), 1):
        cash *= 1 + rate
        worth += cash / (1 + discount) ** year
    return worth + cash * (1 + forever) / (discount - forever) / (1 + discount) ** YEARS


def _rates(growth: float, discount: float, forever: float) -> list[float]:
    if discount - forever < 0.01:
        raise ValueError("the discount rate must be at least 1% above the growth for ever")
    step = (growth - forever) / (YEARS - 5)
    return [growth if year <= 5 else growth - step * (year - 5) for year in range(1, YEARS + 1)]


def owners_value(
    equity: float, earns: float, growth: float, discount: float, forever: float
) -> float:
    """Today's worth of the profit that growth does not keep in the company.

    `equity` is the money of the owners in it and `earns` the profit on it, 0.3 for 30%. To grow
    by a tenth, a company needs a tenth more stock, shops and debts of customers, so `equity`
    must grow as well, and only the rest of the profit can be paid out. Debt grows along.
    """
    if equity <= 0 or earns <= 0:
        raise ValueError("the company must earn a profit on money of its owners")
    worth = 0.0
    for year, rate in enumerate(_rates(growth, discount, forever), 1):
        worth += equity * (earns - rate) / (1 + discount) ** year
        equity *= 1 + rate
    return worth + equity * (earns - forever) / (discount - forever) / (1 + discount) ** YEARS


def for_one_share(worth: float, debt: float, cash: float, shares: float) -> float:
    """What is left for the owners when the debt is paid. It can be nothing, never less."""
    if shares <= 0:
        raise ValueError("the number of shares must be above zero")
    return max(0.0, worth - debt + cash) / shares


def implied_growth(worth: float, cash: float, discount: float, forever: float) -> float | None:
    """The growth that makes `cash_value` equal to what the market pays. None: outside -50%…100%."""
    return growth_behind(worth, lambda g: cash_value(cash, g, discount, forever))


def growth_behind(worth: float, value: Callable[[float], float]) -> float | None:
    """The growth at which `value` is what the market pays. None: no growth from -50 to 100%."""
    low, high = -0.5, 1.0
    if not value(low) <= worth <= value(high):
        return None
    for _ in range(80):
        middle = (low + high) / 2
        if value(middle) < worth:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def yearly_growth(first: float, last: float, years: int) -> float:
    if first <= 0 or last <= 0 or years <= 0:
        raise ValueError("growth needs two figures above zero")
    return (last / first) ** (1 / years) - 1


def middle_half(values: Sequence[float]) -> tuple[float, float, float]:
    """The quarter mark, the middle and the three-quarter mark."""
    if len(values) < 3:
        raise ValueError("a comparison needs three companies or more")
    low, middle, high = np.percentile(list(values), [25, 50, 75])
    return float(low), float(middle), float(high)

"""Prices and risk of European options, such as those on Indian indexes and shares.

Rates, volatility and dividend yield are fractions a year. Time is in years.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

Kind = Literal["call", "put"]
DAYS = 365
LOWEST, HIGHEST = 1e-4, 10.0
NEAR = 1e-10


class NoVolatility(ValueError):
    """No volatility gives this price. The text says why."""


def _normal(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2))


def _bell(x: float) -> float:
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def _checked(*above_zero: float) -> None:
    if not all(math.isfinite(v) and v > 0 for v in above_zero):
        raise ValueError("price, strike and volatility must be above zero")


def black_76(kind: Kind, future: float, strike: float, years: float, rate: float,
             volatility: float) -> float:  # fmt: skip
    """An option on a future. At expiry it is worth only what it is in the money."""
    _checked(future, strike)
    sign = 1 if kind == "call" else -1
    if years <= 0:
        return max(sign * (future - strike), 0.0)
    _checked(volatility)
    spread = volatility * math.sqrt(years)
    d1 = math.log(future / strike) / spread + spread / 2
    worth = future * _normal(sign * d1) - strike * _normal(sign * (d1 - spread))
    return math.exp(-rate * years) * sign * worth


def black_scholes(kind: Kind, spot: float, strike: float, years: float, rate: float,
                  volatility: float, dividend: float = 0.0) -> float:  # fmt: skip
    """An option on a share or an index with a steady dividend yield."""
    _checked(spot, strike)
    forward = spot * math.exp((rate - dividend) * max(years, 0))
    return black_76(kind, forward, strike, years, rate, volatility)


@dataclass(frozen=True)
class Greeks:
    delta: float
    """Change of the option for a change of 1 in the share."""
    gamma: float
    """Change of delta for a change of 1 in the share."""
    theta: float
    """Change of the option for one calendar day that passes."""
    vega: float
    """Change of the option for one more percentage point of volatility."""
    rho: float
    """Change of the option for one more percentage point of interest."""


def greeks(kind: Kind, spot: float, strike: float, years: float, rate: float, volatility: float,
           dividend: float = 0.0) -> Greeks:  # fmt: skip
    _checked(spot, strike, volatility)
    if years <= 0:
        raise ValueError("an option that has expired has no such values")
    sign = 1 if kind == "call" else -1
    root = math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate - dividend + volatility**2 / 2) * years) / (
        volatility * root
    )
    d2 = d1 - volatility * root
    paid, now = math.exp(-dividend * years), math.exp(-rate * years)
    yearly = (
        -spot * paid * _bell(d1) * volatility / (2 * root)
        - sign * rate * strike * now * _normal(sign * d2)
        + sign * dividend * spot * paid * _normal(sign * d1)
    )
    return Greeks(
        delta=sign * paid * _normal(sign * d1),
        gamma=paid * _bell(d1) / (spot * volatility * root),
        theta=yearly / DAYS,
        vega=spot * paid * _bell(d1) * root / 100,
        rho=sign * strike * years * now * _normal(sign * d2) / 100,
    )


def implied_volatility(kind: Kind, price: float, spot: float, strike: float, years: float,
                       rate: float, dividend: float = 0.0) -> float:  # fmt: skip
    """The volatility at which Black-Scholes gives this price."""
    if years <= 0:
        raise NoVolatility("the option has expired")
    _checked(spot, strike)
    now, paid = strike * math.exp(-rate * years), spot * math.exp(-dividend * years)
    least = max(paid - now if kind == "call" else now - paid, 0.0)
    most = paid if kind == "call" else now
    if not least < price < most:
        raise NoVolatility(
            f"the price must be between {least:.2f} and {most:.2f}; outside it there is an error "
            "in the price or no trade took place"
        )

    def gap(volatility: float) -> float:
        return black_scholes(kind, spot, strike, years, rate, volatility, dividend) - price

    if gap(LOWEST) > 0 or gap(HIGHEST) < 0:
        raise NoVolatility("the price is too close to a limit to tell a volatility from it")
    low, high = LOWEST, HIGHEST
    while high - low > NEAR:
        middle = (low + high) / 2
        low, high = (middle, high) if gap(middle) < 0 else (low, middle)
    return (low + high) / 2


# Combinations at expiry


@dataclass(frozen=True)
class Leg:
    kind: Literal["call", "put", "future"]
    quantity: float
    """Units, not lots: below zero when sold."""
    price: float
    """What was paid for one unit, or the price of the future."""
    strike: float = 0.0

    def __post_init__(self) -> None:
        if self.kind != "future" and self.strike <= 0:
            raise ValueError("an option needs a strike above zero")


def payoff(legs: Sequence[Leg], spot: float) -> float:
    """Profit or loss of all legs together at expiry, before charges."""
    total = 0.0
    for leg in legs:
        worth = spot
        if leg.kind != "future":
            sign = 1 if leg.kind == "call" else -1
            worth = max(sign * (spot - leg.strike), 0.0)
        total += leg.quantity * (worth - leg.price)
    return total


@dataclass(frozen=True)
class Outcome:
    break_evens: tuple[float, ...]
    most_profit: float | None
    """None: there is no limit."""
    most_loss: float | None
    """Below zero is a loss. None: there is no limit."""


def outcome(legs: Sequence[Leg]) -> Outcome:
    """Between two strikes the result is a straight line, so only strikes and both ends count."""
    if not legs:
        raise ValueError("there is no leg")
    strikes = sorted({leg.strike for leg in legs if leg.kind != "future"})
    points = [0.0, *strikes]
    results = [payoff(legs, p) for p in points]
    slope = sum(leg.quantity for leg in legs if leg.kind != "put")
    found = [p for p, r in zip(points, results, strict=True) if r == 0 and p > 0]
    for (a, x), (b, y) in pairwise(zip(points, results, strict=True)):
        if x * y < 0:
            found.append(a + (b - a) * x / (x - y))
    last, end = points[-1], results[-1]
    if end * slope < 0:
        found.append(last - end / slope)
    return Outcome(
        tuple(sorted(set(found))),
        None if slope > 0 else max(results),
        None if slope < 0 else min(results),
    )

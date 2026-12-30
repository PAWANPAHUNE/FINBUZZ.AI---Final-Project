"""Several options, futures and shares on one name, also when they end on different days.

The result is looked at on the first day on which one of them ends. Those that end later are then
worth what Black-Scholes says at their own volatility. Rates and volatility are fractions a year.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from finbuzz.finance import options

Kind = Literal["call", "put", "future", "share"]
STEPS = 4000


@dataclass(frozen=True)
class Part:
    kind: Kind
    units: float
    """Below zero when sold."""
    price: float
    """Paid or taken for one unit; for a future its price."""
    strike: float = 0.0
    years: float = 0.0
    volatility: float = 0.0

    @property
    def is_option(self) -> bool:
        return self.kind in ("call", "put")


@dataclass(frozen=True)
class Market:
    spot: float
    rate: float = 0.0
    dividend: float = 0.0


def worth(
    part: Part, spot: float, market: Market, passed: float = 0.0, scale: float = 1.0
) -> float:
    """One unit after `passed` years, its volatility times `scale`."""
    if not part.is_option:
        return spot
    left = max(part.years - passed, 0.0)
    # Below a minute only what is in the money counts.
    if left < 2e-6:
        return max((spot - part.strike) * (1 if part.kind == "call" else -1), 0.0)
    return options.black_scholes(
        part.kind, max(spot, 1e-9), part.strike, left, market.rate, part.volatility * scale,
        market.dividend,
    )  # fmt: skip


def result(
    parts: Sequence[Part], spot: float, market: Market, passed: float = 0.0, scale: float = 1.0
) -> float:
    return sum(p.units * (worth(p, spot, market, passed, scale) - p.price) for p in parts)


def first_end(parts: Sequence[Part]) -> float:
    return min((p.years for p in parts if p.is_option), default=0.0)


def one_end(parts: Sequence[Part]) -> bool:
    return len({p.years for p in parts if p.is_option}) <= 1


def outcome(parts: Sequence[Part], market: Market) -> options.Outcome:
    """Exact when all options end together. Otherwise looked for on a fine line of prices."""
    if one_end(parts):
        return options.outcome([
            options.Leg("future" if not p.is_option else p.kind, p.units, p.price, p.strike)  # type: ignore[arg-type]
            for p in parts
        ])  # fmt: skip
    end = first_end(parts)
    highest = max([market.spot, *(p.strike for p in parts)]) * 4
    line = np.linspace(0, highest, STEPS + 1)
    results = np.array([result(parts, float(s), market, end) for s in line])
    slope = sum(p.units for p in parts if p.kind != "put")
    points = []
    for at in np.flatnonzero(np.sign(results[:-1]) * np.sign(results[1:]) < 0):
        a, b, x, y = line[at], line[at + 1], results[at], results[at + 1]
        points.append(float(a + (b - a) * x / (x - y)))
    return options.Outcome(
        tuple(points), None if slope > 1e-9 else float(results.max()),
        None if slope < -1e-9 else float(results.min()),
    )  # fmt: skip


def chance_below(price: float, years: float, market: Market, volatility: float) -> float:
    """That the share ends below this price, if volatility and rate are right."""
    if price <= 0:
        return 0.0
    if years <= 0 or volatility <= 0:
        return float(market.spot * math.exp((market.rate - market.dividend) * years) < price)
    spread = volatility * math.sqrt(years)
    middle = math.log(market.spot) + (market.rate - market.dividend - volatility**2 / 2) * years
    return 0.5 * math.erfc(-(math.log(price) - middle) / spread / math.sqrt(2))


def chance_of_gain(parts: Sequence[Part], market: Market, volatility: float) -> float:
    """The part of all prices at the first end that leave a gain, each with its chance."""
    end = first_end(parts)
    edges = [0.0, *outcome(parts, market).break_evens, math.inf]
    won = 0.0
    for low, high in zip(edges, edges[1:], strict=False):
        middle = (low + high) / 2 if math.isfinite(high) else max(low * 1.5, market.spot)
        if result(parts, middle, market, end) > 0:
            top = chance_below(high, end, market, volatility) if math.isfinite(high) else 1.0
            won += top - chance_below(low, end, market, volatility)
    return won


@dataclass(frozen=True)
class Greeks:
    """Of the whole position, in money."""

    delta: float
    """Units of the share that would move the same."""
    gamma: float
    theta: float
    vega: float
    rho: float


def greeks(parts: Sequence[Part], market: Market) -> Greeks:
    sums = dict.fromkeys(("delta", "gamma", "theta", "vega", "rho"), 0.0)
    for p in parts:
        if not p.is_option:
            sums["delta"] += p.units
        elif p.years > 0:
            one = options.greeks(p.kind, market.spot, p.strike, p.years, market.rate,
                                 p.volatility, market.dividend)  # type: ignore[arg-type] # fmt: skip
            for name in sums:
                sums[name] += p.units * getattr(one, name)
        elif worth(p, market.spot, market) > 0:
            sums["delta"] += p.units * (1 if p.kind == "call" else -1)
    return Greeks(**sums)


# Ready strategies: sign and count, kind, which strike from the lowest up, and whether it ends later

READY: dict[str, tuple[str, list[tuple[int, Kind, int, bool]]]] = {
    "covered_call": ("Covered call", [(1, "share", 0, False), (-1, "call", 0, False)]),
    "cash_secured_put": ("Put sold with the money ready", [(-1, "put", 0, False)]),
    "poor_mans_covered_call": ("Covered call with a long call in place of the share",
                               [(1, "call", 0, True), (-1, "call", 1, False)]),
    "protective_put": ("Protective put", [(1, "share", 0, False), (1, "put", 0, False)]),
    "collar": ("Collar", [(1, "share", 0, False), (1, "put", 0, False), (-1, "call", 1, False)]),
    "bull_call_spread": ("Bull call spread", [(1, "call", 0, False), (-1, "call", 1, False)]),
    "bull_put_spread": ("Bull put spread", [(1, "put", 0, False), (-1, "put", 1, False)]),
    "bear_call_spread": ("Bear call spread", [(-1, "call", 0, False), (1, "call", 1, False)]),
    "bear_put_spread": ("Bear put spread", [(-1, "put", 0, False), (1, "put", 1, False)]),
    "long_straddle": ("Straddle bought", [(1, "put", 0, False), (1, "call", 0, False)]),
    "long_strangle": ("Strangle bought", [(1, "put", 0, False), (1, "call", 1, False)]),
    "short_straddle": ("Straddle sold", [(-1, "put", 0, False), (-1, "call", 0, False)]),
    "short_strangle": ("Strangle sold", [(-1, "put", 0, False), (-1, "call", 1, False)]),
    "iron_condor": ("Iron condor", [(1, "put", 0, False), (-1, "put", 1, False),
                                    (-1, "call", 2, False), (1, "call", 3, False)]),
    "iron_butterfly": ("Iron butterfly", [(1, "put", 0, False), (-1, "put", 1, False),
                                          (-1, "call", 1, False), (1, "call", 2, False)]),
    "calendar": ("Calendar spread", [(-1, "call", 0, False), (1, "call", 0, True)]),
    "diagonal": ("Diagonal spread", [(1, "put", 1, True), (-1, "put", 0, False)]),
    "ratio_spread": ("Ratio spread", [(1, "call", 0, False), (-2, "call", 1, False)]),
}  # fmt: skip


def strikes_needed(name: str) -> int:
    return max(place for _, kind, place, _ in READY[name][1] if kind != "share") + 1


# The whole chain


def pain(calls: dict[float, float], puts: dict[float, float]) -> float | None:
    """The price at which those who bought options would get least. The dictionaries hold open
    interest by strike."""
    strikes = sorted(calls.keys() | puts.keys())
    if not strikes or not (sum(calls.values()) + sum(puts.values())):
        return None

    def paid(at: float) -> float:
        return sum(n * max(at - k, 0) for k, n in calls.items()) + sum(
            n * max(k - at, 0) for k, n in puts.items()
        )

    return min(strikes, key=lambda k: (paid(k), k))


def place_in(value: float, past: Sequence[float]) -> tuple[float, float]:
    """Where a value stands in its past: the part of days below it, and its place between the
    lowest and the highest. Both 0 to 1."""
    line = np.asarray(past, dtype=float)
    low, high = min(line.min(), value), max(line.max(), value)
    return float((line < value).mean()), float((value - low) / (high - low)) if high > low else 0.5

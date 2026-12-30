"""Slow changes between kinds of market: from ratios of two prices, for crypto, and a bubble count.

Methods of macro-regime-detector, crypto-regime-analyzer and us-market-bubble-detector
(claude-trading-skills). Their limits were set on US and crypto data.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from finbuzz.finance.breadth import Part, banded, weighted

SHORT, LONG, FEWEST_MONTHS = 6, 12, 12
MACRO_WEIGHTS = {"concentration": 0.25, "curve": 0.20, "credit": 0.15, "size": 0.15,
                 "equity_bond": 0.15, "sectors": 0.10}  # fmt: skip
DIRECTIONS = {
    "concentration": ("broadening", "concentrating", "stable"),
    "credit": ("easing", "tightening", "stable"),
    "size": ("small companies lead", "large companies lead", "neutral"),
    "equity_bond": ("risk on", "risk off", "neutral"),
    "sectors": ("risk on", "risk off", "neutral"),
}
UNSURE = "very low"
"""A reading of this certainty is not counted for the limit on shares, as in the original."""
MACRO_ZONES = ((80, "Confirmed change"), (60, "Active change"), (40, "Change under way"),
               (20, "Early signs"), (-1, "Stable"))  # fmt: skip


@dataclass(frozen=True)
class Turn:
    """One ratio or spread: how strongly it is changing direction, and which way it points."""

    score: int
    direction: str
    now: float
    three_months: float | None
    crossed: int | None
    """Months since the 6-month average crossed the 12-month one."""
    together: float | None = None
    """How the monthly returns of the two prices moved together over six months, -1 to 1."""


@dataclass(frozen=True)
class _Scale:
    """In per cent for ratios, in percentage points for a spread, which can cross zero."""

    points: bool = False
    near: float = 1.0
    full: float = 5.0
    fast: float = 3.0
    wide: float = 0.5


_RATIO, _SPREAD = _Scale(), _Scale(True, 0.10, 0.50, 0.30, 0.05)


def monthly(daily: pd.Series) -> pd.Series:
    """The last value of each month, the running month included."""
    held = daily.dropna()
    return held.groupby(pd.DatetimeIndex(held.index).to_period("M")).last()


def _gap(short: float, long: float, scale: _Scale) -> float:
    if scale.points:
        return round(short - long, 9)
    return (short - long) / abs(long) * 100 if long else 0.0


def _change(values: pd.Series, months: int, scale: _Scale) -> float | None:
    if len(values) <= months:
        return None
    now, then = values.iloc[-1], values.iloc[-1 - months]
    if scale.points:
        return round(now - then, 9)
    return float(now / then - 1) * 100 if then else None


def _crossing(values: pd.Series, scale: _Scale) -> tuple[int, int | None, float]:
    """1 upwards, -1 downwards, 0 none within a year; how many months ago; the gap now."""
    if len(values) < LONG + 3:
        return 0, None, float("nan")
    pairs = pd.DataFrame(
        {"short": values.rolling(SHORT).mean(), "long": values.rolling(LONG).mean()}
    )
    pairs = pairs.dropna().tail(LONG + 1)
    gap = _gap(pairs["short"].iloc[-1], pairs["long"].iloc[-1], scale)
    above = np.sign([round(s - n, 9) if scale.points else s - n for s, n in pairs.to_numpy()])
    for ago in range(len(above) - 1):
        now, before = above[-1 - ago], above[-2 - ago]
        if now and now != before:
            return int(now), ago, gap
    return 0, None, gap


def _strength(cross: int, ago: int | None, gap: float, near_year: tuple[float | None, float | None],
              averages: tuple[float, float], scale: _Scale) -> int:  # fmt: skip
    short, long = near_year
    score = 0
    if cross:
        score += 40 if (ago or 0) <= 2 else 30 if (ago or 0) <= 5 else 20
    elif abs(round(gap, 3)) < scale.near:
        score += int((1 - abs(round(gap, 3)) / scale.near) * 25)
    if short is not None and long is not None:
        if short * long < 0:
            score += int(min(abs(short), scale.full) / scale.full * 30)
        elif abs(short) > scale.fast:
            score += 10
    agree = bool(cross) + bool(cross and short is not None and short * cross > 0)
    agree += abs(_gap(*averages, scale)) > scale.wide
    return min(100, score + 10 * agree)


def _way(cross: int, ago: int | None, short: float | None, names: tuple[str, str, str]) -> str:
    """The crossing decides; after three months a clear move the other way decides."""
    moving = int(np.sign(short)) if short is not None else 0
    old = ago is not None and ago >= 3
    way = moving if (old and moving and moving != cross) or not cross else cross
    return names[0] if way > 0 else names[1] if way < 0 else names[2]


def _turn(values: pd.Series, names: tuple[str, str, str], scale: _Scale) -> Turn | None:
    if len(values) < FEWEST_MONTHS:
        return None
    cross, ago, gap = _crossing(values, scale)
    near, year = _change(values, 3, scale), _change(values, 12, scale)
    averages = values.tail(SHORT).mean(), values.tail(LONG).mean()
    score = _strength(cross, ago, gap, (near, year), averages, scale)
    return Turn(score, _way(cross, ago, near, names), float(values.iloc[-1]), near, ago)


def ratio(part: str, over: pd.Series, under: pd.Series) -> Turn | None:
    """Daily prices of two things. None below twelve months that both have."""
    both = pd.concat([monthly(over), monthly(under)], axis=1, join="inner")
    both.columns = pd.Index(["over", "under"])
    found = _turn(both["over"] / both["under"], DIRECTIONS[part], _RATIO)
    if found is None or part != "equity_bond":
        return found
    moves = both.pct_change().dropna()
    half, year = (_together(moves, n) for n in (SHORT, LONG))
    more = 0
    if half is not None and year is not None:
        more = 20 if (half > 0) != (year > 0) else 10 if abs(half - year) > 0.3 else 0
    return Turn(min(100, found.score + more), found.direction, found.now, found.three_months,
                found.crossed, half)  # fmt: skip


def _together(moves: pd.DataFrame, months: int) -> float | None:
    if len(moves) < months:
        return None
    found = moves.tail(months).corr().iloc[0, 1]
    return 0.0 if pd.isna(found) else float(found)


def curve(ten_years: pd.Series, two_years: pd.Series) -> Turn | None:
    """Yields in per cent on the same days."""
    both = pd.concat([ten_years, two_years], axis=1, join="inner").dropna()
    spread = monthly((both.iloc[:, 0] - both.iloc[:, 1]).round(6))
    found = _turn(spread, ("", "", ""), _SPREAD)
    if found is None:
        return None
    moved = found.three_months or 0
    way = "steepening" if moved > 0 else "flattening" if moved < 0 else "stable"
    return Turn(found.score, way, found.now, found.three_months, found.crossed)


@dataclass(frozen=True)
class Macro:
    score: float
    zone: str
    regime: str
    sureness: str
    points: Mapping[str, int]
    missing: tuple[str, ...]


def _points(way: Mapping[str, str], together: float | None) -> dict[str, int]:
    def held(part: str, *names: str) -> bool:
        return way.get(part) in names

    calm = held("credit", "stable", "easing")
    shrinking = (2 * held("credit", "tightening") + 2 * held("sectors", "risk off")
                 + held("equity_bond", "risk off") + held("curve", "flattening")
                 - held("size", "small companies lead"))  # fmt: skip
    prices = 0 if together is None or together < 0 else 1 if together < 0.3 else 3
    return {
        "concentration": 2 * held("concentration", "concentrating")
        + 2 * held("size", "large companies lead") + calm,
        "broadening": 2 * held("concentration", "broadening")
        + 2 * held("size", "small companies lead") + calm + held("sectors", "risk on")
        + held("curve", "steepening"),
        "contraction": max(0, shrinking),
        "inflation": prices + held("equity_bond", "risk off"),
    }  # fmt: skip


def macro(parts: Mapping[str, Turn | None]) -> Macro | None:
    """The kind of market the parts describe. None with fewer than two parts.

    A missing part is left out of the shown score. The original counts it as 0, that is "stable",
    and so does the rule here that breaks a tie between two kinds.
    """
    there = {n: t for n, t in parts.items() if t is not None}
    if len(there) < 2:
        return None
    score = weighted({n: Part(t.score, "") for n, t in there.items()}, MACRO_WEIGHTS) or 0.0
    bond = there.get("equity_bond")
    points = _points({n: t.direction for n, t in there.items()}, bond.together if bond else None)
    # The original breaks a tie with a score in which a part that is missing counts as 0.
    as_still = sum(MACRO_WEIGHTS[n] * t.score for n, t in there.items())
    order = sorted(points, key=lambda n: -points[n])
    best, top = order[0], points[order[0]]
    tied = top > 0 and top - points[order[1]] <= 1
    signs = sum(t.score >= 40 for t in there.values())
    if tied and as_still < 50:
        best = "in between"
    elif signs >= 3 and top < 3:
        best, top = "in between", signs
    sure = 3 if top >= 4 and not tied else 2 if top >= 3 else 1 if top >= 2 else 0
    sure = 0 if len(there) <= 3 else min(sure, 1) if len(there) == 4 else sure
    return Macro(
        score, next(n for least, n in MACRO_ZONES if score > least), best,
        (UNSURE, "low", "moderate", "high")[sure], points,
        tuple(n for n in MACRO_WEIGHTS if n not in there),
    )  # fmt: skip


CRYPTO_WEIGHTS = {"trend": 0.25, "others": 0.20, "dominance": 0.15, "funding": 0.15,
                  "depth": 0.15, "momentum": 0.10}  # fmt: skip
CRYPTO_ZONES = ((80, "Risk on"), (40, "Neutral"), (0, "Risk off"))
_ABOVE = ((80, 95), (65, 80), (50, 65), (35, 45), (20, 25))
_RISING = ((85, 90), (65, 75), (45, 55), (25, 35), (10, 20))


def bitcoin_trend(close: pd.Series) -> Part:
    if len(close) < 220:
        return Part(None, "Fewer than 220 days of prices.")
    price, middle, long = close.iloc[-1], close.tail(50).mean(), close.tail(200).mean()
    before = close.iloc[-220:-20].mean()
    if price > middle > long:
        base, says = 90, "Above both averages, which are in order."
    elif middle > long:
        base, says = (65, "Between its averages.") if price > long else (55, "Below both averages.")
    elif price > middle:
        base, says = 45, "A recovery; the averages still point down."
    elif price == middle == long:
        base, says = 50, "Flat."
    else:
        base, says = 15, "Below both averages, which point down."
    slope = 0 if np.isclose(long, before, rtol=1e-12, atol=0) else 10 if long > before else -10
    return Part(max(0, min(100, base + slope)), says)


def _above(held: Mapping[str, pd.Series], days: int) -> float:
    return sum(c.iloc[-1] > c.tail(days).mean() for c in held.values()) / len(held) * 100


def other_coins(held: Mapping[str, pd.Series]) -> Part:
    long = {n: c for n, c in held.items() if len(c) >= 200}
    if len(long) < 5:
        return Part(None, "Fewer than five other coins with 200 days of prices.")
    share, middle = _above(long, 200), _above(long, 50)
    score = banded(share, _ABOVE, 10) + (5 if middle >= share + 15 else -5 * (middle <= share - 15))
    return Part(score, "Share of the other coins above their 200-day average.")


def dominance(share: pd.Series | None, rising: bool) -> Part:
    """Bitcoin's part of the value of all coins, in per cent, one value a day."""
    if share is None or len(share) < 31:
        return Part(None, "Fewer than 31 days of Bitcoin's share of the market.")
    now = share.iloc[-1]
    moved = now - share.iloc[-31]
    way = 1 if moved > 0.5 else -1 if moved < -0.5 else 0
    score = {1: 65, -1: 90, 0: 75}[way] if rising else {1: 30, -1: 10, 0: 25}[way]
    score += 5 if now >= 62 and not rising else -5 if now <= 40 and rising else 0
    return Part(score, "Bitcoin's share of the market, read with its trend.")


def funding(rates: Sequence[float]) -> Part:
    """What buyers of open-ended futures pay for each eight hours, as fractions."""
    if len(rates) < 2 or any(abs(r) > 1 for r in rates):
        return Part(None, "Fewer than two usable funding rates.")
    mean = sum(rates) / len(rates)
    steps = ((-0.0001, 80), (-1e-300, 65), (0.0001, 75), (0.0003, 55), (0.0006, 30))
    score = next((s for most, s in steps if mean <= most), 10)
    return Part(score, "High rates mean that many have borrowed to buy.")


def _swing(close: np.ndarray) -> float:
    return float(np.diff(np.log(close[-30:])).std(ddof=1)) if len(close) > 2 else 0.0


def depth(close: pd.Series) -> Part:
    """How far below the high of a year, and how wild against that year."""
    if len(close) < 365:
        return Part(None, "Fewer than 365 days of prices.")
    year = close.tail(365).to_numpy(dtype=float)
    fall = 1 - year[-1] / year.max()
    steps = ((0.10, 90), (0.20, 75), (0.35, 55), (0.50, 35), (0.65, 20))
    score = next((s for most, s in steps if fall <= most), 10)
    now = _swing(year)
    past = [_swing(year[: i + 1]) for i in range(30, 365, 7)]
    rank = sum(v <= now for v in past) / len(past)
    score += 10 if rank <= 1 / 3 else -10 if rank >= 2 / 3 else 0
    if fall > 0.65 and rank >= 2 / 3:
        score = max(score, 15)
    return Part(max(0, score), "Distance from the high of a year, and how wild the days are.")


def momentum(held: Mapping[str, pd.Series]) -> Part:
    long = [c for c in held.values() if len(c) >= 31]
    if len(long) < 5:
        return Part(None, "Fewer than five coins with 31 days of prices.")
    share = sum(c.iloc[-1] > c.iloc[-31] for c in long) / len(long) * 100
    return Part(banded(share, _RISING, 35), "Share of the coins that rose over 30 days.")


def crypto(parts: Mapping[str, Part]) -> tuple[float, str] | None:
    """None below four parts or below 65% of the weight, as in the original."""
    there = [CRYPTO_WEIGHTS[n] for n, p in parts.items() if p.score is not None]
    if len(there) < 4 or round(sum(there), 9) < 0.65:
        return None
    score = weighted(parts, CRYPTO_WEIGHTS) or 0.0
    return score, next(n for least, n in CRYPTO_ZONES if score >= least)


BUBBLE = ("options", "calm", "borrowing", "new_issues", "narrowness", "speed")
JUDGED = ("talk", "searches", "prices_ignored")
_PHASES = ((4, "Normal"), (7, "Caution"), (9, "Elevated risk"), (12, "Euphoria"), (15, "Critical"))


@dataclass(frozen=True)
class Bubble:
    points: int
    possible: int
    phase: str
    """For the points found. With missing parts the true count can only be higher."""
    worst: str
    """The phase if every missing part had its full points."""
    parts: Mapping[str, int | None] = field(default_factory=dict)


def bubble_part(name: str, value: float | None, near_high: bool | None = None,
                more: float | None = None) -> int | None:  # fmt: skip
    """Points 0 to 2 for one measured sign. None when a value it needs is missing.

    options: puts for each call. calm: fear index. borrowing: growth in %. new_issues: number
    against the average of five years, `more` = average first-day gain in %. narrowness: % of
    shares above their 50-day average. speed: rank of the three-month return in ten years, in %.
    """
    if value is None or (near_high is None and name in ("calm", "borrowing", "narrowness")):
        return None
    if name == "options":
        return 2 if value < 0.70 else int(value <= 0.85)
    if name == "calm":
        return 0 if not near_high else 2 if value < 12 else int(value <= 15)
    if name == "borrowing":
        return 2 if value >= 20 and near_high else int(value >= 10)
    if name == "new_issues":
        return 2 if value > 2 and (more or 0) >= 20 else int(value > 1.5)
    if name == "narrowness":
        return 0 if not near_high else 2 if value < 45 else int(value <= 60)
    return 2 if value > 95 else int(value >= 85)


def phase(points: int) -> str:
    return next(name for most, name in _PHASES if points <= most)


def bubble(measured: Mapping[str, int | None], judged: Mapping[str, bool]) -> Bubble | None:
    known = [p for p in measured.values() if p is not None]
    if not known:
        return None
    points = sum(known) + sum(judged.get(n, False) for n in JUDGED)
    missing = len(BUBBLE) - len(known)
    parts = {n: measured.get(n) for n in BUBBLE}
    return Bubble(points, 15 - 2 * missing, phase(points), phase(points + 2 * missing), parts)

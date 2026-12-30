"""How a share took its results, and whether the move goes on.

Methods of earnings-trade-analyzer and pead-screener (claude-trading-skills). Prices are tables
with the columns open, high, low, close, volume, one row a trading day, oldest first.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import pandas as pd

When = Literal["before", "during", "after", "unknown"]
Bands = Sequence[tuple[float, float]]
GAP: Bands = ((10, 100), (7, 85), (5, 70), (3, 55), (1, 35))
TREND: Bands = ((15, 100), (10, 85), (5, 70), (0, 50), (-5, 30))
VOLUME: Bands = ((2, 100), (1.5, 80), (1.2, 60), (1, 40))
LONG: Bands = ((20, 100), (10, 85), (5, 70), (0, 55), (-5, 35))
SHORT: Bands = ((10, 100), (5, 80), (0, 60), (-5, 35))
WEIGHTS = {"gap": 0.25, "trend": 0.30, "volume": 0.20, "long": 0.15, "short": 0.10}
GRADES = ((85, "A"), (70, "B"), (55, "C"), (0, "D"))
_LEAST = 15.0
TREND_DAYS = 20


def banded(value: float, bands: Bands, least: float = _LEAST) -> float:
    return next((float(score) for limit, score in bands if value >= limit), least)


@dataclass(frozen=True)
class Reaction:
    place: int
    """Row of the first trading day that could answer the news."""
    percent: float
    when: When
    is_whole_day: bool
    """The move from close to close: news in trading hours has no opening gap."""


def reaction(rows: pd.DataFrame, told: date, when: When) -> Reaction | None:
    """None when that day has not come, or a price for it is missing.

    Without a time, the day is taken on which the share moved more from close to close: the day of
    the news or the one after. That is a judgement, so `when` stays "unknown".
    """
    first = int(rows.index.searchsorted(pd.Timestamp(told)))
    if first < 1 or first >= len(rows):
        return None
    if rows.index[first].date() != told:
        # News on a day without trading: everybody answers at the next opening.
        return _gap(rows, first, when)
    if when == "before":
        return _gap(rows, first, when)
    if when == "during":
        return _close(rows, first, when)
    if when == "after":
        return _gap(rows, first + 1, when)
    if first + 1 >= len(rows):
        return None
    moved = rows["close"].pct_change().abs()
    if moved.iloc[first : first + 2].isna().any():
        return None
    later = moved.iloc[first + 1] > moved.iloc[first]
    return _gap(rows, first + 1 if later else first, when)


def _gap(rows: pd.DataFrame, i: int, when: When) -> Reaction | None:
    return _made(rows, i, "open", when) if i < len(rows) else None


def _close(rows: pd.DataFrame, i: int, when: When) -> Reaction | None:
    return _made(rows, i, "close", when)


def _made(rows: pd.DataFrame, i: int, column: str, when: When) -> Reaction | None:
    before, now = rows["close"].iloc[i - 1], rows[column].iloc[i]
    if not (before > 0 and now > 0):
        return None
    return Reaction(i, float(100 * (now / before - 1)), when, column == "close")


@dataclass(frozen=True)
class Graded:
    score: float
    grade: str
    parts: dict[str, float]
    values: dict[str, float]


def graded(rows: pd.DataFrame, held: Reaction) -> Graded | None:
    """Five parts, weighted. None when one cannot be measured: the original counts it as 0."""
    close, volume = rows["close"], rows["volume"]
    end = held.place - 1
    if end < TREND_DAYS or len(rows) < 200:
        return None
    month, quarter = volume.tail(20).mean(), volume.tail(60).mean()
    values = {
        "gap": held.percent,
        "trend": 100 * (close.iloc[end] / close.iloc[end - TREND_DAYS] - 1),
        "volume": month / quarter if quarter else float("nan"),
        "long": 100 * (close.iloc[-1] / close.tail(200).mean() - 1),
        "short": 100 * (close.iloc[-1] / close.tail(50).mean() - 1),
    }
    if any(pd.isna(v) for v in values.values()) or close.tail(200).isna().any():
        return None
    parts = {
        "gap": banded(abs(values["gap"]), GAP), "trend": banded(values["trend"], TREND),
        "volume": banded(values["volume"], VOLUME, 20), "long": banded(values["long"], LONG),
        "short": banded(values["short"], SHORT),
    }  # fmt: skip
    score = round(sum(parts[n] * w for n, w in WEIGHTS.items()), 1)
    grade = next(g for limit, g in GRADES if score >= limit)
    return Graded(score, grade, parts, {n: float(v) for n, v in values.items()})


# Does the move go on?

Stage = Literal["breakout", "pullback", "waiting", "too old"]
WATCH_WEEKS = 5
STRONG = ((85, "strong"), (70, "good"), (55, "developing"), (0, "weak"))
SETUP: Bands = ((10, 50), (7, 40), (5, 30), (3, 20))


def weeks(rows: pd.DataFrame, told: date) -> pd.DataFrame:
    """One row a week, Monday first. In the week of the results only the days from them on."""
    monday = told - timedelta(told.weekday())
    held = rows[(rows.index < pd.Timestamp(monday)) | (rows.index >= pd.Timestamp(told))]
    week = held.index - pd.to_timedelta(held.index.day_of_week, unit="D")
    return held.groupby(week).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), volume=("volume", "sum"),
    )  # fmt: skip


@dataclass(frozen=True)
class Drift:
    stage: Stage
    weeks: int
    """Weeks since the week of the results."""
    red: date | None
    """Monday of the latest week that closed below its opening price."""
    level: float | None
    """High of that week. A close above it is the breakout."""
    stop: float | None
    above: float | None
    """Percent of the last close above that high."""
    with_volume: bool
    wick: float


def drift(week: pd.DataFrame, told: date, last: float, watch: int = WATCH_WEEKS) -> Drift:
    monday = pd.Timestamp(told - timedelta(told.weekday()))
    since = week[week.index > monday]
    age = len(since)
    if age > watch:
        return Drift("too old", age, None, None, None, None, False, 0.0)
    down = since[since["close"] < since["open"]]
    if down.empty:
        return Drift("waiting", age, None, None, None, None, False, 0.0)
    red, now = down.iloc[-1], week.iloc[-1]
    size = red["high"] - red["low"]
    wick = 100 * (min(red["open"], red["close"]) - red["low"]) / size if size > 0 else 0.0
    before = week["volume"].iloc[-5:-1]
    before = before[before > 0]
    broke = now["close"] >= now["open"] and now["close"] > red["high"]
    return Drift(
        "breakout" if broke else "pullback", age, down.index[-1].date(), float(red["high"]),
        float(red["low"]), float(100 * (last / red["high"] - 1)),
        bool(len(before) and now["volume"] > before.mean()), float(wick),
    )  # fmt: skip


@dataclass(frozen=True)
class Liquid:
    """Least trade of a day in money and shares, and least price."""

    value: float
    shares: float
    price: float


def scored(gap: float, held: Drift, rows: pd.DataFrame, least: Liquid) -> tuple[float, str, dict]:
    """The four parts, weighted 30, 25, 25 and 20.

    The target of the original is always twice the risk, so its last part is 70 whenever there is
    a stop below the price, and 25 otherwise.
    """
    last = rows["close"].iloc[-1]
    setup = banded(gap, SETUP, 10) + {
        "breakout": 50, "pullback": 40 + (5 if held.wick > 30 else 0),
        "waiting": 25 if held.weeks <= 2 else 15, "too old": 0,
    }[held.stage]  # fmt: skip
    above = held.above or 0.0
    out = 0.0
    if held.level and above > 0:
        out = 100 if above >= 3 and held.with_volume else 85 if above >= 2 and held.with_volume \
            else 70 if above >= 1 else 55  # fmt: skip
    recent = rows.tail(20)
    traded = (recent["close"] * recent["volume"]).where(recent["volume"] > 0).mean()
    passed = (traded >= least.value, recent["volume"].mean() >= least.shares, last >= least.price)
    liquid = 100 if traded > 4 * least.value else 85 if traded > 2 * least.value else 70
    if sum(passed) < 3:
        liquid = 40 if sum(passed) == 2 else 15
    risk = 70 if held.stop and held.stop < last else 25
    parts = {"setup": min(100.0, setup), "breakout": out, "liquid": liquid, "risk": risk}
    total = round(0.30 * parts["setup"] + 0.25 * out + 0.25 * liquid + 0.20 * risk, 1)
    return total, next(n for limit, n in STRONG if total >= limit), parts

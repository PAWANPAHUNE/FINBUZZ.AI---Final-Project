"""Levels, weeks, trend and gaps from daily bars, oldest first. Nothing here looks ahead."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from finbuzz.finance.indicators import sma, swings

Trend = Literal["up", "down", "sideways", "not known"]
SHORT, LONG = 50, 200


def weekly(bars: pd.DataFrame) -> pd.DataFrame:
    """One bar for each calendar week, dated by its last trading day. The last may be unfinished."""
    # Not Friday: in India a week can end on another day, and special sessions fall on weekends.
    week = bars.index.to_period("W-SUN")
    made = bars.groupby(week).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    made.index = pd.DatetimeIndex(bars.index.to_series().groupby(week).last())
    return made


def trend(close: pd.Series, short: int = SHORT, long: int = LONG) -> Trend:
    """Up: the price is above its short average, and that is above the long one. Down: mirrored."""
    a, b = sma(close, short).iloc[-1], sma(close, long).iloc[-1]
    if pd.isna(a) or pd.isna(b):
        return "not known"
    last = close.iloc[-1]
    return "up" if last > a > b else "down" if last < a < b else "sideways"


@dataclass(frozen=True)
class Level:
    price: float
    touches: int
    last: pd.Timestamp
    """The day on which the newest of its turns became known."""


def levels(bars: pd.DataFrame, near: float, side: int = 3) -> list[Level]:
    """Prices where the market turned, lowest first. Turns closer than `near` to the average of a
    group belong to that group, so one price that held three times is one level."""
    found = swings(bars, side)
    turns = sorted((v, day) for name in ("high", "low") for day, v in found[name].dropna().items())
    groups: list[list[tuple[float, pd.Timestamp]]] = []
    for price, day in turns:
        if groups and price - sum(p for p, _ in groups[-1]) / len(groups[-1]) <= near:
            groups[-1].append((price, day))
        else:
            groups.append([(price, day)])
    return [Level(sum(p for p, _ in g) / len(g), len(g), max(d for _, d in g)) for g in groups]


def around(found: Sequence[Level], price: float) -> tuple[list[Level], list[Level]]:
    """Levels below the price, nearest first, and levels above it, nearest first."""
    below = [x for x in reversed(found) if x.price < price]
    return below, [x for x in found if x.price > price]


def gaps(bars: pd.DataFrame) -> pd.Series:
    """How far each day opened from the close before, as a part of that close."""
    return (bars["open"] / bars["close"].shift() - 1).dropna()

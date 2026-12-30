"""Breakouts and whether they worked, and how long falls last.

Methods of breakout-breadth-analyzer and downtrend-duration-analyzer (claude-trading-skills).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

HIGH_OF, PAUSE, HELD = 63, 20, 5
"""A close above the high of 63 days; the next 20 days of that share do not count again; sold at
the close of the fifth day."""
POOL, ENOUGH, HALF = 20, 30, 0.5
COST = 0.001
_WINDOW, _LEAST_FALL, _LEAST_DAYS = 20, 5.0, 3


def breakouts(
    opened: pd.DataFrame, high: pd.DataFrame, close: pd.DataFrame, member: pd.DataFrame
) -> pd.DataFrame:
    """Every breakout of a member, by place in the calendar.

    `worked` is None until the fifth day has come, and when a price for it is missing.
    """
    days = close.index
    opened, high = opened.reindex(days), high.reindex(days)
    before = high.rolling(HIGH_OF, min_periods=HIGH_OF).max().shift()
    signal = (close > before) & (close > 0) & member.reindex(index=days, columns=close.columns)
    rows = []
    for name in close.columns:
        last = -PAUSE
        for i in np.flatnonzero(signal[name].to_numpy()):
            if i - last < PAUSE or i + 1 >= len(days):
                continue
            last = int(i)
            rows.append((name, last, last + HELD, _worked(opened[name], close[name], last)))
    return pd.DataFrame(rows, columns=["share", "signal", "finish", "worked"]).astype(
        {"worked": object}
    )


def _worked(opened: pd.Series, close: pd.Series, signal: int) -> bool | None:
    if signal + HELD >= len(close):
        return None
    paid, got = opened.iloc[signal + 1], close.iloc[signal + HELD]
    if not (paid > 0 and got > 0):
        return None
    return bool(got * (1 - COST) > paid * (1 + COST))


@dataclass(frozen=True)
class Rate:
    wins: int
    count: int

    @property
    def share(self) -> float | None:
        return self.wins / self.count if self.count else None

    @property
    def enough(self) -> bool:
        return self.count >= ENOUGH


def rate(events: pd.DataFrame, before: int) -> Rate:
    """All breakouts that finished in the 20 trading days before place `before`, pooled."""
    done = events[events["finish"].between(before - POOL, before - 1)]
    known = done["worked"].dropna()
    return Rate(int(known.astype(bool).sum()), len(known))


@dataclass(frozen=True)
class Fall:
    peak: int
    low: int
    depth: float
    """In per cent, below 0."""

    @property
    def days(self) -> int:
        return self.low - self.peak


def falls(close: pd.Series) -> list[Fall]:
    """Falls of 5% or more from a high of 20 days either side to a low of the same kind."""
    prices = close.to_numpy(dtype=float)
    around = close.reset_index(drop=True).rolling(2 * _WINDOW + 1, center=True)
    peaks = np.flatnonzero((prices == around.max().to_numpy()) & (prices > 0))
    lows = np.flatnonzero(prices == around.min().to_numpy())
    found = []
    for n, peak in enumerate(peaks):
        end = int(peaks[n + 1]) if n + 1 < len(peaks) else len(prices)
        higher = np.flatnonzero(prices[peak + 1 : end] > prices[peak])
        end = int(peak + 1 + higher[0]) if len(higher) else end
        inside = [int(t) for t in lows if peak < t < end]
        if not inside:
            continue
        low = min(inside, key=lambda t: prices[t])
        depth = (prices[low] / prices[peak] - 1) * 100
        if depth <= -_LEAST_FALL and low - peak >= _LEAST_DAYS:
            found.append(Fall(int(peak), low, float(depth)))
    return found


@dataclass(frozen=True)
class Lengths:
    count: int
    average: float
    quarter: float
    middle: float
    three_quarters: float
    nine_tenths: float


def lengths(days: Sequence[int]) -> Lengths | None:
    """How long falls lasted: average, and the days within which 25, 50, 75 and 90% ended."""
    if not days:
        return None
    cut = [float(np.percentile(days, p)) for p in (25, 50, 75, 90)]
    return Lengths(len(days), float(np.mean(days)), *cut)

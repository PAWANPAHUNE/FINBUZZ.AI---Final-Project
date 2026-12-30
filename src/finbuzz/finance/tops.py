"""Signs of a market top, 0 (calm) to 100. Method of market-top-detector (claude-trading-skills),
set on US indices. High means danger; a rule that wants 100 for safe must turn it round.

Tables have the days as index, oldest first, and the columns open, close, low, high, volume.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date

import pandas as pd

from finbuzz.finance import indicators
from finbuzz.finance.breadth import Part, banded, weighted
from finbuzz.finance.market import reference

WEIGHTS = {"distribution": 0.25, "leaders": 0.20, "rotation": 0.15, "divergence": 0.15,
           "technical": 0.15, "mood": 0.10}  # fmt: skip
ZONES = ((20, "Green"), (40, "Yellow"), (60, "Orange"), (80, "Red"), (100, "Critical"))
WINDOW, RECENT = 25, 5
_COUNTS = ((6, 100), (5, 90), (4, 75), (3, 55), (2, 30), (1, 15))
_PERIODS = {10: 0.2, 20: 0.5, 40: 0.3}
_ENOUGH = 0.75
_TOGETHER, _DISCOUNT = 80, 0.8


@dataclass(frozen=True)
class Selling:
    heavy: int
    stalled: int
    recent: int
    """How many of both fell in the last five days."""

    @property
    def count(self) -> float:
        return self.heavy + self.stalled / 2


def selling(rows: pd.DataFrame, short: Set[date] = frozenset()) -> Selling | None:
    """Heavy falls and stalled rises on more volume in 25 days. None when a day is missing. `short`
    names sessions that were cut short: the volume after one is compared with the last full day."""
    last = rows.tail(WINDOW + 1)
    if len(last) < 2 or not (last[["close", "volume"]] > 0).all(axis=None):
        return None
    change = last["close"].pct_change().iloc[1:] * 100
    days = [d.date() for d in pd.DatetimeIndex(rows.index)]
    volume = rows["volume"].tolist()
    against = [reference(days, t, short) for t in range(len(rows) - len(last) + 1, len(rows))]
    more = pd.Series(
        [
            a is not None and volume[t] > volume[a] > 0
            for t, a in enumerate(against, len(rows) - len(against))
        ],
        last.index[1:],
    )
    heavy, stalled = more & (change <= -0.2), more & (change >= 0) & (change < 0.1)
    return Selling(int(heavy.sum()), int(stalled.sum()), int((heavy | stalled).tail(RECENT).sum()))


def distribution(first: Selling | None, second: Selling | None) -> Part:
    """The worse of two indices. Without the volume of one of them there is no reading."""
    if first is None or second is None:
        return Part(None, "The volume of an index is missing on one or more days.")
    worse = first if first.count >= second.count else second
    score = banded(worse.count, _COUNTS, 0)
    bunched = worse.count >= 2 and worse.recent / (worse.heavy + worse.stalled) > 0.5
    if bunched:
        score = min(100, round(score * 1.15))
    return Part(score, "Most of them in the last five days." if bunched else "Spread out.")


def lower_highs(high: pd.Series) -> bool:
    """Is the last turning point of the daily highs in 20 days below the one before?"""
    held = high.tail(20).tolist()
    if len(held) < 20:
        return False
    tops_ = [b for a, b, c in zip(held, held[1:], held[2:], strict=False) if b > a and b > c]
    return len(tops_) >= 2 and tops_[-1] < tops_[-2]


def _leader(rows: pd.DataFrame, history: int) -> float:
    price, seen = rows["close"].iloc[-1], rows["close"].tail(history)
    away = (price / rows["high"].tail(252).max() - 1) * 100
    points = 40 if away <= -25 else 30 if away <= -15 else 20 if away <= -10 else 10 * (away <= -5)
    if len(seen) >= 50:
        middle = seen.tail(50).mean()
        points += 20 * (price < middle)
        if len(seen) >= 200:
            points += 20 * (price < seen.tail(200).mean())
        else:
            points += 10 * (price < middle * 0.95)
    elif len(seen) >= 20:
        points += 15 * (price < seen.tail(20).mean())
    return min(100, points + 20 * lower_highs(rows["high"]))


def leaders(held: Mapping[str, pd.DataFrame], asked: int | None = None, history: int = 252) -> Part:
    """How badly the leading groups are doing. `asked`: how many there should have been."""
    asked = asked or len(held)
    if not held or len(held) < _ENOUGH * asked:
        return Part(None, "Too few of the leading groups have prices.")
    scores = [_leader(rows, history) for rows in held.values()]
    weak = sum(s >= 50 for s in scores)
    average = sum(scores) / len(scores)
    broad = weak / len(scores) >= 0.6
    score = round(min(100, average * 1.3 if broad else average))
    return Part(score, "Most groups are weak." if broad else "Weakness is not general.")


def _lead(ahead: float) -> int:
    if ahead < 0:
        return round(max(0, 20 + ahead / 2 * 20)) if ahead >= -2 else 0
    points = ((0, 20), (0.5, 40), (1.5, 60), (3, 80), (5, 100))
    for (low, a), (high, b) in zip(points, points[1:], strict=False):
        if ahead < high:
            return round(a + (ahead - low) / (high - low) * (b - a))
    return 100


def _moved(held: Mapping[str, pd.Series], days: int) -> list[float]:
    return [(c.iloc[-1] / c.iloc[-1 - days] - 1) * 100 for c in held.values() if len(c) > days]


def rotation(
    defensive: Mapping[str, pd.Series], offensive: Mapping[str, pd.Series], asked: int | None = None
) -> Part:
    """Do the defensive groups rise more than the others, over 10, 20 and 40 days? `asked`: how
    many indices there should have been."""
    if asked and len(defensive) + len(offensive) < _ENOUGH * asked:
        return Part(None, "Too few of the sector indices have prices.")
    found: dict[int, float] = {}
    for days in _PERIODS:
        safe, bold = _moved(defensive, days), _moved(offensive, days)
        if safe and bold:
            found[days] = sum(safe) / len(safe) - sum(bold) / len(bold)
    if not found:
        return Part(None, "Too few prices of the sector indices.")
    total = sum(_PERIODS[d] for d in found)
    score = sum(_lead(ahead) * _PERIODS[d] for d, ahead in found.items()) / total
    steady = len(found) == len(_PERIODS) and all(ahead > 0 for ahead in found.values())
    if len(found) >= 2 and not steady:
        score = min(80, score)
    return Part(round(score), "In every period." if steady else "Not in every period.")


def divergence(long: float | None, middle: float | None, away: float | None) -> Part:
    """Shares in per cent above their 200-day and 50-day averages, against an index at its high.

    `away`: per cent from the highest price of a year, 0 or below.
    """
    if long is None or away is None:
        return Part(None, "The breadth of the market is not known.")
    near = away >= -5
    if long >= 70:
        score: float = 5
    elif long < 40:
        score = 100
    else:
        low, a, b = next(x for x in ((60, 30, 5), (50, 55, 30), (40, 100, 55)) if long >= x[0])
        score = round(a - (long - low) / 10 * (a - b))
    score = score if near else score / 2
    if middle is not None and middle < 30 and near:
        score = min(100, score + 10)
    elif middle is not None and middle > 70:
        score = max(0, score - 5)
    says = "The index is near its high." if near else "The index is not near its high: half counts."
    return Part(round(score), says)


def _failed_rally(close: pd.Series) -> bool:
    last = close.tail(15).tolist()[::-1]
    top = last.index(max(last))
    return len(last) == 15 and 3 <= top <= 10 and last[0] / last[top] - 1 < -0.02


def _gap_down(rows: pd.DataFrame) -> bool:
    before = rows.shift()
    gap = rows["open"] / before["close"] - 1 <= -0.005
    return bool((gap & (rows["volume"] > before["volume"] * 1.1)).tail(RECENT).any())


def _condition(rows: pd.DataFrame) -> tuple[int, list[str]]:
    close, price = rows["close"], rows["close"].iloc[-1]
    fast = indicators.ema(close, 21).iloc[-1]
    middle = indicators.ema(close, 50).iloc[-1]
    slow = close.rolling(200).mean().iloc[-1]
    checks = (
        (8, price < fast, "below its 21-day average"),
        (12, price < middle, "below its 50-day average"),
        (10, fast < middle, "short average below the middle one"),
        (15, price < slow, "below its 200-day average"),
        (10, _failed_rally(close), "a rise that failed"),
        (10, lower_highs(rows["high"]), "lower highs"),
        (10, _gap_down(rows), "opened lower on more volume"),
    )
    return sum(p for p, true, _ in checks if true), [says for _, true, says in checks if true]


def technical(indices: Sequence[pd.DataFrame]) -> Part:
    usable = [r for r in indices if len(r) >= 21 and (r[["close", "high"]] > 0).all(axis=None)]
    if not usable:
        return Part(None, "Too few prices of the index.")
    found = [_condition(rows) for rows in usable]
    says = list(dict.fromkeys(s for _, flags in found for s in flags))
    text = "; ".join(says) or "no weakness found"
    return Part(round(sum(p for p, _ in found) / len(found)), text[0].upper() + text[1:] + ".")


_CURVE = {"steep contango": 25, "contango": 12, "flat": 0, "backwardation": -8}


def mood(
    fear: float | None, puts_to_calls: float | None, curve: str | None, borrowed: float | None
) -> Part:
    """Fear index, puts for each call, shape of the fear curve, growth of borrowed money in %."""
    if fear is None and puts_to_calls is None and curve is None:
        return Part(None, "Neither the fear index nor the put-call ratio is known.")
    points: float = 0
    if fear is not None:
        points += -8 if fear > 25 else 25 if fear < 12 else 17 if fear < 14 else 8 * (fear < 16)
    if puts_to_calls is not None:
        ratio = puts_to_calls
        points += 35 if ratio < 0.6 else 25 if ratio < 0.7 else 12 * (ratio < 0.8)
    if borrowed is not None:
        points += 15 if borrowed > 30 else 10 if borrowed > 20 else 5 * (borrowed > 10)
    points += _CURVE.get(curve or "", 0)
    return Part(max(0, min(100, points)), "High means that people feel too safe.")


@dataclass(frozen=True)
class Risk:
    score: float
    zone: str
    parts_used: int
    discounted: bool


def risk(parts: Mapping[str, Part]) -> Risk | None:
    """The six parts together, the missing ones left out. None without any."""
    used = dict(parts)
    pair = [parts[n].score for n in ("distribution", "rotation") if n in parts]
    both = len(pair) == 2 and all(s is not None and s >= _TOGETHER for s in pair)
    if both:
        used["rotation"] = Part((parts["rotation"].score or 0) * _DISCOUNT, "")
    score = weighted(used, WEIGHTS)
    if score is None:
        return None
    name = next(n for most, n in ZONES if score <= most)
    return Risk(score, name, sum(p.score is not None for p in parts.values()), both)

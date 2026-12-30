"""What can be wrong with prices. Plain functions: they are given rows and say what they see.

The limits are those of the upstream data-quality-checker, except where the text says otherwise.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from itertools import groupby, pairwise
from typing import Literal, NamedTuple

from finbuzz.data.contracts import Bar

SERIOUS, LOOK, HINT = "serious", "look", "hint"
MIN_COVERAGE = 0.98
"""Upstream: part of the members that must have a price on each day."""
MIN_OWN_COVERAGE = 0.95
MAX_MISSING_DAYS = 2
"""Upstream: a short trading halt is no fault of the data."""
SAME_PRICE = 0.001
"""Sources round differently. Our own limit."""
FROZEN_DAYS = 3
SAME_CLOSE_DAYS = 5
LATE_DAYS = 7
RARELY = 0.01
"""Our own limit: so few days without a trade are only told, and the prices are still good."""
MOST_QUIET = 0.05
"""Our own limit: a share that does not trade on more days than this has no usable price."""
LARGE_MOVE = 0.25
"""Our own limit: no Indian share with a price band of 20% can move so far in one day."""
NEAR_FACTOR = 0.06
FACTORS = (2, 2.5, 3, 4, 5, 6, 8, 10, 11, 20, 25, 50, 100)
NEAR_DAYS = 5


class Fault(NamedTuple):
    kind: Literal[
        "impossible",
        "double",
        "order",
        "gap",
        "split",
        "move",
        "frozen",
        "quiet",
        "late",
        "old",
        "ended",
    ]
    how_bad: Literal["serious", "look", "hint"]
    day: date | None
    text: str


def impossible(rows: Iterable[Bar]) -> list[Fault]:
    """Prices that no trading day can have."""
    found = []
    for r in rows:
        prices = (r.open, r.high, r.low, r.close)
        slack = SAME_PRICE * abs(r.high)
        if not all(math.isfinite(p) for p in (*prices, r.volume)):
            why = "a value is no number"
        elif min(prices) <= 0:
            why = "a price is zero or negative"
        elif r.volume < 0:
            why = "the volume is negative"
        elif r.high < r.low:
            why = "the highest price is below the lowest"
        elif not all(r.low - slack <= p <= r.high + slack for p in (r.open, r.close)):
            why = "the opening or closing price is outside the day's range"
        else:
            continue
        found.append(Fault("impossible", SERIOUS, r.day, why))
    return found


def doubled(rows: Sequence[Bar]) -> list[Fault]:
    """One day twice, or days that are out of order."""
    counts = Counter(r.day for r in rows)
    twice = [Fault("double", SERIOUS, d, f"{n} rows") for d, n in counts.items() if n > 1]
    wrong = [Fault("order", SERIOUS, b.day, f"it comes after {a.day:%d %b %Y}")
             for a, b in pairwise(rows) if b.day < a.day]  # fmt: skip
    return twice + wrong


def gaps(rows: Sequence[Bar], open_days: Iterable[date]) -> list[date]:
    """Days on which the market was open between the first and the last price, without a price."""
    held = {r.day for r in rows}
    return [d for d in open_days if rows[0].day < d < rows[-1].day and d not in held]


def jumps(rows: Sequence[Bar], known: Iterable[date] = ()) -> list[Fault]:
    """Moves from one day to the next that look like a split nobody told us of, and other very
    large ones. `rows` are corrected for the splits we know; `known` are their days."""
    known, found = list(known), []
    for a, b in pairwise(rows):
        if a.close <= 0 or b.close <= 0:
            continue
        ratio = max(a.close / b.close, b.close / a.close)
        factor = next((f for f in FACTORS if abs(ratio / f - 1) <= NEAR_FACTOR), None)
        if factor:
            late = any(abs((b.day - d).days) <= NEAR_DAYS for d in known)
            why = "the split is known but its day or size is wrong" if late else (
                "like a split or bonus that no source named")  # fmt: skip
            way = f"fell to 1/{factor:g}" if b.close < a.close else f"rose to {factor:g} times"
            text = f"the price {way} of the day before, {why}"
            found.append(Fault("split", SERIOUS, b.day, text))
        elif ratio > 1 / (1 - LARGE_MOVE) or b.close / a.close > 1 + LARGE_MOVE:
            move = (b.close / a.close - 1) * 100
            found.append(Fault("move", LOOK, b.day, f"a move of {move:+.1f}% in one day"))
    return found


def frozen(rows: Sequence[Bar]) -> list[Fault]:
    """The very same row again and again: nobody traded, or the source repeats itself."""
    found = []
    for _, same in groupby(rows, key=lambda r: (r.open, r.high, r.low, r.close, r.volume)):
        run = list(same)
        if len(run) >= FROZEN_DAYS:
            text = f"the same prices and volume on {len(run)} days up to {run[-1].day:%d %b %Y}"
            found.append(Fault("frozen", LOOK, run[0].day, text))
    return found


def quiet(rows: Sequence[Bar]) -> list[Fault]:
    """For shares only: an index or a currency has no volume. Days on which nobody traded, and one
    closing price for a week: the price is an old one, written down again."""
    found = []
    if none := [r.day for r in rows if r.volume == 0]:
        part = len(none) / len(rows)
        bad = SERIOUS if part > MOST_QUIET else LOOK if part > RARELY else HINT
        text = f"nobody traded on {len(none)} of {len(rows)} days, the last {none[-1]:%d %b %Y}"
        found.append(Fault("quiet", bad, none[0], text))
    for close, same in groupby(rows, key=lambda r: r.close):
        run = list(same)
        if len(run) >= SAME_CLOSE_DAYS:
            text = f"the closing price stays at {close:g} for {len(run)} days"
            found.append(Fault("frozen", LOOK, run[0].day, text))
    return found


class Judged(NamedTuple):
    faults: list[Fault]
    missing: list[date]
    coverage: float
    """Part of the open days that have a price, from 0 to 1."""

    @property
    def verdict(self) -> Literal["good", "look", "do not use"]:
        if any(f.how_bad == SERIOUS for f in self.faults) or self.thin:
            return "do not use"
        told = [f for f in self.faults if f.how_bad != HINT]
        return "look" if told or self.missing else "good"

    @property
    def thin(self) -> bool:
        return self.coverage < MIN_OWN_COVERAGE and len(self.missing) > MAX_MISSING_DAYS


def judge(
    rows: Sequence[Bar], open_days: Sequence[date], known: Iterable[date] = (),
    since: date | None = None, share: bool = False,
) -> Judged:  # fmt: skip
    """`since` is the first day that was asked for, or the day a younger share was listed. Days
    without a price before the first one count as missing too."""
    first = min(since or rows[0].day, rows[0].day)
    before = [d for d in open_days if first <= d < rows[0].day]
    missing = [*before, *gaps(rows, open_days)]
    between = [d for d in open_days if first <= d <= rows[-1].day]
    faults = [*impossible(rows), *doubled(rows), *jumps(rows, known), *frozen(rows)]
    empty = (rows[0].day - first).days
    if len(before) > MAX_MISSING_DAYS or (not open_days and empty > LATE_DAYS):
        most = (1 - MIN_OWN_COVERAGE) * (rows[-1].day - first).days
        text = f"the first price is of this day, but prices were asked from {first:%d %b %Y} on"
        faults.append(Fault("late", SERIOUS if empty > most else LOOK, rows[0].day, text))
    if share:
        faults += quiet(rows)
    coverage = 1 - len(missing) / len(between) if between else 1.0
    return Judged(sorted(faults, key=lambda f: f.day or date.min), missing, coverage)


class Difference(NamedTuple):
    day: date
    one: float
    other: float

    @property
    def percent(self) -> float:
        return (self.other / self.one - 1) * 100


def differences(one: Sequence[Bar], other: Sequence[Bar], limit: float) -> list[Difference]:
    """Days on which two sources give closing prices further apart than `limit` (0.005 = 0.5%)."""
    second = {r.day: r.close for r in other}
    both = [Difference(r.day, r.close, second[r.day]) for r in one
            if r.day in second and r.close > 0]  # fmt: skip
    return [d for d in both if abs(d.other / d.one - 1) > limit]

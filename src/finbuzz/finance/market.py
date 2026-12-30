"""State of an index: correction, rally attempt, follow-through day and distribution days.

The rules are those of ftd-detector and ibd-distribution-day-monitor (claude-trading-skills),
which follow O'Neil. They were set on US indices. Every table has the days as index, oldest first,
and the columns close, low, high and volume.
"""

from __future__ import annotations

import math
from collections.abc import Set
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from finbuzz.finance import indicators

FALL, FALL_DAYS = 0.03, 3
FIRST_DAY, LAST_DAY = 4, 10
GAINS = ((0.02, "strong"), (0.015, "recommended"), (0.0125, "minimum"))
HEAVY_FALL, KEEPS, CANCELS = 0.002, 25, 0.05
PRESSURE, TOO_MANY, DEEP = 5, 6, 0.10
AVERAGE = 50
FEWEST_AFTER_A_GAP = 60
_TINY = 1e-11

CONFIRMED = ("follow-through", "uptrend resumed")


@dataclass(frozen=True)
class Follow:
    on: date
    day: int
    gain: float
    size: str
    low: float
    volume: float
    compared: float
    above_average: bool | None
    row: int


@dataclass(frozen=True)
class Event:
    on: date
    what: str


@dataclass(frozen=True)
class Rally:
    state: str
    status: str
    day: int = 0
    """Day of the rally attempt, 1 for the first one."""
    day_one: date | None = None
    floor: float | None = None
    """A day that trades below this price ends the rally."""
    peak: float | None = None
    low: float | None = None
    heavy: int = 0
    """Active distribution days since the uptrend was confirmed."""
    pressure: tuple[str, ...] = ()
    follow: Follow | None = None
    events: tuple[Event, ...] = ()


def reference(days: list[date], t: int, short: Set[date]) -> int | None:
    """The day whose volume is compared with day t: the day before, or the last full one."""
    if days[t] not in short and days[t - 1] not in short:
        return t - 1
    return next((k for k in range(t - 1, -1, -1) if days[k] not in short), None)


def _upper_half(row: pd.Series) -> bool:
    return bool(row.high > row.low and (row.close - row.low) / (row.high - row.low) >= 0.5)


def _heavy(rows: pd.DataFrame, days: list[date], t: int, short: Set[date]) -> bool:
    against = reference(days, t, short)
    close, volume = rows["close"], rows["volume"]
    fell = close.iloc[t] / close.iloc[t - 1] - 1 <= -HEAVY_FALL + _TINY
    return bool(fell and against is not None and volume.iloc[t] > volume.iloc[against])


@dataclass
class _Walk:
    """One pass over the days, oldest first. Only this module sees it."""

    rows: pd.DataFrame
    short: Set[date]
    phase: str = "none"
    label: str = "correction"
    peak: float = 0.0
    peak_row: int = 0
    falls: int = 0
    low_close: float = math.inf
    segment: float = math.inf
    floor: float = math.inf
    armed: bool = True
    day: int = 0
    day_one: int | None = None
    follow: Follow | None = None
    peak_before: float = 0.0
    resumed: bool = False
    heavy: list[int] = field(default_factory=list)
    calm: bool = True
    pressure: list[str] = field(default_factory=list)
    regained: bool = False
    warned: bool = False
    events: list[Event] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.days = [d.date() for d in pd.DatetimeIndex(self.rows.index)]
        self.close = self.rows["close"].tolist()
        self.lows = self.rows["low"].tolist()
        self.highs = self.rows["high"].tolist()
        self.volume = self.rows["volume"].tolist()
        self.mean = self.rows["close"].rolling(AVERAGE).mean().tolist()
        self.peak = self.close[0]

    def note(self, t: int, what: str) -> None:
        self.events.append(Event(self.days[t], what))

    def upper(self, t: int) -> bool:
        return _upper_half(self.rows.iloc[t])

    def go(self) -> None:
        steps = {"none": self.quiet, "correction": self.falling, "rally": self.rallying,
                 "confirmed": self.rising}  # fmt: skip
        for t in range(1, len(self.close)):
            steps[self.phase](t)

    def quiet(self, t: int) -> None:
        close = self.close[t]
        if close > self.peak:
            self.peak, self.peak_row, self.falls = close, t, 0
        elif close < self.close[t - 1]:
            self.falls += 1
        if close <= self.peak * (1 - FALL) and self.falls >= FALL_DAYS:
            self.correct(t, "correction")

    def correct(self, t: int, why: str, *, may_start: bool = True) -> None:
        since = range(self.peak_row, t + 1)
        self.low_close = min(self.close[k] for k in since)
        self.segment = min(self.lows[k] for k in since)
        self.phase, self.label, self.follow, self.resumed = "correction", "correction", None, False
        self.armed, self.heavy, self.day, self.day_one = True, [], 0, None
        self.note(t, why)
        if may_start and self.close[t] == self.low_close and self.upper(t):
            self.start(t)

    def falling(self, t: int) -> None:
        close = self.close[t]
        self.segment = min(self.segment, self.lows[t])
        lowest = close < self.low_close
        self.low_close = min(self.low_close, close)
        if self.resume(t):
            return
        if not self.armed:
            self.armed = close < self.close[t - 1]
            return
        if self.upper(t) or (not lowest and close > self.close[t - 1]):
            self.start(t)

    def start(self, t: int) -> None:
        self.phase, self.day, self.day_one = "rally", 1, t
        self.floor, self.armed, self.follow = self.segment, True, None
        self.note(t, "rally day 1")

    def resume(self, t: int) -> bool:
        """A close above the high the fall started from ends the correction."""
        if self.close[t] <= self.peak:
            return False
        if self.phase != "rally":
            self.floor = self.segment
        self.follow, self.warned, self.resumed = None, True, True
        self.confirm(t, "uptrend resumed on a new high")
        return True

    def confirm(self, t: int, why: str) -> None:
        self.peak_before, self.peak, self.peak_row = self.peak, self.close[t], t
        self.phase, self.heavy, self.calm = "confirmed", [], True
        self.pressure, self.regained = [], False
        self.note(t, why)
        self.weigh(t)

    def rallying(self, t: int) -> None:
        close = self.close[t]
        self.day += 1
        if self.lows[t] < self.floor:
            self.again(t, "rally failed")
            self.resume(t)
            return
        self.low_close = min(self.low_close, close)
        gain, against = close / self.close[t - 1] - 1, reference(self.days, t, self.short)
        size = next((name for least, name in GAINS if gain >= least - _TINY), "")
        heavier = against is not None and self.volume[t] > self.volume[against]
        if FIRST_DAY <= self.day <= LAST_DAY and size and heavier and against is not None:
            earlier = self.volume[max(0, t - AVERAGE) : t]
            self.follow = Follow(
                self.days[t], self.day, gain, size, self.lows[t], self.volume[t],
                self.volume[against], self.volume[t] > sum(earlier) / len(earlier), t,
            )  # fmt: skip
            self.warned, self.resumed = False, False
            self.confirm(t, "follow-through day")
            return
        if self.day > LAST_DAY:
            self.again(t, "rally failed", "no follow-through by day 10")
            self.armed = close < self.close[t - 1]
        self.resume(t)

    def again(self, t: int, label: str, why: str = "") -> None:
        """Back to the correction; a new fall is measured from this day."""
        self.phase, self.label = "correction", label
        self.segment, self.low_close = self.lows[t], self.close[t]
        self.note(t, why or f"{label}: the low of the rally was broken")

    def rising(self, t: int) -> None:
        close = self.close[t]
        if self.lows[t] < self.floor:
            self.peak = max(self.peak, close)
            self.broken(t)
            return
        if close > self.peak:
            self.peak, self.peak_row = close, t
        self.heavy = [
            k for k in self.heavy
            if t - k <= KEEPS and self.highs[t] < self.close[k] * (1 + CANCELS)
        ]  # fmt: skip
        if _heavy(self.rows, self.days, t, self.short):
            self.heavy.append(t)
        mean, down = self.mean[t], 1 - close / self.peak
        if len(self.heavy) >= TOO_MANY and close < mean:
            self.correct(t, "uptrend ended: six distribution days", may_start=False)
        elif down >= DEEP - _TINY:
            self.correct(t, "uptrend ended: ten per cent below its high", may_start=False)
        else:
            self.weigh(t)

    def broken(self, t: int) -> None:
        self.peak = max(self.peak, self.peak_before)
        self.again(t, "follow-through failed" if self.follow else "correction")
        self.heavy, self.resumed = [], False

    def weigh(self, t: int) -> None:
        close, mean = self.close[t], self.mean[t]
        self.regained = self.regained or close > mean
        causes = []
        if len(self.heavy) >= PRESSURE:
            causes.append("five or more distribution days")
        if self.regained and close < mean:
            causes.append("below the 50-day average")
        if not self.warned and self.follow and close < self.follow.low:
            self.warned = True
            causes.append("closed below the low of the follow-through day")
        if self.calm:
            self.calm, self.pressure = not causes, causes
        elif len(self.heavy) < PRESSURE and close > mean:
            self.calm, self.pressure = True, []
        else:
            self.pressure = causes or self.pressure

    def result(self) -> Rally:
        state = {
            "none": "no signal", "correction": self.label,
            "rally": "rally attempt" if self.day < FIRST_DAY else "window open",
            "confirmed": "uptrend resumed" if self.resumed else "follow-through",
        }[self.phase]  # fmt: skip
        status = {"none": "", "confirmed": "confirmed uptrend"}.get(self.phase, "correction")
        if self.phase == "confirmed" and not self.calm:
            status = "uptrend under pressure"
        known = self.phase != "none"
        return Rally(
            state, status, self.day if self.phase == "rally" else 0,
            self.days[self.day_one] if self.day_one is not None else None,
            self.floor if self.phase in ("rally", "confirmed") else None,
            self.peak, self.low_close if known else None, len(self.heavy),
            tuple(self.pressure) if self.phase == "confirmed" else (), self.follow,
            tuple(self.events),
        )  # fmt: skip


def _bad(rows: pd.DataFrame) -> pd.Series:
    """Days with a price or a volume missing. An index never has a day without volume."""
    needed = rows[["close", "low", "volume"]]
    return (~(needed > 0)).any(axis=1)


def rally(rows: pd.DataFrame, short: Set[date] = frozenset()) -> Rally | None:
    """None when missing days hide the state. `short` names sessions that were cut short.

    After a gap the reading starts anew behind it, and needs 60 whole days and a correction.
    """
    bad = _bad(rows)
    if bad.any():
        last = int(bad.to_numpy().nonzero()[0][-1])
        rows = rows.iloc[last + 1 :]
        if len(rows) < FEWEST_AFTER_A_GAP:
            return None
    if len(rows) < 2:
        return None
    walk = _Walk(rows, short)
    walk.go()
    found = walk.result()
    return None if bad.any() and found.state == "no signal" else found


@dataclass(frozen=True)
class Both:
    state: str
    status: str
    dual: bool
    source: int | None
    """Which index the follow-through is taken from."""


_ORDER = ("window open", "rally attempt", "follow-through failed", "correction", "rally failed",
          "no signal")  # fmt: skip


def together(first: Rally | None, second: Rally | None) -> Both:
    """One index that confirms is enough. A gap in one of them leaves no reading."""
    if first is None or second is None:
        return Both("no reading", "", False, None)
    pair = (first, second)
    states = [r.state for r in pair]
    dual = states == ["follow-through"] * 2
    state = next((s for s in (*CONFIRMED, *_ORDER) if s in states), "no signal")
    status = ""
    if state in CONFIRMED:
        calm = any(r.status == "confirmed uptrend" for r in pair)
        status = "confirmed uptrend" if calm else "uptrend under pressure"
    elif any(r.status == "correction" for r in pair):
        status = "correction"
    return Both(state, status, dual, _source(pair))


def _source(pair: tuple[Rally, Rally]) -> int | None:
    """A follow-through that still holds; a failed one only when nothing else is under way."""
    holding = [i for i, r in enumerate(pair) if r.state == "follow-through"]
    if holding:
        return holding[0]
    active = {"window open", "rally attempt", *CONFIRMED}
    if any(r.state in active for r in pair):
        return None
    return next((i for i, r in enumerate(pair) if r.state == "follow-through failed"), None)


@dataclass(frozen=True)
class Quality:
    score: int
    name: str
    parts: tuple[tuple[str, int, str], ...]


def _after(rows: pd.DataFrame, follow: Follow, short: Set[date]) -> tuple[int, list[int]]:
    """Days seen after the follow-through day, at most five, and which were distribution days."""
    days = [d.date() for d in pd.DatetimeIndex(rows.index)]
    start = days.index(follow.on)
    seen = range(start + 1, min(start + 6, len(days)))
    return len(seen), [t - start for t in seen if _heavy(rows, days, t, short)]


def quality(
    found: Rally, rows: pd.DataFrame, *, dual: bool = False, short: Set[date] = frozenset()
) -> Quality | None:
    """0 to 100, how good the follow-through day was. None without one: that is not a zero."""
    follow = found.follow
    if follow is None:
        return None
    base = 60 if follow.day <= 7 else 50
    gain = {"strong": 15, "recommended": 10, "minimum": 5}[follow.size]
    volume = 10 if follow.above_average else 0
    seen, heavy = _after(rows, follow, short)
    health, says = 0, "no day after it yet"
    if seen:
        health, says = 10, "no distribution day in the days after it"
    if heavy:
        health = -30 if heavy[0] <= 2 else -15 if heavy[0] == 3 else -5
        health -= 20 if len(heavy) >= 2 else 0
        says = "distribution soon after it"
    parts = (
        ("Day of the rally", base, "day 4 to 7 counts most"),
        ("Rise on the day", gain, follow.size),
        ("Volume", volume, "above" if volume else "not above its 50-day average"),
        ("Second index", 15 if dual else 0, "confirms too" if dual else "does not confirm"),
        ("Days after it", health, says),
    )
    score = max(0, min(100, sum(p[1] for p in parts)))
    if found.state == "follow-through failed":
        return _held(0, "Failed", parts, "the low of the rally was broken, so the day failed")
    start = [d.date() for d in pd.DatetimeIndex(rows.index)].index(follow.on)
    if (rows["close"].iloc[start + 1 :] < follow.low).any():
        return _held(min(score, 59), "Under pressure", parts,
                     "a later close fell below the low of the follow-through day")  # fmt: skip
    names = ((80, "Strong"), (60, "Moderate"), (40, "Weak"), (0, "Very weak"))
    name = next(n for least, n in names if score >= least)
    return _held(score, name, parts, "the score ends at 0 and at 100")


def _held(score: int, name: str, parts: tuple, why: str) -> Quality:
    """When the score is not the sum of its parts, a last part says by how much and why."""
    given = sum(p[1] for p in parts)
    if score != given:
        parts = (*parts, (f"Held at {score}", score - given, why))
    return Quality(score, name, parts)


@dataclass(frozen=True)
class HeavyDay:
    on: date
    fall: float
    age: int
    status: str


@dataclass(frozen=True)
class Distribution:
    days: tuple[HeavyDay, ...]
    in_5: int
    in_15: int
    in_25: int
    below_both: bool | None
    """Under its 21-day and its 50-day average. The original names this field "or"."""
    level: str
    skipped: int


def level(in_5: int, in_15: int, in_25: int, below_both: bool | None) -> str:
    if in_25 >= 6 or in_15 >= 4 or (below_both and in_25 >= 5):
        return "severe"
    if in_25 >= 5 or in_15 >= 3 or in_5 >= 2:
        return "high"
    return "caution" if in_25 >= 3 else "normal"


def _heavy_day(rows: pd.DataFrame, days: list[date], t: int) -> HeavyDay:
    close, age = rows["close"].iloc[t], len(rows) - 1 - t
    later = rows["high"].iloc[t + 1 : t + 1 + KEEPS]
    status = "expired" if age > KEEPS else "active"
    if (later >= close * (1 + CANCELS)).any():
        status = "cancelled"
    return HeavyDay(days[t], close / rows["close"].iloc[t - 1] - 1, age, status)


def distribution(rows: pd.DataFrame, short: Set[date] = frozenset()) -> Distribution:
    """Days that fell 0.2% or more on more volume, newest first, and what they add up to."""
    days = [d.date() for d in pd.DatetimeIndex(rows.index)]
    bad = (~(rows[["close", "volume"]] > 0)).any(axis=1).tolist()
    found, skipped = [], 0
    for t in range(1, len(rows)):
        against = reference(days, t, short)
        if bad[t] or bad[t - 1] or against is None or bad[against]:
            skipped += 1
        elif _heavy(rows, days, t, short):
            found.append(_heavy_day(rows, days, t))
    ages = [d.age for d in found if d.status == "active"]
    in_5, in_15, in_25 = (sum(a <= n for a in ages) for n in (5, 15, 25))
    below = _below_both(rows["close"])
    return Distribution(
        tuple(reversed(found)), in_5, in_15, in_25, below, level(in_5, in_15, in_25, below), skipped
    )


def _below_both(close: pd.Series) -> bool | None:
    if len(close) < AVERAGE or not (close > 0).all():
        return None
    now = close.iloc[-1]
    fast, slow = indicators.ema(close, 21).iloc[-1], close.tail(AVERAGE).mean()
    return bool(now <= fast and now <= slow)

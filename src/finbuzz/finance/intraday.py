"""Did a share break out of its pattern today, by the exact rules of the original's intraday check?

The rules are those of `check_vcp_intraday_entry.py`, which knows only New York's hours. Here the
hours come from the caller. A test runs both on the same American prices.
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

STEP = timedelta(minutes=5)
REFERENCES = 20
"""Full sessions before the day whose volume in the same five minutes is compared."""
LEAST_VOLUME, UPPER, MOST_RISK = Decimal("1.5"), Decimal("0.60"), Decimal("0.08")


class Traded(Protocol):
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class Levels:
    pivot: float
    stop: float
    most: float
    """The highest price at which you still buy."""


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    signal: datetime | None = None
    """Start of the five minutes that broke out."""
    volume: float | None = None
    """Times the usual volume of these five minutes."""
    next_open: float | None = None
    paid: float | None = None


def grid(opens: datetime, closes: datetime) -> list[datetime]:
    return [opens + n * STEP for n in range((closes - opens) // STEP)]


def unusable(levels: Levels) -> str:
    """Why these levels cannot be checked, or nothing."""
    pivot, stop, most = map(_exact, (levels.pivot, levels.stop, levels.most))
    if not 0 < stop < pivot < most:
        return "the stop must be below the pivot, and the highest price you pay above it"
    if (most - stop) / most > MOST_RISK:
        return "the stop is more than 8% below the highest price you pay"
    return ""


def judge(
    today: Sequence[datetime], bars: Mapping[datetime, Traded],
    references: Sequence[Sequence[datetime]], levels: Levels, now: datetime, *,
    past: bool, same_slot: bool = False, slip: float = 0.0005,
) -> Verdict:  # fmt: skip
    """`past`: the day is over and the price of the next five minutes is known. `same_slot`:
    enough when the compared five minutes are there, though other parts of those days miss."""
    pivot, stop = _exact(levels.pivot), _exact(levels.stop)
    before = None
    for n, start in enumerate(today):
        if start + STEP > now:
            break
        if start not in bars:
            return Verdict("DATA_INSUFFICIENT", "SESSION_SLOT_MISSING", start)
        o, high, low, close = _prices(bars[start])
        if low <= stop:
            return Verdict("INVALIDATED", "STRUCTURAL_STOP_TOUCHED_BEFORE_CONFIRMATION", start)
        last, before = (o if before is None else before), close
        strong = high > low and (close - low) / (high - low) >= UPPER
        if not (last <= pivot < close and strong):
            continue
        times, problem = _against_usual(bars, references, n, start, same_slot)
        if problem:
            return Verdict("DATA_INSUFFICIENT", problem, start)
        if times >= LEAST_VOLUME:
            return _after(today, bars, levels, now, n, float(times), past, slip)
    if today and now >= today[-1] + STEP:
        return Verdict("SKIP", "SESSION_ENDED_WITHOUT_CONFIRMATION")
    return Verdict("WAIT", "NO_COMPLETED_QUALIFYING_CROSS")


def _against_usual(
    bars: Mapping[datetime, Traded], references: Sequence[Sequence[datetime]], n: int,
    start: datetime, same_slot: bool,
) -> tuple[Decimal, str]:  # fmt: skip
    needed = [ref[n] for ref in references] if same_slot else [t for r in references for t in r]
    if len(references) < REFERENCES or any(t not in bars for t in needed):
        return Decimal(0), "REFERENCE_SESSION_INCOMPLETE"
    usual = statistics.median(_exact(bars[ref[n]].volume) for ref in references)
    if usual <= 0:
        return Decimal(0), "REFERENCE_VOLUME_NONPOSITIVE"
    return _exact(bars[start].volume) / usual, ""


def _after(
    today: Sequence[datetime], bars: Mapping[datetime, Traded], levels: Levels, now: datetime,
    n: int, times: float, past: bool, slip: float,
) -> Verdict:  # fmt: skip
    signal = today[n]
    if n + 1 == len(today):
        return Verdict("SKIP", "NO_NEXT_REGULAR_BAR", signal, times)
    following = today[n + 1]
    if not past:
        if now >= following + STEP or now >= today[-1] + STEP:
            return Verdict("EXPIRED", "SIGNAL_WINDOW_ENDED", signal, times)
        return Verdict("CONFIRMED", "CHECK_CURRENT_EXECUTABLE_PRICE_MANUALLY", signal, times)
    if following + STEP > now:
        return Verdict("WAIT", "AWAITING_COMPLETED_NEXT_BAR_FOR_REPLAY", signal, times)
    if following not in bars:
        return Verdict("DATA_INSUFFICIENT", "NEXT_BAR_MISSING", signal, times)
    price = _exact(bars[following].open)
    paid = price * (1 + _exact(slip))
    if price <= _exact(levels.pivot) or paid > _exact(levels.most):
        return Verdict("SKIP", "NEXT_OPEN_OUTSIDE_BUY_RANGE", signal, times, float(price))
    return Verdict("REPLAY_ELIGIBLE", "MODELED_NEXT_OPEN_NOT_AN_ACTUAL_FILL", signal, times,
                   float(price), float(paid))  # fmt: skip


def _exact(value: float) -> Decimal:
    return Decimal(str(value))


def _prices(bar: Traded) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    return tuple(_exact(v) for v in (bar.open, bar.high, bar.low, bar.close))

"""When most traders stand on one side: the position index, the turn of the weekly chart and the
order in which the three checks count (Jason Shapiro's method, upstream `cot-contrarian-detector`,
`technical-analyst` and `contrarian-setup-gate`)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import groupby
from typing import Literal, Protocol

Side = Literal["long", "short"]
State = Literal["yes", "no", "unknown", "open"]
"""open: nobody has looked yet. unknown: looked, and the evidence does not carry an answer."""
Sure = Literal["high", "medium"]


def place(values: Sequence[float], back: int) -> float | None:
    """0 is the lowest and 100 the highest of the last `back` values. None when there are fewer
    or all are the same."""
    if len(values) < back:
        return None
    seen = values[-back:]
    low, high = min(seen), max(seen)
    return None if low == high else (seen[-1] - low) / (high - low) * 100


def crowd(index: float, high: float = 90, low: float = 10) -> Side | None:
    return "long" if index >= high else "short" if index <= low else None


# The weekly chart


class Bar(Protocol):
    day: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Week:
    start: date
    open: float
    high: float
    low: float
    close: float

    def turned(self) -> Week:
        """Upside down, so that one set of rules serves both sides of the crowd."""
        return Week(self.start, -self.open, -self.low, -self.high, -self.close)


def weeks(bars: Iterable[Bar], today: date, *, rests: bool = False) -> list[Week]:
    """Weeks from Monday to Sunday that are over, so not the week of `today`. `rests`: nobody
    trades at the weekend, so on Saturday the week is over once the price of Friday is there."""
    made = []
    held = sorted((b for b in bars if b.day <= today), key=lambda b: b.day)
    for (year, number), group in groupby(held, key=lambda b: b.day.isocalendar()[:2]):
        days = list(group)
        over = rests and today.isoweekday() >= 6 and any(d.day.isoweekday() == 5 for d in days)
        if (year, number) == today.isocalendar()[:2] and not over:
            continue
        made.append(
            Week(date.fromisocalendar(year, number, 1), days[0].open, max(d.high for d in days),
                 min(d.low for d in days), days[-1].close)
        )  # fmt: skip
    return made


@dataclass(frozen=True)
class Turn:
    state: State
    why: str
    """key_reversal, failed_extreme, failed_breakout, crowd_goes_on, stop_passed, no_turn,
    too_few_weeks"""
    sure: Sure = "medium"
    signs: tuple[tuple[str, date], ...] = ()
    """Every sign of the last weeks with the week in which it showed."""
    stop: float | None = None
    stop_week: date | None = None
    pivot: bool = False
    """Whether the stop is a real turning point; if not, the furthest price of the last weeks."""
    used: int = 0
    last_week: date | None = None
    """The Monday of the last full week."""


LOOK, FAR, RECENT, LEAST = 13, 52, 4, 30


def turn(
    held: Sequence[Week], side: Side, *, look: int = LOOK, far: int = FAR, recent: int = RECENT,
    least: int = LEAST,
) -> Turn:  # fmt: skip
    """Has the weekly chart turned against the crowd? Without a sign the answer is no."""
    if len(held) < least:
        return Turn("unknown", "too_few_weeks", used=len(held))
    # Written for a crowd that is long: the highs are watched.
    seen = [w.turned() for w in held] if side == "short" else list(held)
    found = {
        "key_reversal": _key_reversal(seen, look, recent),
        "failed_extreme": _failed_extreme(seen, far, recent),
        "failed_breakout": _failed_breakout(seen, far, recent),
    }
    signs = {name: at for name, at in found.items() if at is not None}
    newest = max(signs, key=lambda name: signs[name], default=None)
    at, pivot = _stop(seen, look, far)
    kept = {
        "signs": tuple((n, seen[i].start) for n, i in signs.items()), "used": len(seen),
        "stop": held[at].low if side == "short" else held[at].high,
        "stop_week": seen[at].start, "pivot": pivot, "last_week": seen[-1].start,
    }  # fmt: skip
    if _goes_on(seen, far, len(seen) - recent if newest is None else signs[newest] + 1):
        return Turn("no", "crowd_goes_on", **kept)
    if newest is None:
        return Turn("no", "no_turn", **kept)
    reversal = found["key_reversal"]
    extreme = (
        reversal is not None and reversal >= far
        and seen[reversal].high > max(w.high for w in seen[reversal - far : reversal])
    )  # fmt: skip
    sure: Sure = "high" if len(signs) > 1 or (extreme and far >= FAR) else "medium"
    return Turn("yes", newest, sure, **kept)


def still(found: Turn, bars: Iterable[Bar], side: Side) -> Turn:
    """The same turn, or none if a day since then went beyond its stop. The signs come from full
    weeks only, and the price of the running week may have proved them wrong already."""
    if found.state != "yes" or found.stop is None or found.last_week is None:
        return found
    since = [b for b in bars if b.day > found.last_week + timedelta(6)]
    passed = (any(b.high > found.stop for b in since) if side == "long" else
              any(b.low < found.stop for b in since))  # fmt: skip
    return replace(found, state="no", why="stop_passed") if passed else found


def _key_reversal(seen: list[Week], look: int, recent: int) -> int | None:
    """A new high of the last weeks, and a close below the low of the week before."""
    for i in range(len(seen) - 1, max(len(seen) - recent, 1) - 1, -1):
        before = max(w.high for w in seen[max(i - look, 0) : i])
        if seen[i].high > before and seen[i].close < seen[i - 1].low:
            return i
    return None


def _failed_extreme(seen: list[Week], far: int, recent: int) -> int | None:
    """Above the high of the last year within the week, and closed below it again."""
    for i in range(len(seen) - 1, max(len(seen) - recent, 1) - 1, -1):
        level = max(w.high for w in seen[max(i - far, 0) : i])
        if seen[i].high > level > seen[i].close:
            return i
    return None


def _failed_breakout(seen: list[Week], far: int, recent: int) -> int | None:
    """A week closed above that high, and one of the next three closed below it again."""
    first, best = len(seen) - recent, None
    for b in range(max(first - 3, 1), len(seen) - 1):
        level = max(w.high for w in seen[max(b - far, 0) : b])
        if seen[b].close <= level:
            continue
        fell = next((f for f in range(b + 1, min(b + 4, len(seen))) if seen[f].close < level), None)
        if fell is not None and fell >= first and (best is None or fell > best):
            best = fell
    return best


def _goes_on(seen: list[Week], far: int, since: int) -> bool:
    """A new highest close after the newest sign: the crowd is still being paid."""
    return any(
        seen[i].close > max(w.close for w in seen[max(i - far, 0) : i])
        for i in range(max(since, 1), len(seen))
    )


def _stop(seen: list[Week], look: int, far: int) -> tuple[int, bool]:
    """The newest high with two lower ones on each side, if no later week went above it; if not,
    the highest of the last weeks. A stop that the price has passed already is none: the original
    takes such a high, and its stop can then lie on the wrong side of the price."""
    last = len(seen) - 3
    for i in range(last, max(2, last - far + 1) - 1, -1):
        if seen[i].high > max(seen[j].high for j in (i - 2, i - 1, i + 1, i + 2)):
            if seen[i].high >= max(w.high for w in seen[i:]):
                return i, True
            break
    return max(range(max(len(seen) - look, 0), len(seen)), key=lambda i: seen[i].high), False


# The three checks together

Verdict = Literal["ready", "wait_for_price", "crowded", "rejected", "not_enough"]


def decide(crowded: State, news: State, price: State) -> tuple[Verdict, str]:
    """One check after the other. A later one never softens what an earlier one said. The second
    value names the check that decided."""
    if crowded != "yes":
        return ("rejected" if crowded == "no" else "not_enough"), "crowd"
    if news in ("no", "unknown"):
        return ("rejected" if news == "no" else "not_enough"), "news"
    if price in ("no", "unknown"):
        return ("rejected" if price == "no" else "not_enough"), "price"
    if news == "open":
        return "crowded", "news"
    return ("ready", "") if price == "yes" else ("wait_for_price", "price")

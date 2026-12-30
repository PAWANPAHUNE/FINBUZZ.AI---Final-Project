"""Corrects old prices for splits and bonuses, using only those known on a given day."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import date

from finbuzz.data.contracts import Bar

NEAR_DAYS = 5
"""Two sources may name different ex-days for one split."""
CLEAR = 1.5
"""How many times closer one explanation must be than the other. Between them nothing is said."""
SMALL = math.log(1.3)
"""A smaller split or bonus cannot be told from an ordinary day by the price."""


def adjust(
    rows: Iterable[Bar], factors: Iterable[tuple[date, float]], known_on: date,
    beside: Iterable[tuple[date, float]] = (),
) -> list[Bar]:  # fmt: skip
    """`factors`: the ex-day, and the shares held after it for one held before it. `beside`: what a
    demerger or a rights issue took from the price. It changed no number of shares."""
    known = [(day, factor) for day, factor in factors if day <= known_on]
    taken = [(day, factor) for day, factor in beside if day <= known_on]
    made = []
    for row in rows:
        shares = math.prod(factor for day, factor in known if row.day < day)
        total = shares * math.prod(factor for day, factor in taken if row.day < day)
        if total == 1:
            made.append(row)
            continue
        made.append(
            Bar(
                day=row.day, open=row.open / total, high=row.high / total, low=row.low / total,
                close=row.close / total, volume=row.volume * shares,
            )
        )  # fmt: skip
    return made


def by_day(factors: Iterable[tuple[date, float]]) -> list[tuple[date, float]]:
    """A split and a bonus on one day are one step in the price."""
    held: dict[date, float] = {}
    for day, factor in factors:
        held[day] = held.get(day, 1.0) * factor
    return sorted(held.items())


def fell(rows: list[Bar], day: date, factor: float) -> bool | None:
    """Did the price change by the factor on that day? None when it cannot be told: no price on
    one side, a small factor, or a move that fits neither. `rows` are oldest first."""
    before = [r for r in rows if r.day < day]
    after = [r for r in rows if r.day >= day]
    if not before or not after or factor <= 0 or abs(math.log(factor)) < SMALL:
        return None
    # On a scale where halves and doubles are equal.
    move = math.log(before[-1].close / after[0].open)
    from_none, from_factor = abs(move), abs(move - math.log(factor))
    if from_factor * CLEAR < from_none:
        return True
    return False if from_none * CLEAR < from_factor else None


def place(rows: list[Bar], day: date, factor: float) -> date | None:
    """The day on which these prices show the split. Sources may differ by some days about it.
    None when the prices do not show it at all, so one of the two is wrong."""
    small = abs(math.log(factor)) < SMALL
    if small or not any(r.day < day for r in rows) or not any(r.day >= day for r in rows):
        return day
    if fell(rows, day, factor):
        return day
    near = [r.day for r in rows if abs((r.day - day).days) <= NEAR_DAYS]
    shown = [d for d in near if fell(rows, d, factor)]
    return shown[0] if len(shown) == 1 else None


def as_raw(rows: list[Bar], factors: list[tuple[date, float]]) -> list[Bar] | None:
    """The prices of each day as they were, from a source that may have corrected them already.

    At a split the real price falls by the factor. A series without that fall was corrected. None
    when that cannot be told: the prices may then not be called real.
    """
    ordered = sorted(rows, key=lambda r: r.day)
    if not ordered:
        return []
    if any(day > ordered[-1].day for day, _ in factors):
        return None  # Already counted in, or not yet?
    inside = [(d, f) for d, f in by_day(factors) if ordered[0].day < d <= ordered[-1].day]
    seen = [fell(ordered, day, factor) for day, factor in inside]
    clear = {s for s in seen if s is not None}
    # A source treats all of them alike, so the clear ones speak for a small one.
    if inside and len(clear) != 1:
        return None
    if clear == {False} and any(
        place(ordered, d, f) is not None for (d, f), s in zip(inside, seen, strict=True)
        if s is False
    ):  # fmt: skip
        return None  # It fell, only on another day.
    if not inside or clear == {True}:
        return list(rows)
    made = {r.day: r for r in adjust(ordered, [(d, 1 / f) for d, f in inside], date.max)}
    return [made[r.day] for r in rows]

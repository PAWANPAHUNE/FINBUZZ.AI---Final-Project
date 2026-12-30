"""Whether a published change in a year agrees with the index it is worked out from."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import NamedTuple

SLACK = 0.3
"""Points. An index is published to one decimal, so a rate worked out from it is not exact."""

Index = Mapping[tuple[int, int], float]
"""The level of each month, by year and month, on one base year."""


class Doubt(NamedTuple):
    end: date
    value: float
    before: float | None
    """The value of the period before, when there is one that is not in doubt."""
    worked: float | None
    """What the nearest index gives for that month. None when no index can say."""


def worked(index: Index, end: date) -> float | None:
    """The change of the index in the twelve months to `end`."""
    now, then = index.get((end.year, end.month)), index.get((end.year - 1, end.month))
    return (now / then - 1) * 100 if now is not None and then else None


def doubts(
    rates: Sequence[tuple[date, float]], indexes: Sequence[Index], step: float
) -> list[Doubt]:
    """`rates` oldest first. In doubt is a rate that none of the indexes of its month gives, and
    a rate that no index can check, more than `step` points from the one before, unless the one
    after stays near it."""
    found: list[Doubt] = []
    before = None
    for number, (end, value) in enumerate(rates):
        given = [w for i in indexes if (w := worked(i, end)) is not None]
        if given:
            nearest = min(given, key=lambda w: abs(w - value))
            doubted = abs(nearest - value) > SLACK
        else:
            nearest = None
            after = rates[number + 1][1] if number + 1 < len(rates) else None
            doubted = before is not None and abs(value - before) > step
            doubted = doubted and (after is None or abs(after - value) > step)
        if doubted:
            found.append(Doubt(end, value, before, nearest))
        else:
            before = value
    return found

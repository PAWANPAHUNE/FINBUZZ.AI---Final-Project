"""Has something changed the way it behaves? The newest value against its own past."""

from __future__ import annotations

from collections.abc import Sequence
from statistics import median
from typing import NamedTuple

FEWEST = 8
"""Earlier values that are needed before anything can be called unusual."""
WIDE = 5.0
_TO_DEVIATION = 1.4826


class Usual(NamedTuple):
    middle: float
    room: float
    """The newest value may lie this far from the middle."""

    def is_odd(self, value: float) -> bool:
        return abs(value - self.middle) > self.room


def usual(past: Sequence[float], least_room: float) -> Usual | None:
    """The middle of earlier values and five times their usual distance from it. One wild day in the
    past hardly moves either. `least_room` keeps a very steady past from making trifles odd."""
    if len(past) < FEWEST:
        return None
    middle = median(past)
    spread = median(abs(v - middle) for v in past)
    return Usual(middle, max(least_room, WIDE * _TO_DEVIATION * spread))


def fewer_wins(before: Sequence[bool], lately: Sequence[bool]) -> float | None:
    """How likely it is to win so rarely lately if nothing has changed. None: too few trades."""
    from scipy.stats import hypergeom

    if len(before) < 20 or len(lately) < 10:
        return None
    every, wins = len(before) + len(lately), sum(before) + sum(lately)
    return float(hypergeom.cdf(sum(lately), every, wins, len(lately)))

"""Which lines of paper are one share over time.

A symbol changes when a company takes another name, an ISIN changes at a split. The exchange's
files name both on each day, so one of them proves the other. What nothing proves stays apart.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import NamedTuple

NEXT_DAY = timedelta(7)
"""No market we read was closed for longer, so two days further apart are not neighbours."""
SETTLES = timedelta(10)
"""The old name can still be in the files for some days."""
ISSUER = 7
"""INE296A01024: the first seven signs are the company, the rest is the paper."""
MOST = 20


class Paper(NamedTuple):
    id: int
    symbol: str
    isin: str
    kind: str
    first: date
    last: date


class Changed(NamedTuple):
    old: str
    new: str
    day: date


class Line(NamedTuple):
    """One share over time, oldest paper first."""

    papers: tuple[Paper, ...] = ()
    apart: tuple[str, ...] = ()
    """A sentence for each paper of the same name that could not be joined."""

    @property
    def last(self) -> date:
        return self.papers[-1].last


class Papers:
    """`days`: the days we hold a file of, in order."""

    def __init__(
        self, papers: Iterable[Paper], changed: Iterable[Changed], days: Sequence[date]
    ) -> None:
        self._days = days
        self._by: dict[str, list[Paper]] = {}
        for p in papers:
            for key in {p.symbol, p.isin}:
                self._by.setdefault(key, []).append(p)
        self._into: dict[str, list[Changed]] = {}
        self._out: dict[str, list[Changed]] = {}
        for c in changed:
            self._into.setdefault(c.new, []).append(c)
            self._out.setdefault(c.old, []).append(c)

    def line(self, symbol: str) -> Line:
        """The share that has this name now, or had it last."""
        named = sorted(self._by.get(symbol, []), key=lambda p: p.last)
        newest = named[-1] if named else self._under_old_name(symbol)
        if newest is None:
            return Line()
        made = [newest]
        while len(made) < MOST and (later := self._next(made[-1], forward=True)):
            made.append(later)
        while len(made) < MOST and (before := self._next(made[0], forward=False)):
            made.insert(0, before)
        apart = tuple(
            f"Another share was called {symbol} from {p.first:%d %b %Y} to {p.last:%d %b %Y} "
            f"({p.isin}). Nothing proves that it is the same, so it is left out."
            for p in named if p not in made
        )  # fmt: skip
        return Line(tuple(made), apart)

    def _under_old_name(self, symbol: str) -> Paper | None:
        """The files may end before the day on which the share got its new name."""
        found = [p for c in self._into.get(symbol, ()) for p in self._by.get(c.old, ())
                 if p.symbol == c.old and p.last <= c.day + SETTLES]  # fmt: skip
        return max(found, key=lambda p: p.last, default=None)

    def _next(self, one: Paper, *, forward: bool) -> Paper | None:
        near = self._out if forward else self._into
        names = {one.symbol, one.isin} | {c.new if forward else c.old
                                          for c in near.get(one.symbol, ())}  # fmt: skip
        others = {p for n in names for p in self._by.get(n, ()) if p.id != one.id}
        if forward:
            found = [p for p in others if p.first > one.last and self._same(one, p)]
            return min(found, key=lambda p: p.first, default=None)
        found = [p for p in others if p.last < one.first and self._same(p, one)]
        return max(found, key=lambda p: p.last, default=None)

    def _same(self, old: Paper, new: Paper) -> bool:
        if old.isin == new.isin:
            return True
        if old.symbol == new.symbol:
            return old.isin[:ISSUER] == new.isin[:ISSUER] or self._neighbours(old.last, new.first)
        return any(
            c.new == new.symbol and old.last <= c.day + SETTLES and new.first >= c.day - SETTLES
            and (old.isin[:ISSUER] == new.isin[:ISSUER] or self._neighbours(old.last, new.first))
            for c in self._out.get(old.symbol, ())
        )  # fmt: skip

    def _neighbours(self, a: date, b: date) -> bool:
        """Traded on one day and again on the very next one."""
        between = bisect_left(self._days, b) - bisect_right(self._days, a)
        return between == 0 and b - a <= NEXT_DAY

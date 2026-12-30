"""The figures of a file that a number most likely means, for a person to compare."""

from __future__ import annotations

from bisect import bisect_left
from decimal import Decimal

from finbuzz.files import finance_words as words
from finbuzz.files.finance_words import Period
from finbuzz.harness.proof_known import Known, Shelf

MOST = 3
_LOOK = 200
"""Figures of one measure that are compared. A report has fewer."""


class Closest:
    def __init__(self, shelf: Shelf) -> None:
        self._shelf = shelf
        self._by_measure: dict[str, list[Known]] = {}
        for k in shelf.known:
            self._by_measure.setdefault(shelf.name_of(k), []).append(k)
        self._sorted: dict[tuple[bool, str], list[tuple[Decimal, int]]] = {}
        for i, k in enumerate(shelf.known):
            for way in ("full", "value"):
                size = abs(getattr(k, way))
                self._sorted.setdefault((k.kind == "%", way), []).append((size, i))
        for found in self._sorted.values():
            found.sort()

    def find(
        self, value: Decimal, percent: bool, metric: str, when: Period | None
    ) -> tuple[Known, ...]:
        """First the same measure in the same period, then the same value, then what is near."""
        value = abs(value)
        names = (metric, *words.WIDER.get(metric, ())) if metric else ()
        pool = [k for name in names for k in self._by_measure.get(name, [])[:_LOOK]]
        pool += [self._shelf.known[i] for way in ("full", "value") for i in self._near(
            value, self._sorted.get((percent, way), []))]  # fmt: skip

        def far(k: Known) -> tuple[int, Decimal]:
            same = self._shelf.name_of(k) in names
            then = when is not None and self._shelf.same_period(k, when, metric)
            equal = (k.kind == "%") == percent and value in (abs(k.full), abs(k.value))
            points = 4 * (same and then) + 3 * equal + 2 * same + then
            return -points, abs(value - abs(k.full))

        distinct = {
            (k.company, k.metric, k.versus, k.period, k.basis, k.value, k.unit): k for k in pool
        }
        return tuple(sorted(distinct.values(), key=far)[:MOST])

    @staticmethod
    def _near(value: Decimal, found: list[tuple[Decimal, int]]) -> list[int]:
        at = bisect_left(found, (value, -1))
        return [i for _, i in found[max(0, at - MOST) : at + MOST]]

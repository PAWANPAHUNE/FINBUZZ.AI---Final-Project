"""One saved figure, and the one rule that settles which of several figures answers.

The checker and the look-up both use it, so they can never disagree.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from pydantic import BaseModel, ConfigDict

from finbuzz.files import finance_words as words
from finbuzz.files import units
from finbuzz.files.finance_words import Period, period

PERCENT = ("%", "percent")
NO_FIGURE = "there is no saved figure for this"
WHICH_BASIS = "the text does not say consolidated or standalone"
_DISAGREE = "the documents do not agree"


class Known(BaseModel):
    """One figure that was saved or read from a document, with everything it needs to be right."""

    model_config = ConfigDict(frozen=True)

    company: str
    also: tuple[str, ...] = ()
    """Other names of the company, such as its symbol."""
    metric: str
    called: str = ""
    """What the document itself calls it, such as "Revenue from operations" for revenue."""
    period: str
    unit: str = ""
    """crore, lakh, million, billion, %, x, per share or nothing."""
    currency: str = ""
    value: Decimal
    basis: str = ""
    """consolidated or standalone, when the document says so."""
    versus: str = ""
    """For growth: compared with the same time a "year" before or with the "quarter" before."""
    open: str = ""
    """Why the document leaves this figure unsettled. Such a figure proves nothing."""
    document: str
    place: str
    """The page or the cell."""
    formula: str = ""
    """Name and version of the formula, for a figure that was worked out."""

    @property
    def kind(self) -> str:
        if self.unit in PERCENT:
            return "%"
        return self.unit if self.unit in ("x", "per share") else "amount"

    @property
    def full(self) -> Decimal:
        """In single rupees or dollars."""
        return self.value * units.TIMES.get(self.unit, 1)

    @property
    def step(self) -> Decimal:
        """How finely the document shows it."""
        places = min(0, int(self.value.as_tuple().exponent))
        return Decimal(1).scaleb(places) * units.TIMES.get(self.unit, 1)


@dataclass(frozen=True)
class Shelf:
    """The saved figures, ready to be searched."""

    known: tuple[Known, ...]
    names: dict[str, str]
    year_ends: int

    @classmethod
    def of(cls, known: Iterable[Known], year_ends: int) -> Shelf:
        known = tuple(known)
        names = {}
        for k in known:
            for name in (k.company, words.short_name(k.company), *k.also):
                names[name] = k.company
        return cls(known, names, year_ends)

    @cached_property
    def labels(self) -> frozenset[str]:
        """Names that only this document uses for its measures."""
        names = {k.metric.lower() for k in self.known}
        return frozenset(n for n in names if n not in words.MEASURES and words.measure(n) == n)

    @cached_property
    def _by_measure(self) -> dict[tuple[str, str], list[Known]]:
        found: dict[tuple[str, str], list[Known]] = {}
        for k in self.known:
            found.setdefault((k.company, self.name_of(k)), []).append(k)
        return found

    @cached_property
    def _names(self) -> dict[str, str]:
        return {metric: words.measure(metric) for metric in {k.metric for k in self.known}}

    def name_of(self, k: Known) -> str:
        """The one name for its measure."""
        return self._names[k.metric]

    def pick(self, company: str, metric: str) -> list[Known]:
        """The figures of a measure, or of the names that stand in for it when it is not there."""
        wanted = self._by_measure.get((company, metric))
        others = words.WIDER.get(metric, ())
        return wanted or [k for name in others for k in self._by_measure.get((company, name), [])]

    def same_period(self, k: Known, asked: Period, metric: str) -> bool:
        own = period(k.period, self.year_ends)
        if own is None:
            return k.period.strip().lower() == str(asked).lower()
        if own == asked:
            return True
        ends = own.last_day(self.year_ends), asked.last_day(self.year_ends)
        return metric in words.STOCKS and None not in ends and ends[0] == ends[1]


def settle(found: list[Known], basis: str = "") -> Known | str:
    """The one figure they all stand for, or in fixed words why there is none.

    One figure that fits is not enough: the others must say the same.
    """
    if basis:
        found = [k for k in found if k.basis == basis]
        if not found:
            return f"there is no saved {basis} figure for this"
    if not found:
        return NO_FIGURE
    settled = [k for k in found if not k.open]
    if not settled:
        return found[0].open
    best = min(settled, key=lambda k: k.step)
    for k in settled:
        if not _same(k, best):
            return WHICH_BASIS if len({x.basis for x in settled}) > 1 else _DISAGREE
    # What could not be settled may be the very figure that says otherwise.
    for k in found:
        if k.open and k.value not in {x.value for x in settled}:
            return k.open
    return best


def _same(a: Known, b: Known) -> bool:
    if (a.kind, a.currency) != (b.kind, b.currency) or a.versus != b.versus:
        return False
    if words.measure(a.metric) != words.measure(b.metric) and a.value != b.value:
        return False
    return abs(a.full - b.full) * 2 <= (max(a.step, b.step) if a.full != b.full else 0)

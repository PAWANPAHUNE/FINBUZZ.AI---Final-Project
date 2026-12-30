"""What an adapter hands back: plain rows, without source or rights. Those are added by others."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import Annotated, NamedTuple

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from finbuzz.data.contracts import Bar, Contract, Kind, Market, Slot


class Problem(Exception):
    """A source did not give what was asked. `reason` is shown to the user.

    `rest`: seconds this source should be left alone. `counts`: something is wrong with the source,
    not only with this question.
    """

    def __init__(self, code: str, reason: str, *, rest: float = 0, counts: bool = False) -> None:
        super().__init__(reason)
        self.code, self.reason, self.rest, self.counts = code, reason, rest, counts


def not_there(reason: str) -> Problem:
    return Problem("not_found", reason)


def broken(reason: str) -> Problem:
    """The reply has another shape than agreed. Nothing of it is used until someone looks."""
    return Problem("contract_broken", reason, rest=6 * 3600, counts=True)


MOST_BAD = 0.05


def bar(day: date, *values: object) -> Bar | None:
    """Open, high, low, close, volume. None when a day has no real price, such as zero. Below zero
    was real once, for oil; it is left out too, and the day is then named as missing."""
    names = ("open", "high", "low", "close", "volume")
    try:
        made = Bar(day=day, **dict(zip(names, map(float, values), strict=True)))
    except ValidationError:
        return None
    return made if min(made.open, made.high, made.low, made.close) > 0 else None


def without_bad(rows: Iterable[object | None]) -> list:
    """A few bad days are left out and are then missing days. Many mean a changed format."""
    rows = list(rows)
    good = [r for r in rows if r is not None]
    if len(rows) - len(good) > max(1, MOST_BAD * len(rows)):
        raise broken("many of its prices are zero, negative or no number")
    return good


class Ask(NamedTuple):
    source: str
    dataset: str
    market: str = ""
    key: str = ""
    start: date | None = None
    end: date | None = None
    isin: str = ""
    name: str = ""
    """The company's official name, if we know it."""


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


def _cut(most: int) -> BeforeValidator:
    return BeforeValidator(lambda v: v[:most] if isinstance(v, str) else v)


Symbol = Annotated[str, Field(min_length=1, max_length=80)]
"""Part of an index of the database, so a longer one is refused and not cut."""
Title = Annotated[str, _cut(500)]


class InstrumentRow(_Row):
    symbol: Symbol
    market: Market
    kind: Kind
    name: Title
    isin: Annotated[str, Field(max_length=20)] = ""
    sector: Title = ""
    industry: Title = ""
    currency: str = "INR"
    lot_size: int = 1
    listed_on: date | None = None
    delisted_on: date | None = None


class PriceRow(_Row):
    market: str
    symbol: Symbol
    bar: Bar


class PaperRow(_Row):
    """One share on one day in the exchange's own file, with what it was called and its ISIN."""

    symbol: Symbol
    isin: Annotated[str, Field(pattern=r"^IN[A-Z0-9]{10}$")]
    kind: Kind = "share"
    bar: Bar
    value: float
    """What was traded, in rupees."""


class SlotRow(_Row):
    market: str
    symbol: Symbol
    slot: Slot


class ActionRow(_Row):
    market: str
    symbol: Symbol
    kind: str
    ex_day: date
    value: Annotated[float, Field(gt=0)]


class FigureRow(_Row):
    market: str
    subject: Symbol
    """The company's symbol, or the name of an economic series."""
    name: Annotated[str, Field(max_length=100)]
    period: str
    period_end: date
    value: float
    unit: str
    known_on: date
    guessed: bool = False


class MemberRow(_Row):
    index: Symbol
    symbol: Symbol
    since: date
    until: date | None = None
    known_to: date
    """The last day this list speaks about."""


class NewsRow(_Row):
    id: Annotated[str, Field(max_length=500)]
    title: Title
    text: Annotated[str, _cut(5000)] = ""
    link: Annotated[str, Field(max_length=2000)]
    published_at: datetime
    symbols: tuple[str, ...] = ()
    kind: str = "news"
    timed: bool = True
    """False: only the day is known, and `published_at` is its last moment."""
    publisher: Title = ""


class EventRow(_Row):
    market: str
    kind: str
    day: date
    title: Title
    symbol: Annotated[str, Field(max_length=80)] = ""
    detail: Annotated[str, _cut(5000)] = ""
    known_on: date | None = None


class ContractRow(_Row):
    symbol: Symbol
    day: date
    spot: float | None = None
    contract: Contract


class DayRow(_Row):
    market: str
    day: date
    open: bool
    title: Title


class Rename(_Row):
    old: Symbol
    new: Symbol
    day: date


class Found(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prices: list[PriceRow] = []
    papers: list[PaperRow] = []
    """The same prices once more, for the archive of old days."""
    as_given: bool = False
    """The source does not say whether its prices are corrected for splits."""
    slots: list[SlotRow] = []
    """All five-minute prices of a share at once: they take the place of the ones before."""
    actions: list[ActionRow] = []
    figures: list[FigureRow] = []
    instruments: list[InstrumentRow] = []
    members: list[MemberRow] = []
    renames: list[Rename] = []
    news: list[NewsRow] = []
    events: list[EventRow] = []
    contracts: list[ContractRow] = []
    days: list[DayRow] = []

    @property
    def rows(self) -> int:
        """The papers are the prices once more, so they count only where they came alone."""
        parts = {k: v for k, v in self.__dict__.items() if isinstance(v, list)}
        return sum(len(v) for k, v in parts.items() if k != "papers" or not self.prices)

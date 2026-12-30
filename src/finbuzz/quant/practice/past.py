"""The one door through which a replay sees the market: nothing in it knows more than its evening.

`Past` answers every question of `Data` as it could be answered on that evening. What has no answer
of that day, such as a search of the web, is refused. A method that `Data` gets later is not there
until somebody writes here what it may tell.

`Hidden` stands before a `Past` and takes the names and the dates away: shares are letters, prices
begin at 100, and every day lies some whole weeks away from the real one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, timedelta
from typing import NamedTuple, NoReturn

from finbuzz.core.contracts import SourceRef
from finbuzz.data.adjust import NEAR_DAYS, fell
from finbuzz.data.contracts import (
    Action,
    Bars,
    Chain,
    Data,
    DataGap,
    Instrument,
    Listed,
    Market,
    NewsItem,
    Rule,
)
from finbuzz.services.risk.common import INDEX

NEAR = timedelta(NEAR_DAYS)
LOOKS_BACK = timedelta(20)
SHARES_CHANGE = ("split", "bonus")
NO_RULE = "no_rule_for_day"
MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
WRITTEN_DAY = re.compile(rf"\b([0-2]?\d|3[01]) ({MONTHS}) (\d{{4}})\b")
OF_TODAY = re.compile(r"\bnow\b|\btoday\b")
NOTHING_THERE = ("no_prices", "not_found")
NOT_THEN = "this shows what is known today, so a replay does not use it"
BEGINS_AT = 100
"""Every share of a hidden replay costs so much on its first evening."""


class Past:
    def __init__(self, data: Data, day: date) -> None:
        self._data, self.day = data, day

    def _until(self, day: date | None) -> date:
        return min(day or self.day, self.day)

    def _tells_more(self, text: str) -> bool:
        """Whether a sentence speaks of a later day, or of how things are now."""
        mine = (self.day.year, self.day.month, self.day.day)
        days = [(int(y), 1 + MONTHS.split("|").index(m), int(d))
                for d, m, y in WRITTEN_DAY.findall(text)]  # fmt: skip
        return bool(OF_TODAY.search(text)) or any(d > mine for d in days)

    def _notes(self, notes: Iterable[str]) -> tuple[str, ...]:
        return tuple(n for n in notes if not self._tells_more(n))

    def _gap(self, gap: DataGap) -> DataGap:
        if not self._tells_more(gap.reason):
            return gap
        return DataGap(gap.reason_code, "there is nothing of it up to that evening", gap.status)

    # Names

    def find(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._there(self._data.find(text, market), text, "not_found")

    def find_here(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._there(self._data.find_here(text, market), text, "not_here")

    def _there(self, held: Iterable[Instrument], text: str, code: str) -> list[Instrument]:
        found = [self._then(i) for i in held if not self._comes_later(i)]
        if not found:
            raise DataGap(code, f"nothing is called {text}")
        return found

    def _comes_later(self, held: Instrument) -> bool:
        return held.listed_on is not None and held.listed_on > self.day

    def known(self, symbols: list[str], *, market: Market = "IN") -> set[str]:
        """Asked before a symbol may go out. It goes to nobody here either."""
        found = set()
        for symbol in self._data.known(symbols, market=market):
            try:
                held = self._data.find_here(symbol, market)
            except DataGap:
                held = []
            if not any(i.symbol == symbol and self._comes_later(i) for i in held):
                found.add(symbol)
        return found

    def instrument(self, symbol: str, market: Market = "IN") -> Instrument:
        found = self._data.instrument(symbol, market)
        # A list may name the day of a later listing for a share that traded before.
        if found.listed_on and found.listed_on > self.day and not self._traded(symbol, market):
            raise DataGap("not_found", f"{symbol} is not known in {market}")
        return self._then(found)

    def _traded(self, symbol: str, market: Market) -> bool:
        found, _ = self.many_bars([symbol], self.day - LOOKS_BACK, market=market)
        return bool(found)

    def _then(self, held: Instrument) -> Instrument:
        gone = held.delisted_on
        return held if gone is None or gone <= self.day else held.model_copy(
            update={"delisted_on": None})  # fmt: skip

    def members(self, index: str, on: date | None = None) -> list[Instrument]:
        try:
            return [self._then(i) for i in self._data.members(index, self._until(on))]
        except DataGap as gap:
            raise self._gap(gap) from None

    # Prices

    def bars(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> Bars:  # fmt: skip
        found, gaps = self.many_bars(
            [symbol], start, end, market=market, adjusted=adjusted, known_on=known_on
        )
        for gap in gaps.values():
            raise gap
        return found[symbol]

    def many_bars(
        self, symbols: list[str], start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:  # fmt: skip
        last = self._until(end)
        if start > last:
            gap = DataGap("no_prices", f"there are no prices from {start:%d %b %Y} on")
            return {}, dict.fromkeys(symbols, gap)
        found, gaps = self._data.many_bars(
            symbols, start, last, market=market, adjusted=adjusted, known_on=self._until(known_on)
        )
        return (
            {s: b.model_copy(update={"rows": tuple(r for r in b.rows if r.day <= last),
                                     "notes": self._notes(b.notes)}) for s, b in found.items()},
            {s: self._no_price(s, g) for s, g in gaps.items()},
        )  # fmt: skip

    def _no_price(self, symbol: str, gap: DataGap) -> DataGap:
        """A share that comes to the market later must not be told from one that never will."""
        if gap.reason_code in NOTHING_THERE:
            return DataGap("no_prices", f"there are no prices of {symbol} up to that evening")
        return self._gap(gap)

    def by_source(self, *_: object, **__: object) -> NoReturn:
        raise DataGap("not_in_replay", NOT_THEN)

    # They reach back some weeks from today, and a day in them is told while it still runs.
    minutes = by_source

    def actions(
        self, symbol: str, *, market: Market = "IN", known_on: date | None = None
    ) -> Listed:
        """Also a split that its source names some days later, once the prices show it: whoever
        held the share that evening saw it in the account."""
        seen, made = self._until(known_on), []
        try:
            held = self._data.actions(symbol, market=market, known_on=seen + NEAR)
        except DataGap as gap:
            raise self._gap(gap) from None
        for one in held:
            if one.ex_day > seen:
                day = self._shown(symbol, market, one, seen)
                if day is None:
                    continue
                one = one.model_copy(update={"ex_day": day})
            made.append(one.model_copy(update={"note": ""}) if self._tells_more(one.note) else one)
        return Listed(sorted(made, key=lambda a: a.ex_day),
                      self._notes(getattr(held, "notes", ())),
                      source=getattr(held, "source", None))  # fmt: skip

    def _shown(self, symbol: str, market: Market, one: Action, seen: date) -> date | None:
        if one.kind not in SHARES_CHANGE:
            return None
        found, _ = self.many_bars([symbol], seen - LOOKS_BACK, seen, market=market, adjusted=False)
        if symbol not in found:
            return None
        rows = list(found[symbol].rows)
        days = [r.day for r in rows if one.ex_day - r.day <= NEAR and fell(rows, r.day, one.value)]
        return days[0] if len(days) == 1 else None

    # Figures, news and dates

    def figures(
        self, symbol: str, names: list[str] | None = None, *, market: Market = "IN",
        known_on: date | None = None,
    ) -> list:  # fmt: skip
        return self._data.figures(symbol, names, market=market, known_on=self._until(known_on))

    def series(self, name: str, *, known_on: date | None = None) -> Listed:
        found = self._data.series(name, known_on=self._until(known_on))
        return Listed(found, self._notes(getattr(found, "notes", ())))

    def nav(
        self, scheme: str, start: date, end: date | None = None, *, known_on: date | None = None
    ) -> Bars:
        found = self._data.nav(scheme, start, self._until(end), known_on=self._until(known_on))
        return found.model_copy(update={"notes": self._notes(found.notes)})

    def news(
        self, symbols: list[str] | None = None, *, days: int = 7, known_on: date | None = None
    ) -> list[NewsItem]:
        return self._data.news(symbols, days=days, known_on=self._until(known_on))

    def events(
        self, start: date, end: date, *, symbols: list[str] | None = None, market: Market = "IN",
        known_on: date | None = None, as_far: bool = False,
    ) -> Listed:  # fmt: skip
        found = self._data.events(start, end, symbols=symbols, market=market,
                                  known_on=self._until(known_on), as_far=as_far)  # fmt: skip
        return Listed(found, self._notes(getattr(found, "notes", ())))

    def chain(self, symbol: str, day: date | None = None, *, known_on: date | None = None) -> Chain:
        return self._data.chain(symbol, day and self._until(day), known_on=self._until(known_on))

    def search(self, *_: object, **__: object) -> NoReturn:
        raise DataGap("not_in_replay", NOT_THEN)

    # Public before the day itself

    def trading_days(self, start: date, end: date, *, market: Market = "IN") -> Listed:
        """Holidays are named before the year begins, so the coming days are known."""
        found = self._data.trading_days(start, end, market=market)
        return Listed(found, self._notes(getattr(found, "notes", ())))

    def rule(self, name: str, on: date | None = None) -> Rule:
        """Without a day the rule of that evening, or today's where the rule book does not reach
        back so far. A law is no price: whoever asks for the rule of a named day gets it."""
        if on is not None:
            return self._data.rule(name, on)
        try:
            return self._data.rule(name, self.day)
        except DataGap as gap:
            if gap.reason_code != NO_RULE:
                raise
        return self._data.rule(name)


class Share(NamedTuple):
    """One share of a hidden replay."""

    symbol: str
    name: str
    factor: float
    """What its real prices are multiplied with."""


class Hidden:
    """Speaks in made-up days and letters only, also when something goes wrong."""

    def __init__(self, past: Past, shift: timedelta, shares: Mapping[str, Share]) -> None:
        self._past, self._shift, self._shares = past, shift, shares
        self.day = past.day + shift

    def _real(self, symbol: str) -> Share:
        if symbol not in self._shares:
            names = ", ".join(self.letters)
            raise DataGap("not_found", f"{symbol} is not in this replay. Its shares are {names}")
        return self._shares[symbol]

    def known(self, symbols: list[str], *, market: Market = "IN") -> set[str]:
        return {s for s in symbols if s in self._shares}

    @property
    def letters(self) -> list[str]:
        return [s for s in self._shares if s not in INDEX.values()]

    @contextmanager
    def _silent(self, about: str) -> Iterator[None]:
        """A refusal of the real data may name the share or the day, so only its code is told."""
        try:
            yield
        except DataGap as gap:
            raise DataGap(gap.reason_code, f"nobody can say {about}", gap.status) from None

    @staticmethod
    def _source(held: SourceRef) -> SourceRef:
        """Its rights and where it comes from, and not what it is about."""
        return held.model_copy(update={"dataset": "prices of a hidden replay", "hash": ""})

    def instrument(self, symbol: str, market: Market = "IN") -> Instrument:
        share = self._real(symbol)
        with self._silent(f"what {symbol} is"):
            real = self._past.instrument(share.symbol, market)
        is_index = symbol in INDEX.values()
        return Instrument(
            symbol=symbol, market=market, kind=real.kind, currency=real.currency,
            name="The index" if is_index else f"Share {symbol}", source=self._source(real.source),
        )  # fmt: skip

    def members(self, index: str, on: date | None = None) -> list[Instrument]:
        """The shares of the replay, which were in its index on the first evening."""
        return [self.instrument(s) for s in self.letters]

    def bars(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> Bars:  # fmt: skip
        found, gaps = self.many_bars(
            [symbol], start, end, market=market, adjusted=adjusted, known_on=known_on
        )
        for gap in gaps.values():
            raise gap
        return found[symbol]

    def many_bars(
        self, symbols: list[str], start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:  # fmt: skip
        names, gaps = {}, {}
        for symbol in symbols:
            try:
                names[symbol] = self._real(symbol)
            except DataGap as gap:
                gaps[symbol] = gap
        found, missing = self._past.many_bars(
            [n.symbol for n in names.values()], start - self._shift, end and end - self._shift,
            market=market, adjusted=adjusted, known_on=known_on and known_on - self._shift,
        )  # fmt: skip
        made = {}
        for letter, share in names.items():
            if share.symbol in found:
                made[letter] = self._shown(letter, share, found[share.symbol])
            else:
                code = missing[share.symbol].reason_code
                gaps[letter] = DataGap(code, f"there are no prices of {letter} for those days")
        return made, gaps

    def _shown(self, letter: str, share: Share, held: Bars) -> Bars:
        by = share.factor
        rows = tuple(
            r.model_copy(update={
                "day": r.day + self._shift, "open": r.open * by, "high": r.high * by,
                "low": r.low * by, "close": r.close * by, "volume": r.volume / by,
            }) for r in held.rows
        )  # fmt: skip
        return held.model_copy(update={
            "symbol": letter, "rows": rows, "notes": (), "source": self._source(held.source),
        })  # fmt: skip

    def actions(
        self, symbol: str, *, market: Market = "IN", known_on: date | None = None
    ) -> Listed:
        share = self._real(symbol)
        with self._silent(f"which splits {symbol} had"):
            held = self._past.actions(share.symbol, market=market,
                                      known_on=known_on and known_on - self._shift)  # fmt: skip
        return Listed(
            a.model_copy(update={
                "ex_day": a.ex_day + self._shift, "note": "", "source": self._source(a.source),
                "value": a.value if a.kind in SHARES_CHANGE else a.value * share.factor,
            }) for a in held
        )  # fmt: skip

    def trading_days(self, start: date, end: date, *, market: Market = "IN") -> Listed:
        with self._silent("on which of those days the market was open"):
            found = self._past.trading_days(start - self._shift, end - self._shift, market=market)
        return Listed(d + self._shift for d in found)

    def rule(self, name: str, on: date | None = None) -> Rule:
        with self._silent("which rule was in force then"):
            held = self._past.rule(name, on and on - self._shift)
        return held.model_copy(update={
            "start": held.start and held.start + self._shift,
            "end": held.end and held.end + self._shift, "note": "",
        })  # fmt: skip

    def _refuse(self, *_: object, **__: object) -> NoReturn:
        raise DataGap("hidden", "that would tell which share or which time this is")

    find = find_here = minutes = by_source = figures = series = nav = news = events = chain = (
        search
    ) = _refuse

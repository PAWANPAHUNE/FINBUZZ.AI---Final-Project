"""From sold lots to settled years. Losses go from each year to the next."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from fractions import Fraction

from finbuzz.data.contracts import DataGap
from finbuzz.finance import tax
from finbuzz.finance.lots import VALUED, Book, Event, Lot, Sold
from finbuzz.finance.tax import Asset, Gain, Loss, NotCovered, Settled
from finbuzz.services.tax import doubts
from finbuzz.services.tax.doubts import Answers
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.trades import Security

BEFORE_RECORD = 3
"""Months before the record date of a bonus in which a purchase counts as made for it."""
DIVIDEND = "dividend"
NEAR_THE_END = timedelta(90)
"""A gold bond comes into the account some days after its issue."""


@dataclass(frozen=True)
class Taxed:
    """One sold lot and how it is taxed."""

    piece: Sold
    gain: Gain
    note: str = ""


@dataclass
class Year:
    start: int
    taxed: list[Taxed] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)
    """What has no answer, by its name, and why."""
    deemed: Fraction = Fraction(0)
    """Buybacks that the law counts as dividends."""
    ignored: Fraction = Fraction(0)
    """Losses that do not count because of a bonus."""
    settled: Settled | None = None
    other: Settled | None = None
    """With the other order of losses."""

    @property
    def fixed(self) -> Fraction:
        """The tax at rates that are the same for everyone."""
        return _fixed(self.settled)


def _fixed(settled: Settled) -> Fraction:
    return sum((x.left * x.rate / 100 for x in settled.lines if x.rate is not None), Fraction(0))


@dataclass(frozen=True)
class Facts:
    book: Book
    kinds: dict[str, Security]
    unclear: dict[str, str]
    bonuses: tuple[Event, ...]
    kept: dict[tuple[str, date], bool | None]
    """Gold bonds paid back: whether at their end, as far as somebody said."""
    on_exchange: frozenset[str]
    """Shares that the data knows, or that a broker sold."""
    old: tuple[Loss, ...]
    """Losses from the person's own returns."""
    filed: bool | None


@dataclass(frozen=True)
class Sum:
    """Works out every year up to `last`. Asks `answers` for what nobody told."""

    facts: Facts
    law: Law
    look_up: Callable[[str], Fraction]
    last: int
    top_rate: Fraction | None

    def __call__(self, answers: Answers) -> dict[int, Year]:
        years: dict[int, Year] = {self.last: Year(self.last)}
        bonus = _BonusLosses(self.facts, self.law, answers)
        for piece in self.facts.book.sold:
            start = tax.year_of(piece.sold_on)
            if start <= self.last:
                self._tax(years.setdefault(start, Year(start)), piece, answers, bonus)
        for missing in self.facts.book.unexplained:
            if (start := tax.year_of(missing.day)) <= self.last:
                years.setdefault(start, Year(start)).refused[missing.symbol] = (
                    self.facts.unclear.get(missing.symbol)
                    or f"more was sold on {missing.day:%d %b %Y} than your purchases explain. Add "
                    "the older purchases"
                )
        self._settle(years, answers)
        return dict(sorted(years.items()))

    def _tax(self, year: Year, piece: Sold, answers: Answers, bonus: _BonusLosses) -> None:
        symbol, known = piece.symbol, self.facts.kinds.get(piece.symbol)
        if symbol in self.facts.unclear:
            year.refused[symbol] = self.facts.unclear[symbol]
            return
        if known is None:
            year.refused[symbol] = "nothing says whether it is a share, a fund or something else"
            return
        try:
            asset = self._asset(piece, known, answers)
            whole = asset == "gold_bond" and self._whole_life(piece, known, answers)
            if piece.way == "buyback":
                piece = _bought_back(year, piece, self.law)
            made = tax.gain(asset, piece, self.law, value_2018=self._value_2018(piece, known),
                            whole_life=whole)  # fmt: skip
        except NotCovered as problem:
            year.refused[symbol] = str(problem)
            return
        except DataGap as gap:
            year.refused[symbol] = gap.reason
            return
        early = asset == "gold_bond" and piece.way == "redeemed" and not made.free
        year.taxed.append(bonus.look_at(year, Taxed(piece, made, "bond_early" if early else "")))

    def _asset(self, piece: Sold, known: Security, answers: Answers) -> Asset:
        if known.kind == "fund":
            return answers(doubts.sort_of_fund(piece.symbol))  # type: ignore[return-value]
        if known.kind != "share":
            return known.kind
        listed = known.listed
        if listed is None and piece.symbol in self.facts.on_exchange:
            listed = True
        if listed is None:
            doubt = doubts.listed(piece.symbol)
            if piece.sold_on < tax.CHANGED:
                # What is not listed is not covered for that time, so there is nothing to compare.
                raise NotCovered(f"nobody said whether it is listed: {doubt.ask}")
            listed = answers(doubt) == "yes"
        return "share" if listed else "unlisted_share"

    def _whole_life(self, piece: Sold, known: Security, answers: Answers) -> bool:
        """Bought at issue and kept to the end. Who held a bond for its eight years did both; who
        held it for less did not. Only some days before the eight years are up can it be either."""
        if piece.way != "redeemed" or tax.free_for_everyone(piece.sold_on, self.law):
            return False
        told = known.bought_at_issue, self.facts.kept.get((piece.symbol, piece.sold_on))
        if False in told:
            return False
        years = int(self.law("sgb.years", piece.sold_on))  # type: ignore[call-overload]
        due = tax.years_after(piece.held_from, years)
        if piece.sold_on >= due:
            return True
        near = piece.sold_on >= due - NEAR_THE_END
        if None not in told:
            if near:
                return True
            held = (piece.sold_on - piece.held_from).days / 365.25
            raise NotCovered(
                "you say it was bought at issue and kept to its end, but between the two days lie "
                f"only {held:.1f} years and not {years}. Check the day of the purchase"
            )
        return near and answers(doubts.whole_life(piece.symbol)) == "yes"

    def _value_2018(self, piece: Sold, known: Security) -> Fraction | None:
        if piece.held_from > VALUED or known.kind not in (*tax.EQUITY, "fund"):
            return None
        if known.value_2018 is not None:
            return Fraction(known.value_2018)
        if known.kind != "share":
            return None
        try:
            return self.look_up(piece.symbol)
        except DataGap:
            return None

    def _settle(self, years: dict[int, Year], answers: Answers) -> None:
        """Year after year. A loss counts from the year after its own and never before."""
        carried: list[Loss] = []
        for start in sorted(years):
            year, before = years[start], max((y for y in years if y < start), default=0)
            told = [o for o in self.facts.old if before <= o.year < start]
            old, gains = [*carried, *told], [t.gain for t in year.taxed]
            year.settled = tax.settle(gains, old, start, self.law, top_rate=self.top_rate)
            year.other = tax.settle(
                gains, old, start, self.law, top_rate=self.top_rate, any_gain=True
            )
            carried = list(year.settled.carried)
            fresh = start < self.last and any(o.year == start for o in carried)
            if fresh and not self._stands(start, answers):
                carried = [o for o in carried if o.year != start]

    def _stands(self, start: int, answers: Answers) -> bool:
        """The loss of the trades of a year. The one from your return is the whole of it, and
        without a return in time there is none."""
        if any(o.year == start for o in self.facts.old):
            return False
        if self.facts.filed is not None:
            return self.facts.filed
        return answers(doubts.FILED) == "yes"


def cost(years: dict[int, Year]) -> tuple:
    """What makes one result dearer than another: more tax, then less loss to carry forward."""
    year = years[max(years)]
    left = sum((o.amount for o in year.settled.carried), Fraction(0))
    owed = year.settled.tax if year.settled.tax is not None else year.fixed
    return -len(year.refused), owed + 0, year.settled.like_income, year.deemed, -left


def _bought_back(year: Year, piece: Sold, law: Law) -> Sold:
    """For some time the whole payment was a dividend, and the cost of the shares a loss."""
    if law("tax.buyback", piece.sold_on) != DIVIDEND:
        return piece
    year.deemed += piece.proceeds
    return replace(piece, proceeds=Fraction(0))


@dataclass
class _Waiting:
    """A loss that became the cost of the bonus shares held on the evening of that day."""

    day: date
    left: Fraction
    each: Fraction

    def take(self, shares: Fraction) -> Fraction:
        used = min(self.left, self.each * shares)
        self.left -= used
        return used


@dataclass
class _BonusLosses:
    """Bought shortly before a bonus, sold at a loss soon after, and the bonus still held: the loss
    does not count and becomes the cost of the bonus shares."""

    facts: Facts
    law: Law
    answers: Answers
    waiting: dict[tuple[str, date], list[_Waiting]] = field(default_factory=dict)
    """By the bonus."""

    def look_at(self, year: Year, one: Taxed) -> Taxed:
        one = self._with_cost(one)
        piece, made = one.piece, one.gain
        event = self._for_a_bonus(piece) if made.amount < 0 else None
        if event is None or not self._applies(piece, made.asset):
            return one
        year.ignored -= made.amount
        key = piece.symbol, event.allotted or event.day
        each = -made.amount / self._bonus_held(piece, key[1])
        self.waiting.setdefault(key, []).append(_Waiting(piece.sold_on, -made.amount, each))
        return replace(one, gain=replace(made, amount=Fraction(0)), note="bonus_loss")

    def _with_cost(self, one: Taxed) -> Taxed:
        piece, made, used = one.piece, one.gain, Fraction(0)
        if piece.came != "bonus":
            return one
        for loss in self.waiting.get((piece.symbol, piece.held_from), []):
            if loss.day < piece.sold_on:
                used += loss.take(piece.quantity)
        return replace(one, gain=replace(made, amount=made.amount - used, cost=made.cost + used))

    def _applies(self, piece: Sold, asset: Asset) -> bool:
        unit = asset not in ("share", "unlisted_share", "trust")
        try:
            self.law(f"tax.bonus_stripping.{'units' if unit else 'shares'}", piece.sold_on)
        except DataGap:
            return self._perhaps(piece)
        return True

    def _perhaps(self, piece: Sold) -> bool:
        try:
            self.law("tax.bonus_stripping.shares_perhaps", piece.sold_on)
        except DataGap:
            return False
        return self.answers(doubts.bonus_rule(piece.symbol)) == "lost"

    def _bonus_held(self, piece: Sold, came: date) -> Fraction:
        """Bonus shares that were still there on the evening of this sale."""
        book = self.facts.book
        lots = [x.quantity for x in book.held
                if (x.symbol, x.came, x.held_from) == (piece.symbol, "bonus", came)]  # fmt: skip
        lots += [x.quantity for x in book.sold if x.sold_on > piece.sold_on
                 and (x.symbol, x.came, x.held_from) == (piece.symbol, "bonus", came)]  # fmt: skip
        return sum(lots, Fraction(0))

    def _for_a_bonus(self, piece: Sold) -> Event | None:
        for event in self.facts.bonuses:
            if event.symbol != piece.symbol or piece.came == "bonus":
                continue
            near = not tax.held_longer(piece.held_from, event.day, BEFORE_RECORD)
            soon = event.day <= piece.sold_on and not tax.held_longer(event.day, piece.sold_on, 9)
            if not (piece.held_from < event.day and near and soon):
                continue
            if self._bonus_held(piece, event.allotted or event.day):
                return event
        return None


def soon_long(lots: Iterable[Lot], kinds: dict[str, Security], day: date) -> list[Lot]:
    """Shares and equity funds that will have been held long before this year ends."""
    end = tax.last_day(tax.year_of(day))
    return [
        lot for lot in lots
        if (known := kinds.get(lot.symbol)) and known.kind in tax.EQUITY
        and not tax.held_longer(lot.held_from, day, 12)
        and tax.held_longer(lot.held_from, end, 12)
    ]  # fmt: skip

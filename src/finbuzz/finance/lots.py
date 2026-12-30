"""What was sold, lot by lot: first in, first out in each demat account.

Two days belong to a lot. `entered` is its place in the queue of the account; `held_from` is the
day from which the law counts how long it was held. They differ for shares moved from another
account and for shares that came out of a merger or demerger (Income Tax Department, circular 768
of 1998; section 2(101), 72, 73 and 90 of the Income-tax Act, 2025).

Quantities and money are exact fractions, so 1 for 3 on 9 shares is 3 and not 2.9999.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from typing import Literal

ZERO, ONE = Fraction(0), Fraction(1)
VALUED = date(2018, 1, 31)
"""Gains up to this day stay free of tax for shares bought before."""
Kind = Literal["buy", "sell", "bonus", "split", "rights", "merger", "demerger", "move", "repay"]
Came = Literal["bought", "bonus", "rights", "merger", "demerger"]
Way = Literal["", "buyback", "redeemed"]
NEEDS: dict[str, tuple[str, ...]] = {
    "buy": ("quantity",), "sell": ("quantity",), "rights": ("quantity",), "move": ("quantity",
    "to_account"), "bonus": ("ratio",), "split": ("ratio",), "merger": ("ratio", "new_symbol"),
    "demerger": ("ratio", "new_symbol", "cost_percent"), "repay": ("price",),
}  # fmt: skip


@dataclass(frozen=True)
class Event:
    kind: Kind
    day: date
    """Of a trade its day; of a bonus, split, merger or demerger the ex-day."""
    symbol: str
    account: str = ""
    """For what a company does, empty means every account."""
    quantity: Fraction = ZERO
    price: Fraction = ZERO
    """For one share. For `repay` the money given back for one unit."""
    charges: Fraction = ZERO
    """Brokerage and fees of the whole order, without the transaction tax."""
    stt: Fraction = ZERO
    held_from: date | None = None
    """For a lot that was bought earlier than it came into this account."""
    ratio: Fraction | None = None
    """Split and merger: shares after for one before. Bonus and demerger: new shares for one."""
    new_symbol: str = ""
    cost_percent: Fraction | None = None
    """Demerger: the part of the cost that goes to the new company, as the company told."""
    allotted: date | None = None
    """The day the new shares came. Left out, the ex-day."""
    cash: Fraction | None = None
    """All money paid for a part of a share."""
    to_account: str = ""
    on_exchange: bool = True
    """False for fund units bought from the fund: no day trades."""
    way: Way = ""
    """A sale that is none on the exchange: to the company, or a gold bond to the RBI."""

    def __post_init__(self) -> None:
        if missing := [n for n in NEEDS[self.kind] if not getattr(self, n)]:
            raise ValueError(f"{self.kind} needs {' and '.join(missing)}")
        numbers = (self.quantity, self.price, self.charges, self.stt, self.ratio or ONE)
        if min(numbers) < 0 or not 0 <= (self.cost_percent or 0) <= 100:
            raise ValueError("no number of a trade may be below zero, nor a percent above 100")
        if (self.held_from or self.day) > self.day or (self.allotted or self.day) < self.day:
            raise ValueError("the days of this event are in the wrong order")


@dataclass(frozen=True)
class Lot:
    symbol: str
    account: str
    entered: date
    held_from: date
    quantity: Fraction
    cost: Fraction
    """Of the whole lot, with its charges."""
    stt: Fraction = ZERO
    came: Came = "bought"
    grown: Fraction | None = ONE
    """Shares now for one share on 31 January 2018. None: other shares by a merger since then."""

    def part(self, quantity: Fraction) -> Lot:
        share = quantity / self.quantity
        return replace(self, quantity=quantity, cost=self.cost * share, stt=self.stt * share)


@dataclass(frozen=True)
class Sold:
    """A part of a sale that comes from one lot."""

    symbol: str
    account: str
    sold_on: date
    held_from: date
    quantity: Fraction
    proceeds: Fraction
    expenses: Fraction
    cost: Fraction
    stt: Fraction
    """Paid at purchase and sale. It is no cost in the eyes of the law."""
    came: Came
    grown: Fraction | None
    way: Way = ""

    @property
    def gain(self) -> Fraction:
        return self.proceeds - self.expenses - self.cost


@dataclass(frozen=True)
class DayTrade:
    day: date
    symbol: str
    account: str
    quantity: Fraction
    gain: Fraction


@dataclass(frozen=True)
class Unexplained:
    """Sold, but no purchase was given for it."""

    day: date
    symbol: str
    account: str
    quantity: Fraction
    proceeds: Fraction


@dataclass(frozen=True)
class Book:
    sold: tuple[Sold, ...]
    held: tuple[Lot, ...]
    same_day: tuple[DayTrade, ...]
    unexplained: tuple[Unexplained, ...]
    open_points: tuple[str, ...]


@dataclass
class _Work:
    """Only `walk` sees this. The lists of lots are replaced, never changed."""

    lots: dict[tuple[str, str], list[Lot]] = field(default_factory=dict)
    waiting: list[Lot] = field(default_factory=list)
    sold: list[Sold] = field(default_factory=list)
    same_day: list[DayTrade] = field(default_factory=list)
    unexplained: list[Unexplained] = field(default_factory=list)
    points: list[str] = field(default_factory=list)
    paid: list[Event] = field(default_factory=list)

    def keys(self, event: Event) -> list[tuple[str, str]]:
        return [
            (account, symbol) for (account, symbol), lots in self.lots.items()
            if lots and symbol == event.symbol and event.account in ("", account)
        ]  # fmt: skip

    def add(self, lot: Lot) -> None:
        key = lot.account, lot.symbol
        held = [*self.lots.get(key, []), lot]
        self.lots[key] = sorted(held, key=lambda one: one.entered)

    def take(self, account: str, symbol: str, quantity: Fraction) -> tuple[list[Lot], Fraction]:
        """The oldest lots first, and what is not there."""
        taken, kept, left = [], [], quantity
        for lot in self.lots.get((account, symbol), []):
            used = min(left, lot.quantity)
            if used:
                taken.append(lot.part(used))
                left -= used
            if lot.quantity > used:
                kept.append(lot.part(lot.quantity - used))
        self.lots[account, symbol] = kept
        return taken, left


def walk(events: Iterable[Event]) -> Book:
    """Goes through everything day by day: what companies did first, then the trades."""
    work, days = _Work(), {}
    for event in events:
        days.setdefault(event.day, []).append(event)
    for day in sorted(days):
        _arrive(work, day)
        for event in days[day]:
            if event.kind not in ("buy", "sell", "move"):
                _ACTIONS[event.kind](work, event)
        _arrive(work, day)
        _trades(work, day, [e for e in days[day] if e.kind in ("buy", "sell")])
        for event in days[day]:
            if event.kind == "move":
                _move(work, event)
    _arrive(work, date.max)
    held = tuple(lot for lots in work.lots.values() for lot in lots)
    return Book(tuple(work.sold), held, tuple(work.same_day), tuple(work.unexplained),
                tuple(work.points))  # fmt: skip


def _arrive(work: _Work, day: date) -> None:
    for lot in [w for w in work.waiting if w.entered <= day]:
        work.waiting.remove(lot)
        work.add(lot)


# Trades


def _trades(work: _Work, day: date, trades: list[Event]) -> None:
    pairs = dict.fromkeys((t.account, t.symbol) for t in trades)
    for account, symbol in pairs:
        mine = [t for t in trades if (t.account, t.symbol) == (account, symbol)]
        bought = [t for t in mine if t.kind == "buy"]
        sold = [t for t in mine if t.kind == "sell" and not t.way]
        given_back = [t for t in mine if t.way]
        if all(t.on_exchange and t.held_from in (None, day) for t in mine):
            bought, sold = _same_day(work, bought, sold)
        for trade in bought:
            work.add(_lot(trade, "bought"))
        for trade in (*sold, *given_back):
            _sell(work, trade)


def _same_day(
    work: _Work, bought: list[Event], sold: list[Event]
) -> tuple[list[Event], list[Event]]:
    """Shares bought and sold on one day never reach the account."""
    quantity = min(sum(t.quantity for t in bought), sum(t.quantity for t in sold))
    if not quantity:
        return bought, sold
    (into, bought), (out, sold) = _cut(bought, quantity), _cut(sold, quantity)
    gain = sum(t.quantity * t.price - t.charges for t in out) - sum(
        t.quantity * t.price + t.charges for t in into
    )
    first = out[0]
    work.same_day.append(DayTrade(first.day, first.symbol, first.account, quantity, gain))
    return bought, sold


def _cut(trades: list[Event], quantity: Fraction) -> tuple[list[Event], list[Event]]:
    """The first `quantity` shares of these trades, and the rest."""
    first, rest = [], []
    for trade in trades:
        used = min(quantity, trade.quantity)
        quantity -= used
        if used:
            first.append(_share(trade, used))
        if trade.quantity > used:
            rest.append(_share(trade, trade.quantity - used))
    return first, rest


def _share(trade: Event, quantity: Fraction) -> Event:
    part = quantity / trade.quantity
    return replace(trade, quantity=quantity, charges=trade.charges * part, stt=trade.stt * part)


def _lot(event: Event, came: Came) -> Lot:
    entered = event.allotted or event.day
    return Lot(
        event.symbol, event.account, entered, event.held_from or entered, event.quantity,
        event.quantity * event.price + event.charges, event.stt, came,
    )  # fmt: skip


def _sell(work: _Work, trade: Event) -> None:
    lots, missing = work.take(trade.account, trade.symbol, trade.quantity)
    for lot in lots:
        _record(work, lot, _share(trade, lot.quantity))
    if missing:
        work.unexplained.append(
            Unexplained(trade.day, trade.symbol, trade.account, missing, missing * trade.price)
        )


def _record(work: _Work, lot: Lot, trade: Event) -> None:
    work.sold.append(
        Sold(
            lot.symbol, lot.account, trade.day, lot.held_from, lot.quantity,
            trade.quantity * trade.price, trade.charges, lot.cost, lot.stt + trade.stt, lot.came,
            lot.grown, trade.way,
        )
    )  # fmt: skip


def _move(work: _Work, event: Event) -> None:
    lots, missing = work.take(event.account, event.symbol, event.quantity)
    for lot in lots:
        work.add(replace(lot, account=event.to_account, entered=event.day))
    if missing:
        work.points.append(
            f"more of {event.symbol} was moved to another account than was bought before"
        )


# What companies do


def _split(work: _Work, event: Event) -> None:
    def scaled(lot: Lot) -> Lot:
        grown = lot.grown
        if grown and event.day > VALUED:
            grown *= event.ratio
        return replace(lot, quantity=lot.quantity * event.ratio, grown=grown)

    for key in work.keys(event):
        work.lots[key] = [scaled(lot) for lot in work.lots[key]]
        _whole(work, event, key)
    work.waiting = [
        scaled(w) if w.symbol == event.symbol and event.account in ("", w.account) else w
        for w in work.waiting
    ]


def _bonus(work: _Work, event: Event) -> None:
    for account, symbol in work.keys(event):
        due = sum(lot.quantity for lot in work.lots[account, symbol]) * event.ratio
        came = event.allotted or event.day
        lot = Lot(symbol, account, came, came, due, ZERO, came="bonus")
        whole = Fraction(due.numerator // due.denominator)
        if whole:
            work.waiting.append(lot.part(whole))
        if due > whole:
            _part_share(work, event, lot.part(due - whole))


def _rights(work: _Work, event: Event) -> None:
    work.waiting.append(_lot(event, "rights"))


def _merger(work: _Work, event: Event) -> None:
    for account, symbol in work.keys(event):
        lots = work.lots.pop((account, symbol))
        _exchange(work, event, account, lots, "merger", ONE)


def _demerger(work: _Work, event: Event) -> None:
    part = event.cost_percent / 100
    for key in work.keys(event):
        lots = work.lots[key]
        work.lots[key] = [
            replace(
                lot, cost=lot.cost * (1 - part),
                grown=None if event.day > VALUED >= lot.held_from else lot.grown,
            )
            for lot in lots
        ]  # fmt: skip
        _exchange(work, event, key[0], lots, "demerger", part)


def _exchange(
    work: _Work, event: Event, account: str, lots: list[Lot], came: Came, part: Fraction
) -> None:  # fmt: skip
    """New shares for the old ones, with their day and this part of their cost."""
    for lot in lots:
        unclear = event.day > VALUED >= lot.held_from
        work.add(
            replace(
                lot, symbol=event.new_symbol, quantity=lot.quantity * event.ratio,
                cost=lot.cost * part, stt=lot.stt if came == "merger" else ZERO, came=came,
                entered=event.allotted or event.day, grown=None if unclear else ONE,
            )
        )  # fmt: skip
    _whole(work, event, (account, event.new_symbol))


def _whole(work: _Work, event: Event, key: tuple[str, str]) -> None:
    """A company gives whole shares. The part that is left comes from the newest lot."""
    if not event.on_exchange:
        return
    lots = work.lots[key]
    total = sum(lot.quantity for lot in lots)
    over = total - total.numerator // total.denominator
    if not over:
        return
    *older, last = lots
    if last.quantity < over:
        work.points.append(f"a part share of {key[1]} could not be taken from one lot")
        return
    rest = [last.part(last.quantity - over)] if last.quantity > over else []
    work.lots[key] = [*older, *rest]
    _part_share(work, event, last.part(over))


def _part_share(work: _Work, event: Event, lot: Lot) -> None:
    if event.cash is None:
        work.points.append(
            f"a part share of {lot.symbol} was left over; enter the money paid for it"
        )
        return
    if any(event is known for known in work.paid):
        work.points.append(
            f"part shares of {lot.symbol} were left in two accounts; enter the event for each"
        )
        return
    work.paid.append(event)
    day = event.allotted or event.day
    paid = Event("sell", day, lot.symbol, lot.account, lot.quantity, event.cash / lot.quantity)
    _record(work, lot, paid)


def _repay(work: _Work, event: Event) -> None:
    for key in work.keys(event):
        lots = []
        for lot in work.lots[key]:
            cost = lot.cost - lot.quantity * event.price
            if cost < 0:
                work.points.append(
                    f"units of {event.symbol} gave back more than their cost; the rest is income"
                )
            lots.append(replace(lot, cost=max(cost, ZERO)))
        work.lots[key] = lots


_ACTIONS = {
    "split": _split, "bonus": _bonus, "rights": _rights, "merger": _merger,
    "demerger": _demerger, "repay": _repay,
}  # fmt: skip

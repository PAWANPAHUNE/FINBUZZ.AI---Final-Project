"""Fills matched into finished trades, and how far a price went while a position was held."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Protocol

ZERO = Decimal(0)


@dataclass(frozen=True)
class Fill:
    day: date
    symbol: str
    side: Literal["buy", "sell"]
    quantity: Decimal
    price: Decimal
    charges: Decimal = ZERO
    at: datetime | None = None
    row: int = 0
    """Its place among the others: of two on one day without a time, the lower one came first."""
    line: int = 0
    """The line of the file it was read from. It stays when the trades are put in order."""
    stated: bool = False
    """Its own charges are written beside it, even if they are zero."""


@dataclass(frozen=True)
class Trade:
    """One buy matched with one sell, in the order they happened (first in, first out)."""

    symbol: str
    short: bool
    opened: Fill
    closed: Fill
    quantity: Decimal
    gross: Decimal
    charges: Decimal

    @property
    def net(self) -> Decimal:
        return self.gross - self.charges


@dataclass(frozen=True)
class Lot:
    fill: Fill
    left: Decimal


def by_time[Row](
    rows: Iterable[Row], day: Callable[[Row], Any], time: Callable[[Row], Any]
) -> list[Row]:  # fmt: skip
    """By day. The rows of a day that have a time take their places in the order of their times;
    one without a time stays where the file has it, and does not undo the order of the others."""
    made = sorted(rows, key=day)
    places: dict = {}
    for n, row in enumerate(made):
        if time(row) is not None:
            places.setdefault(day(row), []).append(n)
    for slots in places.values():
        for n, row in zip(slots, sorted((made[n] for n in slots), key=time), strict=True):
            made[n] = row
    return made


def match(fills: Iterable[Fill], *, overnight_short: bool = True) -> tuple[list[Trade], list[Lot]]:
    """Finished trades and what is still open. Selling what is not held opens a short sale.

    Shares cannot be sold short over night. With `overnight_short=False` such a sale stays open and
    is not matched with a purchase of a later day: it sold shares bought before these fills.
    """
    trades: list[Trade] = []
    dropped: list[Lot] = []
    held: dict[str, list[Lot]] = {}
    for fill in fills:
        lots, left = held.get(fill.symbol, []), fill.quantity
        if not overnight_short:
            old = [p for p in lots if p.fill.side == "sell" and p.fill.day < fill.day]
            dropped, lots = [*dropped, *old], [p for p in lots if p not in old]
        while left > 0 and lots and lots[0].fill.side != fill.side:
            first, *rest = lots
            took = min(left, first.left)
            trades.append(_trade(first.fill, fill, took))
            left -= took
            remains = replace(first, left=first.left - took)
            lots = [remains, *rest] if remains.left > 0 else rest
        held[fill.symbol] = [*lots, Lot(fill, left)] if left > 0 else lots
    return trades, [*dropped, *(lot for lots in held.values() for lot in lots)]


def _trade(opened: Fill, closed: Fill, quantity: Decimal) -> Trade:
    short = opened.side == "sell"
    gained = opened.price - closed.price if short else closed.price - opened.price
    charges = sum((f.charges * quantity / f.quantity for f in (opened, closed)), ZERO)
    return Trade(opened.symbol, short, opened, closed, quantity, gained * quantity, charges)


class _Bar(Protocol):
    day: date
    high: float
    low: float


@dataclass(frozen=True)
class Reach:
    """The worst and best price while held, in percent of the entry: losses are negative."""

    worst: float
    best: float


def reach(
    entry: float, opened_on: date, bars: Sequence[_Bar], splits: Sequence[tuple[date, float]] = (),
    *, short: bool = False,
) -> Reach:  # fmt: skip
    """`bars` hold prices as they were traded. A bar after a split is put back on the entry's scale.

    `splits` are the ex-day and the shares held after it for one held before it.
    """
    if not bars:
        raise ValueError("there is no price for the time it was held")
    highs, lows = [], []
    for bar in bars:
        scale = 1.0
        for day, factor in splits:
            if opened_on < day <= bar.day:
                scale *= factor
        highs.append(bar.high * scale)
        lows.append(bar.low * scale)
    up, down = (max(highs) / entry - 1) * 100, (min(lows) / entry - 1) * 100
    return Reach(-up, -down) if short else Reach(down, up)

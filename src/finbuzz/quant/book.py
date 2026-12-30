"""The cash and the shares of one virtual account: what a purchase, a sale, a split and a dividend
do to them. Real rupees and real shares, never corrected prices.

Money from a sale belongs to the account at once and can buy again from the day it is paid.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction

from finbuzz.finance.money import Number, exact, paise
from finbuzz.finance.trades import Fill, Trade, match

NOTHING = Decimal(0)
MOST_PARTS = 1000
"""A split of 4 for 3 comes from a source as 1.3333333333333333. It is read as 4/3 again."""
SAME = 1e-6


@dataclass
class Position:
    """One purchase that is still held, in the shares of today: a split changes all of it."""

    symbol: str
    quantity: int
    price: Decimal
    """Paid for one share, slippage included and charges not."""
    opened: date
    last: Decimal
    """The newest close there is."""
    seen: date
    """The day of that close."""
    fills: list[Fill] = field(default_factory=list)
    range: float | None = None
    """Kept by the engine: the average daily range on the day of the signal, in money of today."""
    high: Decimal | None = None
    """The highest close since the purchase. The price that was paid counts as the first one."""

    def __post_init__(self) -> None:
        if self.high is None:
            self.high = max(self.price, self.last)


class Book:
    def __init__(self, cash: Decimal) -> None:
        self.cash = cash
        self.held: dict[str, Position] = {}
        self._waiting: list[tuple[date, Decimal]] = []
        self._done: list[Trade] = []

    def usable(self, on: date) -> Decimal:
        """What can be spent on that day: money of sales that is not paid yet is left out."""
        return self.cash - sum((money for paid, money in self._waiting if paid > on), NOTHING)

    def value(self) -> Decimal:
        return self.cash + sum((p.quantity * p.last for p in self.held.values()), NOTHING)

    @property
    def trades(self) -> list[Trade]:
        """What was bought and sold again, by the day of the sale. Sales of a part count too."""
        parts = [t for p in self.held.values() for t in _matched(p)]
        return sorted([*self._done, *parts], key=lambda t: (t.closed.day, t.symbol))

    # What happens to it

    def buy(
        self, symbol: str, quantity: int, price: Decimal, charges: Decimal, day: date
    ) -> None:  # fmt: skip
        self.cash -= quantity * price + charges
        fill = Fill(day, symbol, "buy", Decimal(quantity), price, charges)
        held = self.held.get(symbol)
        if held is None:
            self.held[symbol] = Position(symbol, quantity, price, day, price, day, [fill])
            return
        paid = held.quantity * held.price + quantity * price
        held.quantity += quantity
        held.price = paid / held.quantity
        held.high = max(held.high, price)
        held.fills.append(fill)

    def sell(
        self, symbol: str, quantity: int, price: Decimal, charges: Decimal, day: date, paid: date
    ) -> None:  # fmt: skip
        """`paid`: the first day on which this money can buy again."""
        held = self.held.get(symbol)
        if held is None or quantity > held.quantity:
            raise ValueError(f"{quantity} {symbol} are not held, and shares are never sold short")
        money = quantity * price - charges
        self.cash += money
        self._waiting = [(on, m) for on, m in self._waiting if on > day]
        if money > 0:
            self._waiting.append((paid, money))
        held.quantity -= quantity
        held.fills.append(Fill(day, symbol, "sell", Decimal(quantity), price, charges))
        self._leave_if_empty(held)

    def dividend(self, symbol: str, each: Number, shares: int) -> Decimal:
        """Cash on the ex-day, for the shares that were held the evening before."""
        money = paise(exact(each) * shares)
        self.cash += money
        return money

    def split(self, symbol: str, factor: float, day: date) -> Decimal:
        """More shares, each worth less. A part of a share is paid out at the last close, and that
        money comes back."""
        held, by = self.held[symbol], as_fraction(factor)
        shares = held.quantity * by
        whole, rest = int(shares), shares - int(shares)
        held.quantity = whole
        worth = Fraction(held.last) / by * rest  # Exact: a third as 0.333 loses a half paisa.
        held.price, held.last = _smaller(held.price, by), _smaller(held.last, by)
        held.high = _smaller(held.high, by)
        if held.range is not None:
            held.range /= float(by)
        held.fills = [replace(f, quantity=_larger(f.quantity, by), price=_smaller(f.price, by))
                      for f in held.fills]  # fmt: skip
        if not rest:
            return NOTHING
        part = Decimal(rest.numerator) / rest.denominator
        money = paise(Decimal(worth.numerator) / worth.denominator)
        self.cash += money
        held.fills.append(Fill(day, symbol, "sell", part, held.last))
        self._leave_if_empty(held)
        return money

    def part(self, symbol: str, factor: float) -> Decimal:
        """A demerger or a rights issue: the shares stay, each is worth less, and what went to the
        holder beside them is booked as money, by the last close. That money comes back."""
        held, by = self.held[symbol], as_fraction(factor)
        worth = Fraction(held.last) * held.quantity * (1 - 1 / by)
        held.price, held.last = _smaller(held.price, by), _smaller(held.last, by)
        if held.range is not None:
            held.range /= float(by)
        held.fills = [replace(f, price=_smaller(f.price, by)) for f in held.fills]
        money = paise(Decimal(worth.numerator) / worth.denominator)
        self.cash += money
        return money

    def see(self, symbol: str, close: Decimal, day: date) -> None:
        held = self.held[symbol]
        held.last, held.seen, held.high = close, day, max(held.high, close)

    def _leave_if_empty(self, held: Position) -> None:
        if held.quantity == 0:
            self._done += _matched(held)
            del self.held[held.symbol]


def _matched(held: Position) -> list[Trade]:
    return match(held.fills, overnight_short=False)[0]


def as_fraction(factor: float) -> Fraction:
    if not factor > 0:
        raise ValueError("a split needs a factor above zero")
    near = Fraction(factor).limit_denominator(MOST_PARTS)
    return near if near and abs(float(near) / factor - 1) < SAME else Fraction(str(factor))


def _larger(value: Decimal, by: Fraction) -> Decimal:
    return value * by.numerator / by.denominator


def _smaller(value: Decimal, by: Fraction) -> Decimal:
    return value * by.denominator / by.numerator

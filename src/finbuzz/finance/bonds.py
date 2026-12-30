"""Bonds with a fixed coupon. Prices are for a face value of 100, rates are fractions a year."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

FACE = 100.0
LOWEST, HIGHEST = -0.99, 10.0


@dataclass(frozen=True)
class Bond:
    coupon: float
    maturity: date
    times: int = 2
    """Coupons in a year: 2 for Indian government bonds."""

    def __post_init__(self) -> None:
        if self.times not in (1, 2, 4, 12) or self.coupon < 0:
            raise ValueError("a bond pays 1, 2, 4 or 12 coupons a year of zero or more")


@dataclass(frozen=True)
class Period:
    before: date
    """The last coupon day on or before the day of the purchase."""
    coming: tuple[date, ...]


def periods(bond: Bond, on: date) -> Period:
    """Coupon days counted back from the maturity, keeping its day of the month."""
    if on >= bond.maturity:
        raise ValueError("the bond has already matured")
    days, step, back = [bond.maturity], 12 // bond.times, 0
    while days[-1] > on:
        back += step
        days.append(_months_before(bond.maturity, back))
    return Period(days[-1], tuple(reversed(days[:-1])))


def _months_before(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    # A bond that ends on the last day of a month pays on the last day of the others too.
    ends = day.day == calendar.monthrange(day.year, day.month)[1]
    return date(year, month + 1, last if ends else min(day.day, last))


def _day_360(bond: Bond) -> int:
    """The coupon day when every month has 30 days: 30 for the last day of any month."""
    day = bond.maturity
    ends = day.day == calendar.monthrange(day.year, day.month)[1]
    return 30 if ends else min(day.day, 30)


def passed(bond: Bond, on: date, *, actual: bool = False) -> float:
    """The part of the running coupon period that is over, from 0 to 1.

    Indian government bonds count 30 days in every month and 360 in a year, so the 31st counts as
    the 30th (RBI, "Government securities market in India - a primer"). `actual` counts real days.
    """
    period = periods(bond, on)
    if actual:
        return (on - period.before).days / (period.coming[0] - period.before).days
    months = (on.year - period.before.year) * 12 + on.month - period.before.month
    days = months * 30 + min(on.day, 30) - _day_360(bond)
    return min(max(days / (360 / bond.times), 0.0), 1.0)


def accrued(bond: Bond, on: date, *, actual: bool = False) -> float:
    """Interest the seller has earned since the last coupon and the buyer pays on top."""
    return FACE * bond.coupon / bond.times * passed(bond, on, actual=actual)


def _flows(bond: Bond, on: date, actual: bool) -> list[tuple[float, float]]:
    """Money and the number of coupon periods until it comes."""
    first = 1 - passed(bond, on, actual=actual)
    count = len(periods(bond, on).coming)
    each = FACE * bond.coupon / bond.times
    return [(each + (FACE if n == count - 1 else 0), first + n) for n in range(count)]


def full_price(bond: Bond, on: date, yearly: float, *, actual: bool = False) -> float:
    """What the buyer really pays, at this yield, compounded at every coupon."""
    growth = 1 + yearly / bond.times
    if growth <= 0:
        raise ValueError("the yield is too far below zero")
    return sum(money / growth**when for money, when in _flows(bond, on, actual))


def price(bond: Bond, on: date, yearly: float, *, actual: bool = False) -> float:
    """The quoted (clean) price: without the interest since the last coupon."""
    return full_price(bond, on, yearly, actual=actual) - accrued(bond, on, actual=actual)


def yield_to_maturity(bond: Bond, on: date, clean: float, *, actual: bool = False) -> float:
    """The yearly yield that gives this quoted price, if the bond is held and paid to the end."""
    if clean <= 0:
        raise ValueError("the price must be above zero")
    low, high = LOWEST, HIGHEST
    if not price(bond, on, high, actual=actual) < clean < price(bond, on, low, actual=actual):
        raise ValueError("no sensible yield gives this price")
    while high - low > 1e-12:
        middle = (low + high) / 2
        # A higher yield means a lower price.
        above = price(bond, on, middle, actual=actual) > clean
        low, high = (middle, high) if above else (low, middle)
        if middle in (low, high) and high - low < 1e-11:
            break
    return (low + high) / 2


@dataclass(frozen=True)
class Moves:
    macaulay: float
    """Average time until the money comes back, in years."""
    modified: float
    """Fall of the price in percent for one more percentage point of yield."""
    convexity: float
    """How much the price does better than that straight line, in years squared."""

    def change(self, more: float) -> float:
        """The change of the full price, as a fraction, when the yield moves by `more`."""
        return -self.modified * more + self.convexity * more**2 / 2


def moves(bond: Bond, on: date, yearly: float, *, actual: bool = False) -> Moves:
    growth, times = 1 + yearly / bond.times, bond.times
    flows = _flows(bond, on, actual)
    worth = [money / growth**when for money, when in flows]
    total = sum(worth)
    lasts = sum(w * when for w, (_, when) in zip(worth, flows, strict=True)) / total / times
    curve = sum(w * when * (when + 1) for w, (_, when) in zip(worth, flows, strict=True))
    return Moves(lasts, lasts / growth, curve / total / (times * growth) ** 2)


@dataclass(frozen=True)
class Rung:
    year: int
    money: float
    interest: float


def ladder(amounts: Sequence[tuple[Bond, float]], on: date) -> list[Rung]:
    """Money back and interest in each calendar year from bonds and their face values."""
    back: dict[int, float] = {}
    interest: dict[int, float] = {}
    for bond, face in amounts:
        if face <= 0:
            raise ValueError("the face value must be above zero")
        back[bond.maturity.year] = back.get(bond.maturity.year, 0) + face
        for day in periods(bond, on).coming:
            interest[day.year] = interest.get(day.year, 0) + face * bond.coupon / bond.times
    return [
        Rung(year, round(back.get(year, 0), 2), round(interest.get(year, 0), 2))
        for year in sorted({*back, *interest})
    ]

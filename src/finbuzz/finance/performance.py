"""What dated trades of one share, or of many, have really earned."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction

ZERO = Decimal(0)


LARGEST_RATIO = 100
"""No split or bonus here has a larger number of shares in it, such as 1 for 100."""
ROUNDED = Fraction(1, 10_000)
"""Data that is this near to such a ratio means the ratio."""


class NotExplained(ValueError):
    """The trades cannot be all of them."""


@dataclass(frozen=True)
class Deal:
    day: date
    side: str
    quantity: Decimal
    price: Decimal
    charges: Decimal = ZERO

    @property
    def flow(self) -> Decimal:
        """Money the person pays (below zero) or gets."""
        value = self.quantity * self.price
        return value - self.charges if self.side == "sell" else -value - self.charges


@dataclass(frozen=True)
class Day:
    """One day of an account: what was put in, what came out, and the value at its end."""

    paid: Decimal
    got: Decimal
    value: Decimal
    fresh: Decimal = ZERO
    """Part of the value that was bought on this day."""
    fee: Decimal = ZERO
    """A charge that bought nothing. It is a part of the money that was at work."""
    income: Decimal = ZERO
    """Part of what came out that is a dividend or interest. A fee is taken off it first."""


@dataclass(frozen=True)
class Followed:
    left: Decimal
    """Shares at the end."""
    value: Decimal
    paid: Decimal
    received: Decimal
    dividends: Decimal
    charges: Decimal
    flows: tuple[tuple[date, Decimal], ...]
    days: dict[date, Day] = field(default_factory=dict)
    cut: Decimal = ZERO
    """Parts of a share that splits and bonuses left over."""

    @property
    def gain(self) -> Decimal:
        return self.received + self.value - self.paid

    @property
    def price_gain(self) -> float:
        """Without dividends and charges."""
        return float(self.gain - self.dividends + self.charges)

    @property
    def growth(self) -> float:
        return growth(self.days)


def ratio(factor: float) -> Fraction:
    """A split or bonus gives whole numbers of shares, but the data rounds it: 1.3333 is 4/3."""
    given = Fraction(str(factor))
    near = given.limit_denominator(LARGEST_RATIO)
    return near if abs(near - given) <= given * ROUNDED else given


def _split(held: Fraction, factor: float, whole: bool) -> tuple[Fraction, Fraction]:
    """Shares after it, and the part of a share that nobody gets."""
    after = held * ratio(factor)
    if not whole or held.denominator != 1:
        return after, Fraction(0)
    return Fraction(after.numerator // after.denominator), after % 1


def _worth(held: Fraction, price: Decimal) -> Decimal:
    return Decimal(held.numerator) * price / Decimal(held.denominator)


def held_before(deals: Iterable[Deal], splits: Mapping[date, float], day: date) -> Decimal:
    """Shares that a dividend of this day is paid on: after a split of it, before its trades."""
    held, turns = Fraction(0), sorted((d, f) for d, f in splits.items() if d <= day)
    for deal in sorted((d for d in deals if d.day < day), key=lambda d: d.day):
        while turns and turns[0][0] <= deal.day:
            held *= ratio(turns.pop(0)[1])
        held += Fraction(deal.quantity) * (1 if deal.side == "buy" else -1)
    for _, factor in turns:
        held *= ratio(factor)
    return _worth(held, Decimal(1))


def follow(
    deals: Iterable[Deal], closes: Mapping[date, float], splits: Mapping[date, float],
    dividends: Mapping[date, float], *, whole: bool = False,
) -> Followed:  # fmt: skip
    """One share, day by day. Prices, splits and dividends are as they were on that day.

    A deal on a day without a price counts on the next day that has one. `whole`: a part of a
    share that a split leaves is not given.
    """
    days = sorted(closes)
    if not days:
        raise NotExplained("there are no prices")
    waiting = sorted(deals, key=lambda d: (d.day, d.side == "sell"))
    split_left, paid_left = sorted(splits.items()), sorted(dividends.items())
    paid = got = income = charges = value = ZERO
    held = cut = Fraction(0)
    flows: list[tuple[date, Decimal]] = []
    made: dict[date, Day] = {}
    for day in days:
        put, out, new, earned = ZERO, ZERO, Fraction(0), ZERO
        # In the order of their days: a trade before a split is in old shares, one on it in new.
        while True:
            soon = [q[0] for q in (split_left, paid_left) if q and q[0][0] <= day]
            deal = waiting[0] if waiting and waiting[0].day <= day else None
            if not soon and deal is None:
                break
            first = min((s[0] for s in soon), default=None)
            if first is not None and (deal is None or first <= deal.day):
                if split_left and split_left[0][0] == first:
                    factor = split_left.pop(0)[1]
                    held, lost = _split(held, factor, whole)
                    cut, new = cut + lost, min(new * ratio(factor), held)
                else:
                    each = Decimal(str(paid_left.pop(0)[1]))
                    if held:
                        due = _worth(held, each)
                        out, income, earned = out + due, income + due, earned + due
                        flows.append((first, due))
                continue
            waiting.pop(0)
            quantity = Fraction(deal.quantity)
            held += quantity if deal.side == "buy" else -quantity
            new += quantity if deal.side == "buy" else 0
            if held < 0:
                raise NotExplained("more was sold than the trades had bought")
            charges += deal.charges
            flows.append((deal.day, deal.flow))
            if deal.flow < 0:
                put -= deal.flow
            else:
                out += deal.flow
        close = Decimal(str(closes[day]))
        value = _worth(held, close)
        paid, got = paid + put, got + out
        made[day] = Day(put, out, value, _worth(new, close), income=earned)
    if waiting:
        raise NotExplained("there is no price after the last trade")
    one = Decimal(1)
    return Followed(_worth(held, one), value, paid, got, income, charges, tuple(flows), made,
                    _worth(cut, one))  # fmt: skip


def growth(days: Mapping[date, Day]) -> float:
    """How one rupee that was in it all the time grew (time-weighted)."""
    return max(growths(days).items(), default=(None, 1.0))[1]


def growths(days: Mapping[date, Day]) -> dict[date, float]:
    """The growth up to each day.

    A day has two parts: first what was there moves from the last close to this one, with sales
    and dividends at their real price. Then the new money comes in and moves from its own price,
    after its charges, to the close. A fee then takes its part of all that was at work that day;
    with nothing at work, of what last was. Dividends and interest of that day pay it first.
    """
    made, grown, before = {}, 1.0, 0.0
    owed, last = 0.0, 0.0
    for day in sorted(days):
        one = days[day]
        both = min(one.fee, one.income)
        put, got, fee = float(one.paid), float(one.got - both), float(one.fee - both)
        end = float(one.value) + got
        old = end - float(one.fresh)
        # Money of a sale that bought again on that day is the same money, not more of it.
        last = max(before, put, before + put - got) or last
        if before > 0 and old >= got:
            grown *= old / before
            # What comes out leaves at this value, before the new money comes in.
            before, end = old - got, float(one.value)
        if before + put > 0:
            grown *= end / (before + put)
        owed += fee
        if last:
            grown *= last / (last + owed)
            owed = 0.0
        before = float(one.value)
        made[day] = grown
    return made


def together(many: Sequence[Followed]) -> dict[date, Day]:
    """Several shares as one account. A share without a price on a day keeps its last value."""
    days = sorted({d for one in many for d in one.days})
    last = [ZERO] * len(many)
    made = {}
    for day in days:
        put = out = new = fee = earned = ZERO
        for n, one in enumerate(many):
            if found := one.days.get(day):
                put, out, last[n] = put + found.paid, out + found.got, found.value
                new, fee = new + found.fresh, fee + found.fee
                earned += found.income
        made[day] = Day(put, out, sum(last, ZERO), new, fee, earned)
    return made


def mirrored(
    deals: Iterable[Deal], index: Mapping[date, float], splits: Mapping[date, float],
    *, whole: bool = False,
) -> float:  # fmt: skip
    """Gain if every purchase had bought the index and every sale had sold the same part of it."""
    days = sorted(index)
    turns = sorted(splits.items())
    held, units, gain, place = Fraction(0), 0.0, 0.0, 0
    for deal in sorted(deals, key=lambda d: (d.day, d.side == "sell")):
        while turns and turns[0][0] <= deal.day:
            held, _ = _split(held, turns.pop(0)[1], whole)
        while place < len(days) and days[place] < deal.day:
            place += 1
        if place == len(days):
            raise NotExplained("the index has no price after a trade")
        price, money = index[days[place]], float(deal.quantity * deal.price)
        if deal.side == "buy":
            units, held, gain = units + money / price, held + Fraction(deal.quantity), gain - money
            continue
        part = float(Fraction(deal.quantity) / held)
        gain += units * part * price
        units, held = units * (1 - part), held - Fraction(deal.quantity)
    return gain + units * index[days[-1]]

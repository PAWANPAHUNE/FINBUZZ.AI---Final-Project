"""What a trade really costs. Rates are always given by the caller from a dated rule."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal
from typing import Literal

from finbuzz.finance.money import Number, exact, paise, percent_of, rupees, to_tick

Segment = Literal["delivery", "intraday", "future", "option"]
ZERO = Decimal(0)
MOST_STEPS = 200
ROUNDING = Decimal(2)
"""More money than the rounding of all charges of one order can make."""
OrderBill = Callable[[str, Decimal], "Bill"]


@dataclass(frozen=True)
class Plan:
    """What the broker takes for one order. The smaller of the two when both are given."""

    percent: Number = 0
    most: Number | None = None
    flat: Number | None = None

    def fee(self, turnover: Decimal) -> Decimal:
        if self.flat is not None:
            return exact(self.flat)
        fee = percent_of(self.percent, turnover)
        return fee if self.most is None else min(fee, exact(self.most))


@dataclass(frozen=True)
class Rates:
    """Percent of the traded value, except `dp`, which is rupees for each share name sold."""

    stt_buy: Number
    stt_sell: Number
    exchange: Number
    sebi: Number
    stamp_buy: Number
    gst: Number
    """On brokerage, exchange charge, SEBI fee and depository charge."""
    dp: Number = 0
    """Taken when delivery shares leave the demat account, once a day for each name."""


@dataclass(frozen=True)
class Bill:
    lines: dict[str, Decimal] = field(default_factory=dict)

    @property
    def total(self) -> Decimal:
        return sum(self.lines.values(), ZERO)

    def plus(self, other: Bill) -> Bill:
        names = [*self.lines, *(n for n in other.lines if n not in self.lines)]
        return Bill({n: self.lines.get(n, ZERO) + other.lines.get(n, ZERO) for n in names})


def india(
    segment: Segment, side: Literal["buy", "sell"], price: Number, quantity: int, rates: Rates,
    plan: Plan,
) -> Bill:  # fmt: skip
    """One order. For options the price is the premium. STT is a whole rupee amount."""
    turnover = exact(price) * quantity
    if turnover == 0:
        return Bill()
    brokerage = paise(plan.fee(turnover))
    exchange = paise(percent_of(rates.exchange, turnover))
    sebi = paise(percent_of(rates.sebi, turnover))
    held = exact(rates.dp) if segment == "delivery" and side == "sell" else ZERO
    lines = {
        "Brokerage": brokerage,
        "STT": rupees(percent_of(rates.stt_buy if side == "buy" else rates.stt_sell, turnover)),
        "Exchange charge": exchange,
        "SEBI fee": sebi,
        "Stamp duty": paise(percent_of(rates.stamp_buy, turnover)) if side == "buy" else ZERO,
        "Depository charge": held,
        "GST": paise(percent_of(rates.gst, brokerage + exchange + sebi + held)),
    }
    return Bill(lines)


@dataclass(frozen=True)
class UsRates:
    """Money for each share, except `sec_percent`, which is percent of the value sold."""

    commission: Number = 0
    least: Number = 0
    most_percent: Number | None = None
    sec_percent: Number = 0
    taf: Number = 0
    taf_most: Number | None = None


def us(side: Literal["buy", "sell"], price: Number, quantity: int, rates: UsRates) -> Bill:
    turnover = exact(price) * quantity
    if turnover == 0:
        return Bill()
    fee = max(exact(rates.commission) * quantity, exact(rates.least))
    if rates.most_percent is not None:
        fee = min(fee, percent_of(rates.most_percent, turnover))
    lines = {"Commission": paise(fee), "SEC fee": ZERO, "FINRA fee": ZERO}
    if side == "sell":
        taf = exact(rates.taf) * quantity
        taf = taf if rates.taf_most is None else min(taf, exact(rates.taf_most))
        # Both fees are rounded up to the next cent.
        lines["SEC fee"] = _cent_up(percent_of(rates.sec_percent, turnover))
        lines["FINRA fee"] = _cent_up(taf)
    return Bill(lines)


def _cent_up(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_CEILING)


def break_even(first: Number, quantity: int, bill: OrderBill, *, tick: Number = "0.05",
               short: bool = False) -> Decimal:  # fmt: skip
    """The first price on the exchange's grid at which nothing is lost after every charge.

    `bill(side, price)` gives the charges of one order. For a short sale it is the buying price.
    """
    opened, step = exact(first), exact(tick)
    opening = bill("sell" if short else "buy", opened).total

    def result(price: Decimal) -> Decimal:
        closing = bill("buy" if short else "sell", price).total
        gross = (opened - price if short else price - opened) * quantity
        return gross - opening - closing

    way = -step if short else step
    start = price = to_tick(opened, step, up=not short)
    for _ in range(MOST_STEPS):
        lost = -result(price)
        if lost <= 0:
            break
        last = price
        price += way * (lost / quantity / step).to_integral_value(ROUND_CEILING)
        price = max(price, step)
        if price == last:
            raise ValueError("the charges are larger than the whole value of this trade")
    else:
        raise ValueError("no price covers these charges")
    # Some charges are whole rupees, so the result does not rise evenly and an earlier price can
    # pay as well. Further back than that rounding there is none.
    best = price
    while price != start and result(price) > -ROUNDING:
        price -= way
        if result(price) >= 0:
            best = price
    return best

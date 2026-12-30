"""What a pretend order gets on one trading day. No database, no clock, no network.

The rules are strict on purpose: when a daily bar leaves a doubt, it goes against the trader. The
test and the practice account both ask here, so the same order gets the same price in both.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, get_args

from finbuzz.finance.money import Number, exact, paise, percent_of, to_tick, whole

Side = Literal["buy", "sell"]
OrderKind = Literal["market", "limit", "stop"]
Why = Literal[
    "", "locked_upper", "locked_lower", "thin", "no_bar", "limit_not_reached", "stop_not_reached",
    "gap_through_stop",
]  # fmt: skip
NOTHING = Decimal(0)
BASIS_POINT = TINY = Decimal("0.0001")


@dataclass(frozen=True)
class Order:
    key: str
    symbol: str
    side: Side
    quantity: int
    kind: OrderKind
    limit: Decimal | None
    stop: Decimal | None
    first_day: date
    """The earliest day it may be filled: for a rule, the trading day after its signal."""
    last_day: date

    def __post_init__(self) -> None:
        if self.side not in get_args(Side) or self.kind not in get_args(OrderKind):
            raise ValueError("an order buys or sells, at the market, a limit or a stop")
        if type(self.quantity) is not int or self.quantity < 1:
            raise ValueError("an order is for whole shares, at least one")
        if self.first_day > self.last_day:
            raise ValueError("the order ends before it begins")
        for name in ("limit", "stop"):
            price = getattr(self, name)
            if (price is not None) != (self.kind == name):
                raise ValueError(f"a {self.kind} order and its {name} price do not fit together")
            if price is not None and not _is_price(exact(price)):
                raise ValueError(f"the {name} is no price")


@dataclass(frozen=True)
class DayBar:
    """The real prices of one day, not corrected for later splits: to the paisa or the cent, and
    under 1 to four digits, as US exchanges quote them.

    `last_close` is the close of the trading day before, in shares of this day: when a split of 2
    for 1 falls on this day, half of what was paid the evening before. A share without one, on its
    very first day, has no DayBar: its band is not known, so nothing is filled.
    """

    day: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    last_close: Decimal

    def __post_init__(self) -> None:
        for name in ("open", "high", "low", "close", "last_close"):
            price = exact(getattr(self, name))
            # Sources round in the seventh digit. Exchanges have no price in between.
            if not _is_price(price) or (price := _as_quoted(price)) <= 0:
                raise ValueError(f"the {name} of {self.day} is no price")
            object.__setattr__(self, name, price)
        volume = exact(self.volume)
        if not volume.is_finite() or volume < 0:
            raise ValueError(f"the volume of {self.day} is no number")
        object.__setattr__(self, "volume", volume)
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError(f"the prices of {self.day} do not fit together")


@dataclass(frozen=True)
class Filled:
    quantity: int
    price: Decimal
    """0 when nothing was filled."""
    left: int
    why: Why
    """Why something is left. When nothing is: empty, or that the price jumped over the stop."""


def _is_price(value: Decimal) -> bool:
    return value.is_finite() and value > 0


def _as_quoted(price: Decimal) -> Decimal:
    return paise(price) if (small := price.quantize(TINY)) >= 1 else small


def locked(bar: DayBar, bands: Sequence[Number], step: Number) -> Literal["", "upper", "lower"]:
    """Whether the share stood at its price band all day: one single price, and it is the last
    close moved by one of the bands (in percent), rounded up or down to a price step.

    No free source gives the band itself. A lock that opened again during the day is not seen.
    """
    moved = bar.close - bar.last_close
    if bar.high != bar.low or moved == 0:
        return ""
    for band in bands:
        if abs(abs(moved) - percent_of(band, bar.last_close)) < exact(step):
            return "upper" if moved > 0 else "lower"
    return ""


def fill(
    order: Order, bar: DayBar | None, *, bands: Sequence[Number], step: Number,
    most_of_volume_percent: Number, slippage_bps: Number, lot: int = 1,
) -> Filled:  # fmt: skip
    """The part of the order that this day fills. What is left lapses or waits: the caller decides.

    Market: the opening price, worse by the slippage. Stop: the stop itself, or the opening when
    that is already beyond it; then it is a market order, so slippage counts. Limit: the limit or
    a better opening, never with slippage. Prices go to the next step against the trader.

    `bar` is None on a day without a price. `lot` is the lot size of a future.
    """
    if order.quantity % lot:
        raise ValueError(f"{order.quantity} are no whole lots of {lot}")
    if bar is None:
        return _nothing(order, "no_bar")
    if not order.first_day <= bar.day <= order.last_day:
        raise ValueError(f"{bar.day} is not one of the days of this order")
    if order.kind == "limit":
        price, why = _at_limit(order, bar, exact(step)), "limit_not_reached"
    elif order.kind == "stop":
        price, why = _at_stop(order, bar), "stop_not_reached"
    else:
        price, why = bar.open, ""
    if price is None:
        return _nothing(order, why)
    held = locked(bar, bands, step)
    if held == ("upper" if order.side == "buy" else "lower"):
        return _nothing(order, f"locked_{held}")
    quantity = min(order.quantity, whole(percent_of(most_of_volume_percent, bar.volume), lot))
    if quantity == 0:
        return _nothing(order, "thin")
    if order.kind != "limit":
        price = _worse(order.side, price, exact(step), exact(slippage_bps))
    left = order.quantity - quantity
    gap = order.kind == "stop" and _beyond(order.side, bar.open, exact(order.stop))
    return Filled(quantity, price, left, "thin" if left else "gap_through_stop" if gap else "")


def _nothing(order: Order, why: Why) -> Filled:
    return Filled(0, NOTHING, order.quantity, why)


def _beyond(side: Side, price: Decimal, stop: Decimal) -> bool:
    return price > stop if side == "buy" else price < stop


def _at_stop(order: Order, bar: DayBar) -> Decimal | None:
    stop = exact(order.stop)
    if _beyond(order.side, bar.open, stop):
        return bar.open
    reached = bar.high >= stop if order.side == "buy" else bar.low <= stop
    return stop if reached else None


def _at_limit(order: Order, bar: DayBar, step: Decimal) -> Decimal | None:
    """A limit between two steps goes to the one that is harder to reach."""
    buys = order.side == "buy"
    limit = to_tick(exact(order.limit), step, up=not buys)
    if limit <= 0 or (bar.low > limit if buys else bar.high < limit):
        return None
    opened = to_tick(bar.open, step, up=buys)
    return min(opened, limit) if buys else max(opened, limit)


def _worse(side: Side, price: Decimal, step: Decimal, slippage_bps: Decimal) -> Decimal:
    buys = side == "buy"
    moved = price * (1 + slippage_bps * BASIS_POINT * (1 if buys else -1))
    # A price below one step has no step under it, and one step would be more than it is worth.
    return to_tick(moved, step, up=buys) or max(to_tick(moved, TINY, up=False), TINY)


def usable_from(day: date, sessions: Sequence[date], settle_days: int) -> date:
    """The first day on which the money of a sale on `day` can buy again. `sessions` are the
    trading days, which must reach far enough: a guessed day would lend money."""
    if settle_days < 0:
        raise ValueError("money cannot arrive before the sale")
    if settle_days == 0:
        return day
    later = sorted(d for d in set(sessions) if d > day)
    if len(later) < settle_days:
        raise ValueError(f"the list of trading days ends before the money of {day} arrives")
    return later[settle_days - 1]

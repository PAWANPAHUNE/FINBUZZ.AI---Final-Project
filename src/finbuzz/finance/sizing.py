"""How much to buy. Every answer is a whole number of shares or lots, rounded down."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from finbuzz.finance.money import Number, exact, percent_of, to_tick, whole

Cost = Callable[[int], Decimal]
"""Charges for buying this many shares at the entry and selling them at the stop."""


@dataclass(frozen=True)
class Cap:
    """One rule that limits the size, and the most shares it allows."""

    rule: str
    shares: int


@dataclass(frozen=True)
class Size:
    shares: int
    by_risk: int
    caps: tuple[Cap, ...]
    binding: str
    """The rule that set the size: risk, or the name of a cap."""


def distance(entry: Number, stop: Number, *, short: bool = False) -> Decimal:
    """Money lost on one share when the stop is hit. The stop must be on the losing side."""
    gap = exact(stop) - exact(entry) if short else exact(entry) - exact(stop)
    if gap <= 0 or exact(stop) <= 0:
        raise ValueError(f"the stop must be {'above' if short else 'below'} the entry price")
    return gap


def fixed_fractional(
    account: Number, entry: Number, stop: Number, risk_percent: Number, *, lot: int = 1,
    short: bool = False, cost: Cost | None = None,
) -> int:  # fmt: skip
    """The most shares whose loss at the stop, charges included, stays within the risk."""
    budget = percent_of(risk_percent, exact(account))
    return within(budget, distance(entry, stop, short=short), lot=lot, cost=cost)


def within(budget: Decimal, each: Decimal, *, lot: int = 1, cost: Cost | None = None) -> int:
    most = whole(budget / each, lot)
    if cost is None or most == 0:
        return most
    # Charges only grow with the number of shares, so halving finds the largest size that fits.
    low, high = 0, most // lot
    while low < high:
        middle = (low + high + 1) // 2
        shares = middle * lot
        if shares * each + cost(shares) <= budget:
            low = middle
        else:
            high = middle - 1
    return low * lot


def atr_stop(entry: Number, atr: Number, multiple: Number, *, tick: Number = "0.01",
             short: bool = False) -> Decimal:  # fmt: skip
    """The stop a number of average ranges away, moved to a price the exchange accepts."""
    gap = exact(atr) * exact(multiple)
    raw = exact(entry) + gap if short else exact(entry) - gap
    stop = to_tick(raw, tick, up=short)
    distance(entry, stop, short=short)
    return stop


def kelly_percent(win_rate: Number, average_win: Number, average_loss: Number) -> Decimal:
    """Full Kelly in percent of the account: W - (1 - W) / R. Zero when the odds are against you."""
    rate, ratio = exact(win_rate), exact(average_win) / exact(average_loss)
    return max(Decimal(0), rate - (1 - rate) / ratio) * 100


def capped(
    by_risk: int, entry: Number, limits: dict[str, Decimal], *, lot: int = 1,
    shares_limits: dict[str, Decimal] | None = None, cost: Cost | None = None,
) -> Size:  # fmt: skip
    """The smallest of the risk size and what each limit allows.

    `limits` are amounts of money; `shares_limits` are numbers of shares. `cost` gives the charges
    of the first order, which must fit in the money too.
    """
    caps = [Cap(name, within(money, exact(entry), lot=lot, cost=cost))
            for name, money in limits.items()]  # fmt: skip
    caps += [Cap(name, whole(most, lot)) for name, most in (shares_limits or {}).items()]
    tightest = min(caps, key=lambda c: c.shares, default=None)
    if tightest is None or tightest.shares >= by_risk:
        return Size(by_risk, by_risk, tuple(caps), "risk")
    return Size(tightest.shares, by_risk, tuple(caps), tightest.rule)


def futures_lots(
    account: Number, entry: Number, stop: Number, risk_percent: Number, *, lot_size: int,
    point_value: Number = 1, short: bool = False, margin_each: Number | None = None,
    funds: Number | None = None,
) -> int:  # fmt: skip
    """Whole contracts. With a margin for one lot, no more than the free funds can carry."""
    each = distance(entry, stop, short=short) * lot_size * exact(point_value)
    lots = whole(percent_of(risk_percent, exact(account)) / each)
    if margin_each is None:
        return lots
    return min(lots, whole(exact(account if funds is None else funds) / exact(margin_each)))


# Volatility target (upstream volatility-target-sizer)

BAND_TOLERANCE = 1e-9


@dataclass(frozen=True)
class Target:
    raw: float
    capped: float
    before: float | None
    after: float
    moved: bool


def volatility_target(
    target: float, realised: float, cap: float, band: float, before: float | None = None,
    part: float = 1.0,
) -> Target:  # fmt: skip
    """Weight = target / realised volatility, capped, then moved only outside the band.

    `part` is what a weak trend leaves of the capped weight.
    """
    if realised <= 0:
        raise ValueError("the price did not move in this period, so its volatility is zero")
    raw = target / realised
    now = min(raw, cap) * part
    moved = before is None or abs(now - before) > band + BAND_TOLERANCE
    return Target(raw, now, before, now if moved else before, moved)  # type: ignore[arg-type]


def trade_to_weight(target: Number, current: Number, account: Number, price: Number,
                    lot: int = 1) -> int:  # fmt: skip
    """Shares to buy (or sell, when negative) to reach the weight, rounded toward zero."""
    money = (exact(target) - exact(current)) * exact(account)
    shares = whole(abs(money) / exact(price), lot)
    return shares if money >= 0 else -shares

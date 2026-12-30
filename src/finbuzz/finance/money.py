"""Exact money. Prices and amounts are decimals here, never binary fractions."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")
Number = int | float | str | Decimal


def exact(value: Number) -> Decimal:
    """0.1 as a person means it, not as a computer stores it."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def paise(value: Decimal) -> Decimal:
    return value.quantize(PAISA, ROUND_HALF_UP)


def rupees(value: Decimal) -> Decimal:
    """To the nearest rupee; fifty paise go up."""
    return value.quantize(Decimal(1), ROUND_HALF_UP)


def percent_of(percent: Number, amount: Decimal) -> Decimal:
    return amount * exact(percent) / 100


def far_away(price: Decimal, start: Decimal) -> Decimal:
    """Percent between a price and another, such as the last close."""
    return abs(price / start - 1) * 100


def to_tick(price: Decimal, tick: Number, *, up: bool = False) -> Decimal:
    """The nearest price the exchange accepts, below (or above) this one."""
    step = exact(tick)
    return (price / step).to_integral_value(ROUND_CEILING if up else ROUND_FLOOR) * step


def whole(quantity: Decimal, lot: int = 1) -> int:
    """Whole lots, always rounded down and never below zero."""
    return max(0, int((quantity / lot).to_integral_value(ROUND_FLOOR)) * lot)

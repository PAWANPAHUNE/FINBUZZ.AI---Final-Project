"""What one share adds up to: trades in the journal, shares held elsewhere and every new order.

Nothing is set against each other: a sold share does not make room for a bought one. What is not
known is named, and the sums are then the least it can be.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Protocol

from pydantic import Field

from finbuzz.services.kit import Given
from finbuzz.services.risk.common import Positive
from finbuzz.services.risk.rates import Tariff
from finbuzz.services.theses.ledger import figure
from finbuzz.services.theses.store import Symbol

ZERO = Decimal(0)
# INFY24DEC1500CE, INFY24DECFUT and the weekly NIFTY2410321500PE.
INDIAN = re.compile(
    r"^(?P<share>[A-Z0-9&-]+?)\d{2}(?:[A-Z]{3}|\d{3}|[OND]\d{2})[\d.]*(?P<kind>CE|PE|FUT)$"
)
# AAPL241220C00150000.
AMERICAN = re.compile(r"^(?P<share>[A-Z]{1,6})\d{6}[CP]\d{8}$")


class HeldElsewhere(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    quantity: Positive = Field(description="Shares you hold that are not in your journal")
    average_cost: Positive = Field(description="Average price paid for one share")
    stop: Positive | None = Field(None, description="Price at which you would give up")


class Planned(Protocol):
    entry: Decimal | None
    stop: Decimal | None
    quantity: Decimal | None
    short: bool


@dataclass(frozen=True)
class Unknown:
    why: str
    fix: str
    """The step in steps.py that settles it."""


@dataclass(frozen=True)
class Sum:
    """Money in one share, and the loss if every stop is hit, both with charges."""

    value: Decimal = ZERO
    risk: Decimal = ZERO
    unknown: tuple[Unknown, ...] = ()

    def plus(self, other: Sum) -> Sum:
        return Sum(
            self.value + other.value, self.risk + other.risk,
            tuple(dict.fromkeys((*self.unknown, *other.unknown))),
        )  # fmt: skip


def together(parts: Sequence[Sum]) -> Sum:
    made = Sum()
    for part in parts:
        made = made.plus(part)
    return made


def of_order(order: Planned, tariff: Tariff | None) -> Sum:
    if order.entry is None or order.quantity is None:
        return Sum(unknown=(Unknown("an order has no price or no quantity", fix="order"),))
    if tariff is None:
        return _bare(order, (Unknown("the charges are not known", fix="charges"),))
    unknown = _not_entered(tariff)
    first, second = ("sell", "buy") if order.short else ("buy", "sell")
    opening = tariff.bill(first, order.entry, _count(order.quantity)).total
    bare = _bare(order, unknown)
    if order.stop is None:
        return Sum(bare.value + opening, ZERO, bare.unknown)
    closing = tariff.bill(second, order.stop, _count(order.quantity)).total
    return Sum(bare.value + opening, bare.risk + opening + closing, bare.unknown)


def _not_entered(tariff: Tariff) -> tuple[Unknown, ...]:
    return tuple(Unknown(f"{name} is not entered", fix="broker") for name in tariff.missing)


def _bare(order: Planned, unknown: tuple[Unknown, ...]) -> Sum:
    value = order.entry * order.quantity
    if order.stop is None:
        return Sum(value, ZERO, (*unknown, Unknown("an order has no stop", fix="order")))
    loss = (order.entry - order.stop) * order.quantity * (-1 if order.short else 1)
    return Sum(value, max(loss, ZERO), unknown)


CONTRACT = "it is an option or a future, and no share"
"""Why a holding or a trade is not counted among the shares."""


def contract(symbol: str) -> tuple[str, str] | None:
    """The share behind a listed contract, and "option" or "future". None for anything else."""
    if found := INDIAN.match(symbol):
        return found["share"], "future" if found["kind"] == "FUT" else "option"
    return (found["share"], "option") if (found := AMERICAN.match(symbol)) else None


def underlying(symbol: str) -> str | None:
    found = contract(symbol)
    return found and found[0]


def of_trade(row: dict, last: Decimal | None, tariff: Tariff | None) -> Sum:
    """An open trade of the journal. Its loss counts from the entry, as when it was planned."""
    return _any(
        row["symbol"], row["quantity"], row["average_entry"], row["stop"], last, short=row["short"],
        each=row["point_value"], paid=row["entry_charges_left"], tariff=tariff,
        name=f"{row['symbol']} in your journal",
    )  # fmt: skip


def to_stop(row: dict) -> Decimal:
    """What an open trade with a stop loses from its entry to there, without charges."""
    gap = (row["average_entry"] - row["stop"]) * (-1 if row["short"] else 1)
    return max(gap, ZERO) * row["quantity"] * row["point_value"]


def of_elsewhere(held: HeldElsewhere, last: Decimal | None, tariff: Tariff | None) -> Sum:
    return _any(
        held.symbol, held.quantity, held.average_cost, held.stop, last, short=False,
        each=Decimal(1), paid=ZERO, tariff=tariff, name=f"{held.symbol} outside your journal",
    )  # fmt: skip


def _any(
    symbol: str, quantity: Decimal, entry: Decimal, stop: Decimal | None, last: Decimal | None, *,
    short: bool, each: Decimal, paid: Decimal, tariff: Tariff | None, name: str,
) -> Sum:  # fmt: skip
    _, kind = contract(symbol) or ("", "share")
    if kind != "option":
        return _held(quantity, entry, stop, last, short=short, each=each, paid=paid,
                     tariff=tariff, name=name)  # fmt: skip
    value = (last or entry) * quantity * each
    if short:
        why = f"{name} is a sold option, which can lose any amount"
        return Sum(value, ZERO, (Unknown(why, fix="sold_option"),))
    # A bought option can become worthless, and no more than that, whatever its stop is.
    return Sum(value, entry * quantity * each + paid)


def _held(
    quantity: Decimal, entry: Decimal, stop: Decimal | None, last: Decimal | None, *, short: bool,
    each: Decimal, paid: Decimal, tariff: Tariff | None, name: str,
) -> Sum:  # fmt: skip
    size = quantity * each
    # Without a price today the entry is the best guess, but it is no more than that.
    value = (last or entry) * size
    unknown = [] if last else [Unknown(f"{name} has no price of today", fix="price")]
    if stop is None:
        bare = Unknown(f"{name} has no stop", fix="holding_stop")
        return Sum(value, ZERO, (*unknown, bare))
    if tariff is None:
        return Sum(
            value, ZERO, (*unknown, Unknown(f"the charges of {name} are not known", fix="charges"))
        )
    unknown += _not_entered(tariff)
    # Such a stop would have been hit: it did not work, or it is a slip. The price counts then,
    # and it is only the least that can be lost.
    if last is not None and (stop <= last if short else stop >= last):
        why = f"the stop of {name}, {figure(stop)}, is at or beyond the price now"
        unknown.append(Unknown(why, fix="holding_stop"))
    leave = stop if last is None else (max(stop, last) if short else min(stop, last))
    closing = tariff.bill("buy" if short else "sell", leave, _count(size)).total
    loss = (entry - leave) * size * (-1 if short else 1) + paid + closing
    return Sum(value, max(loss, ZERO), tuple(unknown))


def _count(quantity: Decimal) -> int:
    """Charges are for whole shares; a part of one counts as one."""
    return int(quantity.to_integral_value(ROUND_CEILING))

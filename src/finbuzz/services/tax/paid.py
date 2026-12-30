"""Dividends of the year that nobody entered: from the price data and the shares held then."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from fractions import Fraction

from finbuzz.data.contracts import DataGap
from finbuzz.finance import tax
from finbuzz.finance.lots import Event, walk
from finbuzz.finance.money import exact
from finbuzz.services.kit import Context


@dataclass
class Found:
    total: Fraction = Fraction(0)
    by: dict[str, Fraction] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)
    """Shares that nobody could be asked about."""


def look_up(ctx: Context, events: list[Event], shares: Iterable[str], year: int) -> Found:
    """By the ex-day: whoever held the share on the evening before gets the dividend."""
    found = Found()
    for symbol in sorted(shares):
        try:
            acts = ctx.data.actions(symbol)
        except DataGap:
            found.unknown.append(symbol)
            continue
        mine = _around(events, symbol)
        for act in acts:
            if act.kind != "dividend" or tax.year_of(act.ex_day) != year:
                continue
            held = walk(e for e in mine if e.day < act.ex_day).held
            count = sum((lot.quantity for lot in held if lot.symbol == symbol), Fraction(0))
            if count:
                money = count * Fraction(exact(act.value))
                found.by[symbol] = found.by.get(symbol, Fraction(0)) + money
    found.total = sum(found.by.values(), Fraction(0))
    return found


def _around(events: list[Event], symbol: str) -> list[Event]:
    """The events of a share and of those it came out of, such as by a merger."""
    names = {symbol}
    while more := {e.symbol for e in events if e.new_symbol in names} - names:
        names |= more
    return [e for e in events if e.symbol in names]

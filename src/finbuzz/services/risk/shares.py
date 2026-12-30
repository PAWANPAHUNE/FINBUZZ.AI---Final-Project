"""Everything that belongs to a share you want to order, added up for the check before a trade."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.risk.checks import Order
from finbuzz.services.risk.quotes import Quote, name
from finbuzz.services.risk.rates import (
    Broker,
    Segment,
    Tariff,
    TypedRates,
    TypedUsRates,
    is_etf,
    tariff,
)
from finbuzz.services.risk.totals import (
    HeldElsewhere,
    Sum,
    Unknown,
    contract,
    of_elsewhere,
    of_trade,
    together,
    underlying,
)
from finbuzz.services.risk.totals import of_order as of_one


class Asked(Protocol):
    """The part of the check's input that is about charges and holdings."""

    market: str
    segment: Segment
    broker: Broker | None
    rates: TypedRates | None
    us_rates: TypedUsRates | None
    only_in_journal: bool | None
    held_elsewhere: list[HeldElsewhere]


@dataclass(frozen=True)
class Together:
    """One share as a whole: every order, what is held, and options and futures on it."""

    total: Sum
    with_: str
    """Words for what counts besides the order."""
    alone: dict[int, Sum]


def by_share(
    ctx: Context, given: Asked, orders: list[Order], quotes: dict[str, Quote], trades: list[dict],
    price: Callable[[str], Decimal | None], open_: tuple[Unknown, ...] = (),
) -> tuple[dict[str, Together], list[str]]:  # fmt: skip
    """`price`: the price now of an option or a future, or None when nobody knows it. `open_`:
    what is not known about the holdings outside the journal."""
    if not orders:
        return {}, []
    try:
        ours, notes = _charges(ctx, given, given.segment), []
        notes += ours.notes
    except DataGap as gap:
        ours, notes = None, [f"Charges are not known: {gap.reason}."]
    known: dict[tuple[Segment, bool], Tariff | None] = {(given.segment, False): ours}

    def rated(segment: Segment, symbol: str) -> Tariff | None:
        etf = segment == "delivery" and is_etf(ctx, symbol, given.market)
        if (segment, etf) not in known:
            try:
                known[segment, etf] = _charges(ctx, given, segment, etf)
            except (DataGap, CannotDo):
                known[segment, etf] = None
        return known[segment, etf]

    def charges(symbol: str, point_value: Decimal = Decimal(1)) -> Tariff | None:
        _, kind = contract(symbol) or ("", "share")
        return rated(
            kind if kind != "share" else "delivery" if point_value == 1 else "future", symbol
        )

    def behind(symbol: str) -> str | None:
        """The share that this is, or that it is an option or a future on."""
        return name(ctx, underlying(symbol) or symbol, given.market)

    def last_of(symbol: str, here: Quote) -> Decimal | None:
        """A contract has a price of its own."""
        return price(symbol) if contract(symbol) else here.last

    inside = [(behind(t["symbol"]), t) for t in trades]
    outside = [(behind(h.symbol), h) for h in given.held_elsewhere]
    # It could be one of the shares you order, under a name with a slip in it.
    strange = Sum(unknown=open_ + tuple(
        Unknown(f"no share called {h.symbol} is known, which you say you hold", fix="holding_name")
        for s, h in outside if s is None
    ))  # fmt: skip
    found = {}
    for here in {q.symbol: q for q in quotes.values()}.values():
        alone = {
            id(o): of_one(o, rated(given.segment, here.symbol))
            for o in orders
            if quotes[o.symbol].symbol == here.symbol
        }
        held = [of_trade(t, last_of(t["symbol"], here), charges(t["symbol"], t["point_value"]))
                for s, t in inside if here.symbol in (s, t["symbol"])]  # fmt: skip
        held += [of_elsewhere(h, last_of(h.symbol, here), charges(h.symbol))
                 for s, h in outside if s == here.symbol]  # fmt: skip
        alike = Sum(unknown=tuple(
            Unknown(f"{t['symbol']} in your journal may belong to {here.symbol}, but nobody knows "
                    "it", fix="holding_name")
            for s, t in inside
            if s is None and t["symbol"] != here.symbol and t["symbol"].startswith(here.symbol)
        ))  # fmt: skip
        total = together([*alone.values(), *held, strange, alike])
        if not given.only_in_journal and here.symbol not in [s for s, _ in outside]:
            why = f"you did not say whether you hold {here.symbol} outside your journal" \
                if given.only_in_journal is None else \
                f"{here.symbol} may be held outside your journal as well, as you said, and is " \
                "not among the shares that you gave"  # fmt: skip
            total = total.plus(Sum(unknown=(Unknown(why, fix="journal"),)))
        others = [f"your other order{'s' if len(alone) > 2 else ''} of {here.symbol}"]
        words = [*(others if len(alone) > 1 else []), *(["what you hold"] if held else [])]
        with_ = f", with {' and '.join(words)}" if words else ""
        found[here.symbol] = Together(total, with_, alone)
    return found, notes


def _charges(ctx: Context, given: Asked, segment: Segment, etf: bool = False) -> Tariff:
    # Typed rates are for the kind of trade you asked about, and for no other.
    typed = given.rates if segment == given.segment else None
    return tariff(ctx, given.market, segment, given.broker, typed, given.us_rates, etf=etf)

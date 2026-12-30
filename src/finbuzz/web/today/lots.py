"""Since when each share is held: from the trades saved with a portfolio, and from the journal."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from fractions import Fraction
from typing import NamedTuple

from finbuzz.data import reading
from finbuzz.finance.lots import Event, walk
from finbuzz.finance.performance import ratio
from finbuzz.services.portfolio.content import Draft
from finbuzz.web.today.saved import Held

NAMED = 3


def listed(names: Iterable[str], most: int = NAMED) -> str:
    """INFY, TCS and 3 more"""
    every = list(dict.fromkeys(names))
    shown, more = every[:most], len(every) - most
    if more > 0:
        return f"{', '.join(shown)} and {more} more"
    return " and ".join(filter(None, [", ".join(shown[:-1]), *shown[-1:]]))


class Piece(NamedTuple):
    symbol: str
    since: date
    quantity: Fraction
    cost: Fraction
    """Of one share."""


def pieces(held: Held) -> tuple[list[Piece], list[str]]:
    """What you hold with the day since when: from the trades saved with a portfolio, and from
    the journal. A share in both counts once, from the portfolio."""
    found: list[Piece] = []
    without: list[str] = []
    others: list[str] = []
    for book in held.books:
        for draft in book.drafts:
            lots = _lots(held, draft)
            for symbol in dict.fromkeys(r.symbol for r in draft.rows if r.symbol and not r.why):
                position = book.by_symbol().get(symbol)
                if position is None or position.quantity <= 0:
                    continue
                if symbol in book.unknown_count:
                    without.append(symbol)
                    continue
                if position.kind != "share":
                    others.append(symbol)
                    continue
                mine = [p for p in lots if p.symbol == symbol]
                if sum(p.quantity for p in mine) == Fraction(position.quantity):
                    found += mine
                else:
                    without.append(symbol)
    there = {p.symbol for p in found}
    for t in held.trades:
        plain = not t["short"] and t["point_value"] == 1 and t["average_entry"]
        if not plain or t["symbol"] in there:
            continue
        if held.kinds.get(t["symbol"]) != "share":
            # A gold fund is taxed in another way than a share, also when it trades like one.
            others.append(t["symbol"])
        elif t["added_on"] or t["split_on"]:
            without.append(t["symbol"])
        else:
            found.append(Piece(t["symbol"], t["opened_on"], Fraction(t["quantity"]),
                               Fraction(t["average_entry"])))  # fmt: skip
    without = [s for s in without if s not in {p.symbol for p in found}]
    said = []
    if without:
        said.append(f"Since when you hold {listed(without)} is not saved, so the day from which a "
                    "gain on them is taxed less is not known")  # fmt: skip
    if others:
        said.append(f"How a gain on {listed(others)} is taxed depends on what kind of fund or "
                    "paper it is, so that was not looked at")  # fmt: skip
    return found, said


def _lots(held: Held, draft: Draft) -> list[Piece]:
    """First in, first out, from the trades of the portfolio."""
    trades = [t for t in draft.trades if t.symbol and not t.why and t.quantity > 0]
    if not trades:
        return []
    names = {t.symbol for t in trades}
    did = [(s, a) for s in names for a in held.actions.get(s, [])
           if a["kind"] in reading.SHARES]  # fmt: skip
    events = [
        Event(
            t.side,
            t.day,
            t.symbol,
            quantity=Fraction(t.quantity),
            price=Fraction(t.price),
            charges=Fraction(t.charges or 0),
        )
        for t in trades
    ]
    made = walk([*(Event(a["kind"], a["ex_day"], s, ratio=_times(a)) for s, a in did), *events])
    # Yahoo calls a bonus a split, and bonus shares count as held only since they came.
    first = {s: min(t.day for t in trades if t.symbol == s) for s in names}
    unclear = {s for s, a in did if a["source"] != "nse_files" and a["ex_day"] > first[s]}
    lost = {u.symbol for u in made.unexplained} | unclear
    return [Piece(x.symbol, x.held_from, x.quantity, x.cost / x.quantity)
            for x in made.held if x.symbol not in lost and x.quantity]  # fmt: skip


def _times(action: dict) -> Fraction:
    """A split counts the shares after it, a bonus only the new ones."""
    after = ratio(action["value"])
    return after - 1 if action["kind"] == "bonus" else after

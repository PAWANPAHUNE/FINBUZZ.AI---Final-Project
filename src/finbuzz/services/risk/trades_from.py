"""Your trades for the habits check: from a saved file, a saved portfolio or pasted text."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, time
from decimal import Decimal
from fractions import Fraction
from typing import Protocol
from uuid import UUID

from finbuzz.data.contracts import DataGap
from finbuzz.files.holdings import abroad
from finbuzz.finance.performance import ratio
from finbuzz.finance.trades import Fill
from finbuzz.services import files
from finbuzz.services.kit import CannotDo, Context, Fact
from finbuzz.services.portfolio import book as saved
from finbuzz.services.portfolio import renamed, shares_since
from finbuzz.services.risk import tradebook
from finbuzz.services.risk.common import Market, fits, right_money
from finbuzz.services.risk.totals import CONTRACT, contract


@dataclass(frozen=True)
class Book:
    """The trades in the order they happened, wherever they come from."""

    fills: list[Fill]
    market: Market
    bare: int = 0
    """How many have no charges of their own."""
    unused: list[list] = field(default_factory=list)
    doubt: str = ""
    notes: list[str] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    outside: list[Decimal | None] = field(default_factory=list)
    """The charges of the trades that are not in this. None where nobody stated them."""


class Asked(Protocol):
    """The part of the input that says where the trades are."""

    file: UUID | None
    portfolio: str
    trades: str
    kind: str
    market: Market


def collect(ctx: Context, given: Asked) -> Book:
    """With the names of today: bought under an old name and sold under the new is one trade."""
    book = _from_file(ctx, given) if given.file is not None \
        else _from_portfolio(ctx, given) if given.portfolio else _pasted(ctx, given)  # fmt: skip
    new = renamed.names(ctx, {f.symbol for f in book.fills}, book.market)
    fills = [replace(f, symbol=new.get(f.symbol, f.symbol)) for f in book.fills]
    return replace(book, fills=fills, notes=[*book.notes, *renamed.said(new)])


def _pasted(ctx: Context, given: Asked) -> Book:
    try:
        fills, twice = tradebook.read(given.trades)
    except ValueError as problem:
        raise fits(problem) from None
    right_money(tradebook.currencies(given.trades), given.market)
    ctx.own("your broker's trade file")
    return Book(fills, given.market, sum(not f.stated for f in fills), notes=_twice(twice))


def _twice(count: int) -> list[str]:
    return [f"{count} rows were there twice and count once."] if count else []


def _others(count: int, what: str) -> list[str]:
    said = f"{count} trades of {what} are not in this. Look at them on their own."
    return [said] if count else []


def _from_file(ctx: Context, given: Asked) -> Book:
    document = files.open_file(ctx, files.FileInput(file=given.file))
    found = files.rows_of(document)
    home = given.market == "IN"
    right_money(
        (t.currency or (tradebook.FOREIGN if home and abroad(t.exchange, t.isin) else "")
         for t in found.trades), given.market,
    )  # fmt: skip
    known = files.matched(ctx, [t for t in found.trades if not t.symbol])
    unused = [[x.text, x.why, x.where] for x in found.left_out if x.why not in files.NORMAL]
    fills, bare, others, outside = [], 0, 0, []
    for t, charges in zip(found.trades, tradebook.charges_beside(document, found.trades),
                          strict=True):  # fmt: skip
        of_contract = files.is_contract(t.isin, t.name or t.symbol, t.segment, t.expiry)
        if of_contract != (given.kind == "futures"):
            others += 1
            outside.append(charges)
            continue
        name = t.symbol or known[t.isin, t.symbol, t.name].symbol or t.name or t.isin
        name = f"{name} {t.expiry:%d %b %Y}" if t.expiry else name
        bare += charges is None
        fills.append(Fill(
            t.at.date(), name.upper()[:40], t.side, t.quantity, t.price, charges or Decimal(0),
            t.at if t.at.time() != time() else None, len(fills) + 1, stated=charges is not None,
        ))  # fmt: skip
    if not fills:
        what = "futures and options" if given.kind == "futures" else "shares"
        raise CannotDo(f"there are no trades of {what} in this file", "no_trades")
    twice = sum(x.why == "the same trade is already in this file" for x in found.left_out)
    more = "shares" if given.kind == "futures" else "futures and options"
    # A row that could not be read may be a trade, with charges that nobody knows.
    outside += [None for x in unused if x[1] != "the same trade is already in this file"]
    return Book(
        tradebook.in_order(fills), given.market, bare, unused, next(iter(found.doubts), ""),
        [*found.notes, *_twice(twice), *_others(others, more)], outside=outside,
    )  # fmt: skip


def _from_portfolio(ctx: Context, given: Asked) -> Book:
    name = given.portfolio
    if given.kind == "futures":
        raise CannotDo("a portfolio keeps trades of shares only. For futures and options choose "
                       "the file with your trades", "no_trades")  # fmt: skip
    row, held = saved.read(ctx, name)
    ctx.own("your saved portfolios")
    shares = [t for t in held.trades if t.why != CONTRACT and not contract(t.symbol or t.name)]
    if not shares:
        raise CannotDo(f"no trades are saved with {name}. Save the holdings again with a file of "
                       "your trades", "no_trades")  # fmt: skip
    others = len(held.trades) - len(shares)
    outside = [t.charges for t in held.trades if t not in shares or not t.price]
    fills = [
        Fill(t.day, (t.symbol or t.name).upper()[:40], t.side, t.quantity, t.price,
             t.charges or Decimal(0), None, n, stated=t.charges is not None)
        for n, t in enumerate(shares, 1) if t.price
    ]  # fmt: skip
    if not fills:
        raise CannotDo(f"none of the trades saved with {name} has a price", "no_trades")
    unused = [[t.name or t.symbol, t.why or "it has no price", ""]
              for t in shares if not t.price]  # fmt: skip
    day = f", counted on {held.as_of:%d %b %Y}" if held.as_of else ""
    return Book(
        tradebook.in_order(fills), held.market,
        sum(t.charges is None for t in shares if t.price), unused,
        notes=_others(others, "futures and options"), outside=outside,
        facts=[Fact(label="Saved portfolio used", value=f"{name}, version {row['version']}{day}")],
    )  # fmt: skip


def without_unread(ctx: Context, book: Book) -> Book:
    """Shares whose prices show a split between their trades that nobody can read give no result."""
    days: dict[str, list[date]] = {}
    for fill in book.fills:
        days.setdefault(fill.symbol, []).append(fill.day)
    spans = {s: (min(on), max(on)) for s, on in days.items()}

    def look() -> dict:
        return {"unread": sorted(shares_since.unread(ctx, spans, book.market))}

    if all(first == last for first, last in spans.values()):
        return book
    gone = ctx.step("splits in the prices", look)["unread"]
    if not gone:
        return book
    fills = [f for f in book.fills if f.symbol not in gone]
    if not fills:
        raise CannotDo(f"{', '.join(gone)}: {shares_since.NOT_READ}", shares_since.UNSURE)
    unused = [*book.unused, *([s, shares_since.NOT_READ, ""] for s in gone)]
    return replace(book, fills=fills, bare=sum(not f.stated for f in fills), unused=unused)


def corrected(ctx: Context, book: Book) -> tuple[list[Fill], list[str], list[str]]:
    """Older trades in the shares of today, so that a split is no loss. Also what was changed, and
    the shares of which nobody knows whether they had one."""
    days: dict[str, list[date]] = {}
    for fill in book.fills:
        days.setdefault(fill.symbol, []).append(fill.day)
    # Bought and sold on one day: nothing can lie between.
    asked = {s: (min(on), max(on)) for s, on in days.items() if min(on) < max(on)}

    def look() -> dict:
        splits, unsure = {}, []
        for symbol, (first, last) in asked.items():
            try:
                found = ctx.data.actions(symbol, market=book.market)
            except DataGap:
                unsure.append(symbol)
                continue
            splits[symbol] = [
                [a.kind, a.ex_day.isoformat(), a.value] for a in found
                if a.kind in ("split", "bonus") and first < a.ex_day <= last
            ]  # fmt: skip
            # A list that ends after the last trade, or a doubt from before the first, says nothing
            # about the time between them.
            then = ctx.data.actions(symbol, market=book.market, known_on=last)
            unsure += [symbol] if then.notes_after(first) else []
        return {"splits": {s: v for s, v in splits.items() if v}, "unsure": unsure}

    seen = ctx.step("splits", look) if asked else {"splits": {}, "unsure": []}
    said = [f"{s}: the {kind} on {date.fromisoformat(day):%d %b %Y} is counted in, so older trades "
            f"are in the shares of after it." for s, found in seen["splits"].items()
            for kind, day, _ in found]  # fmt: skip
    return [_after(f, seen["splits"].get(f.symbol, [])) for f in book.fills], said, seen["unsure"]


def _after(fill: Fill, splits: list[list]) -> Fill:
    times = Fraction(1)
    for _, day, value in splits:
        times *= ratio(value) if fill.day < date.fromisoformat(day) else 1
    if times == 1:
        return fill
    up, down = Decimal(times.numerator), Decimal(times.denominator)
    return replace(fill, quantity=fill.quantity * up / down, price=fill.price * down / up)

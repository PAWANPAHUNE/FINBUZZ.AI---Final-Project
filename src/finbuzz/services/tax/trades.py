"""Your trades, and what companies did in between, as one list of events."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import Action, DataGap
from finbuzz.files import accounts
from finbuzz.files.holdings import abroad
from finbuzz.finance.lots import Event
from finbuzz.finance.money import exact
from finbuzz.finance.tax import Asset
from finbuzz.services import files
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.portfolio import shares_since
from finbuzz.services.risk import tradebook
from finbuzz.services.risk.common import fits
from finbuzz.services.rows import rows_of
from finbuzz.services.theses.store import Symbol

NEAR = timedelta(15)
"""An event you entered this close to one in the data is the same event."""
EXTRA = {
    "stt": ("stt", "securities transaction tax", "transaction tax"),
    "account": ("account", "demat", "demat account", "client id"),
    "held_from": ("held_from", "held from", "bought on"),
}
NEVER_TRADED = (
    "fund", "debt_fund", "equity_fund", "gold_fund", "foreign_fund", "mixed_fund", "gold",
)  # fmt: skip
"""Units bought from the fund house: no day trades and parts of a unit."""
Ratio = Annotated[Decimal, Field(gt=0, le=10**6)]


KINDS = (
    "share (listed), unlisted_share, equity_fund (more than 65% in Indian shares), debt_fund (more "
    "than 65% in debt), mixed_fund (35 to 65% in Indian shares), foreign_fund (little in Indian "
    "shares and in debt), gold_fund, gold_etf, fund (you do not know which: the dearest counts), "
    "trust (REIT or InvIT), gold, gold_bond, listed_bond, unlisted_bond, market_linked (a bond "
    "whose interest hangs on a market)"
)


class Security(Given):
    symbol: Symbol = Field(description="As in your trade file, such as INFY")
    kind: Asset | Literal["fund"] = Field(description=KINDS)
    value_2018: Decimal | None = Field(
        None, gt=0, description="Highest price of one on 31 January 2018, for what you bought "
        "before. Left out for a share, it is looked up"
    )  # fmt: skip
    listed: bool | None = Field(None, description="Shares: sold on a stock exchange")
    bought_at_issue: bool | None = Field(
        None, description="Gold bonds: bought from the RBI at issue, and not on the exchange"
    )


class Happened(Given):
    kind: Literal[
        "bonus", "split", "rights", "merger", "demerger", "move", "repay", "buyback", "redeemed"
    ] = Field(description="What happened. move: to another account of yours. repay: capital that "
              "a REIT gave back. redeemed: a gold bond paid back by the RBI")  # fmt: skip
    symbol: Symbol = Field(description="The share it happened to")
    day: date = Field(description="Ex-day, or the day it happened")
    new: Ratio | None = Field(
        None, description="bonus 1:2 is new 1, held 2. split and merger: shares after"
    )
    held: Ratio | None = Field(None, description="For how many held shares, or shares before")
    new_symbol: str = Field("", max_length=40, description="Merger, demerger: the new share")
    quantity: Decimal | None = Field(None, gt=0, description="Rights, move, buyback, redeemed")
    price: Decimal | None = Field(None, ge=0, description="Money for one share")
    cost_percent: Decimal | None = Field(
        None, gt=0, lt=100, description="Demerger: percent of the cost that goes to the new share"
    )
    cash: Decimal | None = Field(None, ge=0, description="Money paid for part shares")
    arrived: date | None = Field(None, description="Day the new shares came; empty: the ex-day")
    kept_to_end: bool | None = Field(
        None, description="redeemed: at the end of its eight years, and not given back early"
    )
    account: str = Field("", max_length=40, description="Only this demat account; empty: all")
    to_account: str = Field("", max_length=40, description="move: the account it went to")


SECURITIES = rows_of(Security, "symbol", "kind", "value_2018")
HAPPENINGS = rows_of(Happened, "kind", "symbol", "day")


def read(text: str, kinds: dict[str, Security]) -> tuple[list[Event], int]:
    """The trades, and how many rows were in the file twice."""
    try:
        fills, twice = tradebook.read(text)
        extra = _extra(text)
        if other := tradebook.currencies(text) - {"INR"}:
            raise ValueError(
                f"some of these trades are in {' and '.join(sorted(other))}, and the Indian tax is "
                "worked out in rupees only. Take those rows out"
            )
        return [
            Event(
                f.side, f.day, f.symbol, quantity=Fraction(f.quantity), price=Fraction(f.price),
                charges=Fraction(f.charges), on_exchange=not _fund(f.symbol, kinds),
                **_more(extra.get(f.line, {}), f.side, f.line),
            )
            for f in fills
        ], twice  # fmt: skip
    except ValueError as problem:
        raise fits(problem) from None


def marks(ctx: Context, file: UUID) -> dict[str, str]:
    """The mark of each account of the file, by the short form that its trades are read with."""
    found = ctx.call("files.holdings", file=str(file)).data["trades"]
    read = files.holdings_in(ctx, files.FileInput(file=file)).trades
    return {t["account"][:40]: accounts.who(w.account).number
            for t, w in zip(found, read, strict=True) if t["account"]}  # fmt: skip


def from_file(ctx: Context, file: UUID, kinds: dict[str, Security]) -> tuple[list[Event], list]:
    """The trades of a statement under Files, and what the reader has to know of them."""
    found = ctx.call("files.holdings", file=str(file)).data
    names = {(m["isin"], m["symbol"], m["name"]): m["match"]["symbol"] for m in found["matches"]}
    made, contracts, unpriced, unnamed = [], 0, 0, False
    for t in files.as_they_happened(found["trades"]):
        if t["expiry"] or "f&o" in t["segment"].lower() or t["segment"].upper() in ("FO", "NFO"):
            contracts += 1
            continue
        other = not t["currency"] and abroad(t["exchange"], t["isin"])
        if t["price"] is None or t["currency"] not in ("", "INR") or other:
            unpriced += 1
            continue
        unnamed |= not t["currency"]
        symbol = names[t["isin"], t["symbol"], t["name"]] or t["symbol"] or t["isin"] or t["name"]
        symbol = symbol.upper()[:40]
        made.append(
            Event(
                t["side"], date.fromisoformat(t["at"][:10]), symbol, t["account"][:40],
                quantity=Fraction(t["quantity"]), price=Fraction(t["price"]),
                on_exchange=not _fund(symbol, kinds),
            )
        )  # fmt: skip
    if not made:
        raise CannotDo("the file holds no trades that can be used. Choose your trade history, "
                       "not a list of holdings", "no_trades")  # fmt: skip
    notes = ["The charges of trades from a file are not read, so gains are a little too high. "
             "Paste the trades with a column called charges to count them."]  # fmt: skip
    if contracts:
        notes.append(f"{contracts} trades in futures and options are left out: they are business "
                     "income.")  # fmt: skip
    if unnamed:
        notes.append("The file does not name its currency. Its prices count as rupees.")
    if unpriced:
        notes.append(f"{unpriced} trades without a price in rupees are left out.")
    return made, notes


def _fund(symbol: str, kinds: dict[str, Security]) -> bool:
    return symbol in kinds and kinds[symbol].kind in NEVER_TRADED


def _extra(text: str) -> dict[int, dict[str, str]]:
    """Columns that only the tax needs, by the number of the row."""
    rows = list(csv.reader(io.StringIO(text.strip().lstrip("\ufeff"))))
    header = [c.strip().lower() for c in rows[0]]
    places = {n: next((header.index(a) for a in names if a in header), None)
              for n, names in EXTRA.items()}  # fmt: skip
    return {
        number: {n: row[p].strip() for n, p in places.items() if p is not None and p < len(row)}
        for number, row in enumerate(rows[1:], 2)
    }


def _more(cells: dict[str, str], side: str, row: int) -> dict:
    made: dict = {"account": cells.get("account", "")[:40]}
    if cells.get("stt"):
        made["stt"] = Fraction(tradebook.number_in(cells["stt"], row))
    if cells.get("held_from") and side == "buy":
        made["held_from"] = tradebook.day_in(cells["held_from"], row)
    return made


def events(happened: Iterable[Happened], kinds: dict[str, Security]) -> list[Event]:
    try:
        return [_event(h, not _fund(h.symbol, kinds)) for h in happened]
    except ValueError as problem:
        raise fits(problem) from None


def _event(h: Happened, whole: bool) -> Event:
    kind = "sell" if h.kind in ("buyback", "redeemed") else h.kind
    # What needs a ratio and has none is refused by the event itself.
    ratio = Fraction(h.new) / Fraction(h.held or 1) if h.new else None
    return Event(
        kind, h.day, h.symbol, h.account, quantity=Fraction(h.quantity or 0),
        price=Fraction(h.price or 0), ratio=ratio, new_symbol=h.new_symbol.upper(),
        cost_percent=None if h.cost_percent is None else Fraction(h.cost_percent),
        allotted=h.arrived, cash=None if h.cash is None else Fraction(h.cash),
        to_account=h.to_account, on_exchange=whole,
        way=h.kind if h.kind in ("buyback", "redeemed") else "",
    )  # fmt: skip


# What the data knows and you did not enter


def unsaid(
    ctx: Context, trades: list[Event], told: list[Event], shares: list[str]
) -> tuple[list[Event], dict[str, str], list[str]]:
    """Bonuses to add, shares whose event is not clear, and shares nobody could check."""
    more, unclear, unchecked = [], {}, []
    today = max((t.day for t in trades), default=date.today())
    days = {s: [t.day for t in trades if t.symbol == s] for s in shares}
    unread = shares_since.unread(ctx, {s: (min(d), max(d)) for s, d in days.items() if d}, "IN")
    for symbol in shares:
        since = min(e.day for e in (*trades, *told) if symbol in (e.symbol, e.new_symbol))
        if symbol in unread and not any(symbol in (e.symbol, e.new_symbol) for e in told):
            unclear[symbol] = f"{shares_since.NOT_READ}. Enter it under what happened"
            continue
        try:
            found = ctx.data.actions(symbol)
        except DataGap:
            unchecked.append(symbol)
            continue
        mine = [e.day for e in told if e.symbol == symbol]
        for act in found:
            if act.kind not in ("split", "bonus") or not since < act.ex_day <= today:
                continue
            if any(abs(day - act.ex_day) <= NEAR for day in mine):
                continue
            if act.kind == "bonus" and not act.note:
                more.append(_bonus(symbol, act))
            else:
                unclear[symbol] = (
                    f"on {act.ex_day:%d %b %Y} one share of {symbol} became {act.value:g}. Say "
                    "whether it was a split or a bonus: the tax is different"
                )
    return more, unclear, unchecked


def _bonus(symbol: str, act: Action) -> Event:
    new = Fraction(exact(act.value)).limit_denominator(1000) - 1
    return Event("bonus", act.ex_day, symbol, ratio=new)

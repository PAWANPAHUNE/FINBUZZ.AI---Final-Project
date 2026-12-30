"""What you hold, for every risk service: typed by hand, or a saved portfolio by its name."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Annotated, Self

import pandas as pd
from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import CannotDo, Context, Fact, Given

# As a module: this package and the one of the portfolios need each other.
from finbuzz.services.portfolio import book as saved
from finbuzz.services.portfolio import groups
from finbuzz.services.portfolio.asked import ACCOUNT, ON, OR_WHICH
from finbuzz.services.priced import priced
from finbuzz.services.risk.common import Holding, closes, once_each, sectors, values

ZERO = Decimal(0)
NONE = "no company"
"""The sector of gold bonds and government bonds."""
THEN = "The prices are those of that day. The names of the sectors are those of today."
FUND_PAYS = (
    "The value of a fund falls on a day it pays money out. Here that looks like a loss, so for "
    "such a fund the figures are too bad."
)


class Held(Given):
    """The first questions of a service that works on holdings."""

    holdings: Annotated[list[Holding], Field(max_length=300)] = Field(
        [], description="What you hold, one share on each line. Or choose a saved portfolio below"
    )
    portfolio: str = OR_WHICH
    account: str = ACCOUNT
    on: date | None = ON

    @model_validator(mode="after")
    def _from_one_place(self) -> Self:
        if bool(self.holdings) == bool(self.portfolio):
            raise ValueError("type your holdings or choose a saved portfolio, one of the two")
        if self.account and not self.portfolio:
            raise ValueError("an account belongs to a saved portfolio, so choose that as well")
        return self


@dataclass(frozen=True)
class Worth:
    """The holdings with their value, by symbol. A saved row that was not matched has its name."""

    market: str
    value: dict[str, float]
    quantity: dict[str, float]
    sector: dict[str, str]
    """Empty when nobody knows it, or when it has none because it is a fund."""
    funds: list[str]
    """What is inside is not known. A bond or a trust counts as such as well."""
    unproven: list[str]
    """Only the person names the sector, and nothing says whether it is a share or a fund."""
    day: date
    """The oldest price."""
    navs: frozenset[str] = frozenset()
    """Funds that are priced once a day by the fund house and not traded."""
    lost: frozenset[str] = frozenset()
    """Rows that were not matched. Their value is known and their past is not."""
    cash: Decimal = ZERO
    facts: list[Fact] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unsure: str = ""
    """Why this may not be everything, as a code."""
    book: saved.Book | None = None

    @property
    def total(self) -> float:
        return sum(self.value.values())

    @property
    def symbols(self) -> list[str]:
        """What can be looked up in the data."""
        return [s for s in self.value if s not in self.lost]

    @property
    def closed(self) -> set[str]:
        """No index may stand in for these: nobody here knows what is in them."""
        none = {s for s, name in self.sector.items() if name == NONE}
        return {*self.funds, *self.lost, *none}


def read(ctx: Context, given: Held, market: str) -> Worth:
    if given.portfolio:
        return _saved(ctx, given)
    holdings = once_each(given.holdings)
    worth, day = values(ctx, holdings, market, given.on)
    sector, funds, unproven = sectors(ctx, holdings, market)
    return Worth(
        market, worth, {h.symbol: float(h.quantity) for h in holdings}, sector, funds, unproven,
        day, navs=frozenset(s for s in funds if _kind(ctx, s, market) == "fund"),
        notes=[THEN] if given.on else [],
    )  # fmt: skip


def _kind(ctx: Context, symbol: str, market: str) -> str:
    return ctx.data.instrument(symbol, market).kind


def _saved(ctx: Context, given: Held) -> Worth:
    book = saved.load(ctx, given.portfolio, account=given.account, on=given.on)
    held = [p for p in book.positions if p.quantity > 0]
    if not held:
        raise CannotDo(f"there are no holdings in {book.title}, only money", "no_holdings")
    if gone := sorted(p.symbol or p.name for p in held if p.value is None):
        # Leaving one out would make the others look larger.
        raise DataGap("no_price", f"there is no price of {', '.join(gone)} in {book.title}. Save "
                      "the holdings again with a price for it")  # fmt: skip
    names = _names(held)
    funds, unproven, sector = [], [], {}
    for name, p in zip(names, held, strict=True):
        closed = p.kind in groups.CLOSED and not p.why
        own = p.said if not p.sector else ""
        sector[name] = NONE if p.kind in groups.NO_COMPANY and not p.why else \
            "" if closed or p.why else p.sector or own  # fmt: skip
        funds += [name] if closed else []
        unproven += [name] if sector[name] and own and not p.proven else []
    return Worth(
        market=book.market, value={n: float(p.value) for n, p in zip(names, held, strict=True)},
        quantity={n: float(p.quantity) for n, p in zip(names, held, strict=True)}, sector=sector,
        funds=funds, unproven=unproven, day=book.as_of or date.today(),
        navs=frozenset(n for n, p in zip(names, held, strict=True) if p.kind == "fund"),
        lost=frozenset(n for n, p in zip(names, held, strict=True) if p.why or not p.symbol),
        cash=book.cash, facts=book.used, notes=_notes(book), unsure=book.holes or book.unsure,
        book=book,
    )  # fmt: skip


def _names(held: list[saved.Position]) -> list[str]:
    """Two rows that nobody matched may have the same name and are still two."""
    made: list[str] = []
    for p in held:
        name = first = p.symbol if p.symbol and not p.why else f"{p.name} (not matched)"
        number = 1
        while name in made:
            number += 1
            name = f"{first} {number}"
        made.append(name)
    return made


def _notes(book: saved.Book) -> list[str]:
    said = []
    if book.holes:
        said.append("Rows of your statement were not used, so holdings may be missing here.")
    if any(p.value and not p.live for p in book.positions):
        said.append("Some prices come from you or from the statement, not from the market.")
    return [*said, *book.notes]


def past(
    ctx: Context, held: Worth, start: date, end: date | None
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Past prices side by side, a column for each holding, and why one is missing. Funds have
    the values that the fund house gives."""
    missing = dict.fromkeys(held.lost, "it was not matched to a security")
    shares = [s for s in held.symbols if s not in held.navs]
    found, reason = [], None
    if shares:
        try:
            table, gone = closes(ctx, shares, start, end, held.market)
            found, missing = [table], missing | gone
        except DataGap as gap:
            reason, missing = gap, missing | dict.fromkeys(shares, gap.reason)
    for fund in sorted(held.navs - held.lost):
        try:
            line = priced(ctx.data.nav(fund, start, end)).frame()["close"]
            found.append(line.rename(fund).to_frame())
        except DataGap as gap:
            reason, missing[fund] = reason or gap, gap.reason
    if not found:
        raise reason or DataGap("no_prices", "nothing in it was matched to a security")
    return pd.concat(found, axis=1), missing

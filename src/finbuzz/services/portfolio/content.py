"""What one saved version of a portfolio holds. A draft and a saved version have the same form."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from finbuzz.services.kit import Given
from finbuzz.services.risk.common import MARKET, Market, Percent
from finbuzz.services.theses.store import Symbol

MOST_ROWS, MOST_TRADES = 300, 5000
Quantity = Annotated[Decimal, Field(gt=0, le=Decimal("1e12"))]
Amount = Annotated[Decimal, Field(ge=0, le=Decimal("1e13"))]


def _has_a_letter(name: str) -> str:
    if not any(c.isalpha() for c in name):
        raise ValueError("a name needs a letter, or it reads like a figure")
    return name


Name = Annotated[str, Field(min_length=1, max_length=60), AfterValidator(_has_a_letter)]
Kind = Literal[
    "share", "etf", "fund", "gold_bond", "government_bond", "bond", "trust", "other", "not known"
]


class Limit(Given):
    """One of your own limits. `most` and `least` are percent of everything, cash included."""

    what: Literal[
        "one_holding", "one_sector", "group", "symbol", "all_holdings", "number_of_holdings"
    ] = Field(
        description="one_holding: every single holding. one_sector: every single sector. group: "
        "one sector or industry, such as banks. symbol: one share. all_holdings: everything but "
        "cash. number_of_holdings: a count"
    )
    name: str = Field("", max_length=60, description="Name of the group, or the symbol")
    most: Decimal | None = Field(None, ge=0, le=100, description="At most, in percent or a count")
    least: Decimal | None = Field(None, ge=0, le=100, description="At least, in the same unit")

    @model_validator(mode="after")
    def _fits(self) -> Self:
        if self.most is None and self.least is None:
            raise ValueError("a limit needs a most or a least")
        if self.most is not None and self.least is not None and self.least > self.most:
            raise ValueError("the least is above the most")
        if bool(self.name) != (self.what in ("group", "symbol")):
            raise ValueError("a group or symbol needs a name, the other limits have none")
        if self.what in ("one_holding", "one_sector") and self.least is not None:
            raise ValueError("a limit for every holding or sector can only be a most")
        return self


class Target(Given):
    """The share of everything you want something to have."""

    what: Literal["group", "symbol", "kind", "cash"] = Field(
        description="group: a sector or industry. symbol: one share. kind: share, etf, fund, "
        "bond or gold_bond. cash: money not invested"
    )
    name: str = Field("", max_length=60, description="Its name; empty for cash")
    percent: Percent = Field(description="Wanted share of everything, in percent")


Targets = Annotated[list[Target], Field(max_length=100)]
Limits = Annotated[list[Limit], Field(max_length=40)]


def symbols(wished: Iterable[Target]) -> list[str]:
    return [t.name for t in wished if t.what == "symbol"]


class Typed(Given):
    """A holding as a person types it."""

    symbol: Symbol | None = Field(None, description="Exchange symbol, such as INFY")
    name: str = Field("", max_length=200, description="Its name, if you do not know the symbol")
    isin: str = Field("", max_length=12, description="Its ISIN, if you know it")
    quantity: Quantity = Field(description="Shares or units held")
    average_cost: Amount | None = Field(None, description="Average price paid for one")
    price: Amount | None = Field(None, description="Price now, for what has no market price")
    kind: Kind = Field("not known", description="What it is; left out, it comes from the data")
    sector: str = Field("", max_length=100, description="Sector; left out, it comes from the data")
    account: str = Field("", max_length=40, description="Broker or folio, in your own words")

    @model_validator(mode="after")
    def _named(self) -> Self:
        if not (self.symbol or self.name or self.isin):
            raise ValueError("a holding needs a symbol or a name")
        return self


class Row(Given):
    """One holding of a version. A row that was not matched has no symbol and says why."""

    symbol: str = ""
    name: str = ""
    isin: str = ""
    quantity: Decimal
    average_cost: Decimal | None = None
    kind: str = "not known"
    sector: str = ""
    """Only what a person or a file says. What the data says is read again each time."""
    account: str = ""
    account_id: str = ""
    """The mark of the whole number of an account that a file names."""
    price: Decimal | None = None
    """What a person or a statement gives for one."""
    price_day: date | None = None
    why: str = ""
    """Why it was not matched, in fixed words."""


class Trade(Given):
    day: date = Field(description="Day of the trade")
    side: Literal["buy", "sell"] = Field(description="buy or sell")
    symbol: str = Field("", max_length=40, description="Exchange symbol, such as INFY")
    quantity: Quantity = Field(description="Number of shares")
    price: Amount = Field(description="Price of one share")
    charges: Amount | None = Field(None, description="All charges of it, if you know them")
    name: str = Field("", max_length=200, description="Its name, if there is no symbol")
    why: str = Field("", max_length=200, description="Leave empty; says why it was not matched")


class Income(Given):
    """Dividends and interest that you received, and charges that belong to no trade."""

    day: date = Field(description="Day the money came or went")
    symbol: str = Field("", max_length=40, description="Share it came from, if it is from one")
    amount: Decimal = Field(
        ge=Decimal("-1e13"), le=Decimal("1e13"),
        description="Money received. For a charge, such as a yearly account fee, below zero",
    )  # fmt: skip


Rows = Annotated[list[Row], Field(max_length=MOST_ROWS)]
Trades = Annotated[list[Trade], Field(max_length=MOST_TRADES)]
Incomes = Annotated[list[Income], Field(max_length=MOST_TRADES)]


class Unused(Given):
    """A row of a file that became no holding and no trade, or a cell that could not be read."""

    where: str
    why: str
    text: str


class Draft(Given):
    """Everything one version holds. The yes of a person covers all of it."""

    market: Market = MARKET
    plan: bool = False
    """A plan is not something you own: it never counts among your holdings."""
    rows: Rows
    cash: Amount = Decimal(0)
    trades: Trades = []
    income: Incomes = []
    targets: Targets = []
    limits: Limits = []
    unused: list[Unused] = []
    doubt: str = ""
    """Why the file could not be read without doubt, as a code."""
    holes: str = ""
    """Why holdings may be missing here altogether, as a code."""
    look_again: list[str] = []
    """What looked like a slip when this was read, for the question before saving."""
    as_of: date | None = None
    notes: list[str] = []
    sources: list[dict] = []
    """Where the rows came from, with the rights that go along with them."""

    @property
    def unmatched(self) -> list[Row]:
        return [r for r in self.rows if r.why]

    @property
    def unsure(self) -> str:
        """The reason code for "this may not be everything", or nothing."""
        if self.unmatched or any(t.why for t in self.trades):
            return "not_matched"
        return self.doubt

"""What a model in Ask may look up in the dated rule book: a rule, a sale after tax, the cost of a
trade. The same services answer that a person uses; only prices, saved holdings and files stay out.

Every reply names the minute it was asked at, so that a later check can ask again as of then.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from finbuzz.models.contracts import Tool

MOST_FACTS = 26
MOST_NOTES = 12
"""More than any of these services writes: a caution that is cut off is a wrong answer."""
MOST_PAGES = 3
Money = Decimal | None


class RuleAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(
        min_length=2, max_length=200, description="In the user's own words, such as: capital "
        "gains tax, is the market open tomorrow, STT on options"
    )  # fmt: skip
    on: date | None = Field(None, description="Only if the user names a day in the past")


class SaleAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "share", "equity_fund", "debt_fund", "gold", "gold_etf", "listed_bond", "foreign_fund",
        "unlisted_share",
    ] = Field("share", description="What is sold")  # fmt: skip
    quantity: Decimal = Field(gt=0, description="How many are sold. 1 if only whole amounts are "
                              "known")  # fmt: skip
    paid: Decimal = Field(gt=0, description="Price paid for one")
    bought: date | None = Field(
        None, description="Day of purchase. Empty only with after_months: bought today"
    )
    price: Money = Field(None, gt=0, description="Sale price of one")
    change_percent: Money = Field(None, gt=-100, description="Or how much more than paid, in "
                                  "percent; -8 for less")  # fmt: skip
    sold: date | None = Field(None, description="Day of sale. Empty: today")
    after_months: int | None = Field(None, ge=0, le=600, description="Or months after the purchase")
    other_short: Decimal = Field(Decimal(0), description="Other short-term gains of that year")
    other_long: Decimal = Field(Decimal(0), description="Other long-term gains of that year")
    top_rate: Money = Field(None, ge=0, le=100, description="Highest tax slab in percent, if named")
    income: Money = Field(None, ge=0, description="Other income of the year, if named")
    resident: bool | None = Field(None, description="Lives in India for tax. Only if named")


class CostAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: Decimal = Field(gt=0, description="Price of the first order, for one")
    quantity: int = Field(gt=0, le=10**9, description="Shares, or lots x lot size")
    exit_price: Money = Field(None, gt=0, description="Price of the second order, if named")
    segment: Literal["delivery", "intraday", "future", "option"] = Field(
        "delivery", description="delivery: kept overnight"
    )
    short: bool = Field(False, description="True if sold first")
    brokerage: Money = Field(None, ge=0, description="Fixed fee for one order, if named")


class _Book:
    """The market data of a question: rules and the list of holidays, and nothing else."""

    def rule(self, name: str, on: date | None = None) -> Any:
        from finbuzz.data import rulebook
        from finbuzz.services.saving import local_day

        return rulebook.value(name, on or local_day("IN"))

    def trading_days(self, start: date, end: date, *, market: str = "IN") -> Any:
        from finbuzz.data.contracts import DataGap, Listed

        found, lists = [], {}
        for number in range((end - start).days + 1):
            day = start + timedelta(number)
            if day.year not in lists:
                place = f"calendar.{market.lower()}"
                shut = self.rule(f"{place}.holidays", day).value
                try:
                    extra = self.rule(f"{place}.extra_days", day).value
                except DataGap:
                    extra = []
                lists[day.year] = set(shut), set(extra)
            shut, extra = lists[day.year]
            if str(day) in extra or (day.weekday() < 5 and str(day) not in shut):
                found.append(day)
        return Listed(found)

    def bars(self, *_: Any, **__: Any) -> Any:
        from finbuzz.data.contracts import DataGap

        raise DataGap("no_prices", "prices are not looked up here. Ask the user for the price")


class _Standing:
    """What a service needs of a run, where there is no person's data to read."""

    data = _Book()

    def own(self, what: str) -> None:
        return None


def _ask(service: str, given: dict) -> dict:
    from finbuzz.data.contracts import DataGap
    from finbuzz.services import saving
    from finbuzz.services.kit import CannotDo
    from finbuzz.services.registry import get

    held = get(service)
    asked_at = saving.now("IN").replace(second=0, microsecond=0)
    with saving.at_evening(asked_at):
        try:
            found = held.run(_Standing(), held.takes.model_validate(given))
        except ValidationError as why:
            missing = "; ".join(e["msg"].removeprefix("Value error, ") for e in why.errors())
            return {"asked_at": asked_at.isoformat(), "not_known": missing}
        except (CannotDo, DataGap) as why:
            return {"asked_at": asked_at.isoformat(), "not_known": str(why)}
    pages = [r.get("link", "") for r in found.data.get("rules", [])]
    hosts = list(dict.fromkeys(urlsplit(p).hostname for p in pages if p))[:MOST_PAGES]
    return {
        "asked_at": asked_at.isoformat(), "answer": found.headline,
        "facts": [f"{f.label}: {_shown(f)}" for f in found.facts[:MOST_FACTS]],
        "notes": list(found.notes[:MOST_NOTES]), **({"pages": hosts} if hosts else {}),
    }  # fmt: skip


def _shown(fact: Any) -> str:
    from finbuzz.services.words import show

    value = f"{show(fact.value, fact.unit)}"
    return f"{value} ({fact.how})" if fact.how else value


def market_rule(given: RuleAsk) -> dict:
    return _ask("data.rule", given.model_dump(exclude_none=True))


def sale_after_tax(given: SaleAsk) -> dict:
    return _ask("tax.if_i_sell", given.model_dump(exclude_none=True))


def trade_cost(given: CostAsk) -> dict:
    asked = given.model_dump(exclude_none=True)
    if (fee := asked.pop("brokerage", None)) is not None:
        asked["broker"] = {"flat": fee}
    return _ask("risk.true_cost", asked)


def _tool(name: str, does: str, takes: type[BaseModel], run: Callable[[Any], dict]) -> Tool:
    return Tool(name=name, does=does, takes=takes, run=run)


BOOK_TOOLS = (
    _tool("market_rule", "Indian rules on a day: income tax on gains, dividends, futures and "
          "options, transaction tax and charges, market hours and holidays, circuits, settlement, "
          "IPO limits, savings rates.", RuleAsk, market_rule),
    _tool("sale_after_tax", "Works out one purchase and its sale in India: gain, charges, income "
          "tax, what is left, and from which day it is taxed less. Only with the quantity, the "
          "price and the day of purchase that the user gave: ask for what is missing.",
          SaleAsk, sale_after_tax),
    _tool("trade_cost", "Every charge of a purchase and its sale in India and the price to break "
          "even, before income tax.", CostAsk, trade_cost),
)  # fmt: skip

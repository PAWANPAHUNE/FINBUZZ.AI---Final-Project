"""What is left if I sell: gain, tax, charges, and from which day the same sale is taxed less."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Self

from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.finance import tax
from finbuzz.finance.lots import VALUED
from finbuzz.finance.money import exact
from finbuzz.finance.tax import Asset
from finbuzz.services.kit import Answer, CannotDo, Context, Given, capability
from finbuzz.services.portfolio import book, shares_since
from finbuzz.services.portfolio.asked import ACCOUNT, OR_WHICH
from finbuzz.services.priced import priced
from finbuzz.services.risk.common import Percent, Positive
from finbuzz.services.risk.cost import BROKER
from finbuzz.services.risk.rates import Broker
from finbuzz.services.rows import Money
from finbuzz.services.saving import local_day
from finbuzz.services.tax import sale_sums as sums
from finbuzz.services.tax.person import ABROAD, person, resident_field, top_rate_field
from finbuzz.services.tax.sale_costs import Costs, Order, costs
from finbuzz.services.tax.sale_shown import Page, answer
from finbuzz.services.tax.trades import KINDS
from finbuzz.services.theses.store import Symbol

SERVICE = "Income, Bonds & Tax"
ON_EXCHANGE = ("share", "trust")
"""Bought and sold on one day, these are a business and no gain."""
RECENT = timedelta(14)
"""An older price is not today's."""


class IfSoldInput(Given):
    kind: Asset = Field("share", description=f"What you sell: {KINDS.replace('fund (you do not '
                        'know which: the dearest counts), ', '')}")  # fmt: skip
    symbol: Symbol | None = Field(
        None, description="Its exchange symbol, such as INFY. Only needed to look up a price or a "
        "saved portfolio"
    )  # fmt: skip
    quantity: Positive | None = Field(
        None, description="How many you sell. Empty with a portfolio: all of them"
    )
    paid: Positive | None = Field(
        None,
        description="Price you paid for one. Empty with a portfolio: your average cost. "
        "Empty for a share you would buy today: the last price",
    )
    bought: date | None = Field(
        None, description="Day you bought. Empty only with months after it: today"
    )
    price: Positive | None = Field(
        None, description="Price for one when you sell. Empty: the change below, or the last price"
    )
    change_percent: Decimal | None = Field(
        None, gt=-100, le=100_000, description="Instead of the price: how much more or less than "
        "you paid, in percent, such as 10 or -8"
    )  # fmt: skip
    sold: date | None = Field(None, description="Day you sell, also a later one. Empty: today")
    after_months: int | None = Field(
        None, ge=0, le=600, description="Instead of the day: months after the day you bought"
    )
    other_short: Decimal = Field(
        Decimal(0), ge=-Decimal("1e12"), le=Decimal("1e12"), description="Other short-term gains "
        "on shares and equity funds in the financial year of the sale, less losses, INR"
    )  # fmt: skip
    other_long: Decimal = Field(
        Decimal(0), ge=-Decimal("1e12"), le=Decimal("1e12"), description="Other long-term gains "
        "on shares and equity funds in that year, less losses, INR"
    )  # fmt: skip
    top_rate: Percent | None = top_rate_field()
    income: Money | None = Field(
        None, description="Your other income of that year, such as salary after the standard "
        "deduction, INR. With it the slabs of the new regime are worked through"
    )  # fmt: skip
    resident: bool | None = resident_field()
    value_2018: Positive | None = Field(
        None, description="Only if bought before February 2018: the highest price of one on 31 "
        "January 2018. Empty: looked up with the symbol"
    )  # fmt: skip
    broker: Broker | None = BROKER
    buying_charges: Money | None = Field(
        None, description="All charges of buying without the transaction tax, INR. Empty: worked "
        "out for shares and funds"
    )  # fmt: skip
    selling_charges: Money | None = Field(
        None, description="All charges of selling without the transaction tax, such as an exit "
        "load, INR. Empty: worked out for shares"
    )  # fmt: skip
    portfolio: str = OR_WHICH
    account: str = ACCOUNT

    @model_validator(mode="after")
    def _enough(self) -> Self:
        """What is missing in the form is said by the form: a refusal of the service itself counts
        as private, and an assistant would not learn what to add."""
        planned = self.after_months is not None
        if self.sold and planned:
            raise ValueError("enter the day you sell or the months after buying, not both")
        if self.price is not None and self.change_percent is not None:
            raise ValueError("enter the price or the change in percent, not both")
        if self.portfolio and not self.symbol:
            raise ValueError("enter the symbol of what you sell from the portfolio")
        if self.portfolio and not self.bought:
            raise ValueError("enter the day you bought these shares, because it decides the tax. "
                             "It is not read from the portfolio here")  # fmt: skip
        if not self.bought and not planned:
            raise ValueError("enter the day you bought, because it decides the tax. If you would "
                             "buy today, enter today")  # fmt: skip
        if self.price is None and self.change_percent is None and not self.symbol:
            raise ValueError("enter the price you sell at, or the change in percent")
        return self


@capability(
    id="tax.if_i_sell", service=SERVICE, title="What is left if I sell",
    does="Gain, tax, charges and what is left if you sell shares, funds, gold or bonds on a day, "
    "also a later one, and from which day the same sale is taxed less",
    items=("N-45",), private=True,
    example={"symbol": "INFY", "quantity": 100, "paid": 1500, "bought": "2026-02-02",
             "price": 1650, "resident": True},
)  # fmt: skip
def if_i_sell(ctx: Context, given: IfSoldInput) -> Answer:
    today = local_day("IN")
    if given.resident is False:
        raise CannotDo(ABROAD.rstrip("."), "not_resident")
    quantity, paid, notes = _held(ctx, given, today)
    bought, sold = _days(given, today)
    price, said = _price(ctx, given, paid, today)
    law = sums.Ahead(ctx, today)
    ctx.own("what you entered")
    order = Order(given.kind, quantity, paid, price, bought, sold, given.broker,
                  given.buying_charges, given.selling_charges)  # fmt: skip
    cost = costs(ctx, law, order, today)
    own = person(law, given.top_rate, given.resident, min(sold, today))
    others = sums.Others(
        Fraction(given.other_short), Fraction(given.other_long),
        own.rate if given.income is None or given.top_rate is not None else None,
        None if given.income is None else Fraction(given.income),
    )  # fmt: skip
    then, more = _value_2018(ctx, given, bought)
    one = _piece(order, cost)
    try:
        now = sums.taxed(law, given.kind, one, others, then)
        later = sums.later_days(law, given.kind, one, now, others, then)
    except tax.NotCovered as problem:
        raise CannotDo(str(problem), "not_covered") from None
    page = Page(order, cost, now, later, law, own, others, today, [*notes, *said, *more],
                sums.first_long_day(law, given.kind, one),
                "" if given.bought else "today, because you gave no other day")  # fmt: skip
    return answer(page)


def _piece(order: Order, cost: Costs) -> object:
    return sums.piece(
        order.kind, Fraction(order.quantity), order.bought, order.sold,
        proceeds=Fraction(order.price * order.quantity), expenses=Fraction(cost.selling),
        cost=Fraction(order.paid * order.quantity + cost.buying), stt=Fraction(cost.stt),
    )  # fmt: skip


def _held(ctx: Context, given: IfSoldInput, today: date) -> tuple[Decimal, Decimal, list[str]]:
    """How many and at which cost: entered, or from a saved portfolio."""
    if not given.portfolio:
        if given.quantity and not given.paid and given.symbol and given.bought in (None, today):
            paid, day = _last_close(ctx, given.symbol, today)
            return given.quantity, paid, [f"You buy at the last close, of {day:%d %b %Y}."]
        if given.quantity is None or given.paid is None:
            raise CannotDo("enter how many you sell and what you paid for one, or choose a saved "
                           "portfolio", "what_is_sold")  # fmt: skip
        return given.quantity, given.paid, []
    held = book.load(ctx, given.portfolio, account=given.account)
    found = [p for p in held.positions if p.symbol == given.symbol]
    if held.market != "IN" or not found:
        raise CannotDo(f"{given.symbol} is not in this portfolio of Indian holdings", "not_held")
    one = found[0]
    if one.symbol in held.unknown_count:
        raise CannotDo(f"{one.symbol}: {shares_since.NOT_READ}. Enter how many you sell and what "
                       "you paid for one, without a portfolio", shares_since.UNSURE)  # fmt: skip
    quantity = given.quantity or one.quantity
    if quantity > one.quantity:
        raise CannotDo(f"the portfolio holds {one.quantity:f} of {given.symbol}, fewer than you "
                       "want to sell", "too_many")  # fmt: skip
    if (paid := given.paid or one.average_cost) is None:
        raise CannotDo("the portfolio has no cost for it. Enter what you paid", "no_cost")
    notes = [] if given.paid else [
        "The cost is the average of your portfolio. The law counts the shares you bought first as "
        "sold first, so with several purchases enter their own price and day."
    ]  # fmt: skip
    return quantity, paid, notes


def _days(given: IfSoldInput, today: date) -> tuple[date, date]:
    bought = given.bought or today
    sold = given.sold or today
    if given.after_months is not None:
        year, month = divmod(bought.year * 12 + bought.month - 1 + given.after_months, 12)
        last = calendar.monthrange(year, month + 1)[1]
        sold = date(year, month + 1, min(bought.day, last))
    if sold < bought:
        raise CannotDo("the day you sell is before the day you bought", "days_in_order")
    if sold == bought and given.kind in ON_EXCHANGE:
        raise CannotDo(
            "bought and sold on one day it is intraday trading, taxed as a business and not as a "
            "gain. Ask Market rule on a day for “intraday tax”, or enter another day", "same_day",
        )  # fmt: skip
    return bought, sold


def _price(
    ctx: Context, given: IfSoldInput, paid: Decimal, today: date
) -> tuple[Decimal, list[str]]:
    if given.price is not None:
        return given.price, []
    if given.change_percent is not None:
        return paid * (1 + given.change_percent / 100), []
    price, day = _last_close(ctx, given.symbol or "", min(given.sold or today, today))
    return price, [f"The price is the last close, of {day:%d %b %Y}."]


def _last_close(ctx: Context, symbol: str, end: date) -> tuple[Decimal, date]:
    bars = priced(ctx.data.bars(symbol, end - RECENT, end, adjusted=False))
    return exact(str(round(bars.last.close, 2))), bars.last.day


def _value_2018(
    ctx: Context, given: IfSoldInput, bought: date
) -> tuple[Fraction | None, list[str]]:
    """The highest price of the last trading day up to 31 January 2018, as it was then."""
    if not sums.needs_2018(given.kind, bought):
        return None, []
    if given.value_2018:
        return Fraction(given.value_2018), []
    if given.symbol and given.kind in ("share", "trust"):
        try:
            bars = ctx.data.bars(given.symbol, date(2018, 1, 1), VALUED, adjusted=False)
        except DataGap:
            pass
        else:
            high = round(bars.last.high, 2)
            return Fraction(exact(str(high))), [
                f"Its highest price of {bars.last.day:%d %b %Y} was looked up: {high:.2f}, as it "
                "was then. If the company has split its shares or given a bonus since, enter the "
                "price for one of today's shares."
            ]  # fmt: skip
    return None, []

"""What a trade costs, and the price that only pays the costs back."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance.charges import break_even
from finbuzz.services.kit import Answer, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market, Positive, fits
from finbuzz.services.risk.rates import (
    Broker,
    Segment,
    Tariff,
    TypedRates,
    TypedUsRates,
    price_step,
    tariff,
)
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

STEP = Field(
    None, gt=0, le=100, description="Smallest price step on the exchange. Left out, it is looked up"
)
US_RATES = Field(None, description="US only: the two fees on a sale. Left out, the rule book")
RATES = Field(None, description="Your own rates in percent. Left out, the rule book is used")
BROKER = Field(None, description="Your broker's charges. Left out, brokerage counts as zero")


class CostInput(Given):
    price: Positive = Field(description="Price of the first order, for one share")
    quantity: int = Field(gt=0, le=10**9, description="Number of shares (lots x lot size)")
    exit_price: Positive | None = Field(None, description="Price of the second order, if you know")
    segment: Segment = Field(
        "delivery", description="delivery: kept overnight. intraday: closed the same day"
    )
    short: bool = Field(False, description="Tick if you sell first and buy back later")
    etf: bool | None = Field(
        None, description="Whether it is an ETF. Its securities transaction tax is far lower"
    )
    market: Market = MARKET
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES
    us_rates: TypedUsRates | None = US_RATES
    day: date | None = Field(None, description="Day of the trade; empty for today")
    price_step: Decimal | None = STEP


@capability(
    id="risk.true_cost", service=SERVICE, title="True cost of a trade",
    does="Total charges when you buy and sell shares: brokerage, transaction tax, stamp duty, GST "
    "and the rest, and the price you need just to break even",
    items=("N-15",),
    example={"price": 1500, "quantity": 100, "exit_price": 1600, "broker": {"flat": 20}},
)  # fmt: skip
def true_cost(ctx: Context, given: CostInput) -> Answer:
    day = given.day or local_day(given.market)
    held = tariff(
        ctx, given.market, given.segment, given.broker, given.rates, given.us_rates, day,
        etf=given.etf,
    )  # fmt: skip
    first, second = ("sell", "buy") if given.short else ("buy", "sell")
    try:
        even, more = _even(ctx, given, held, day)
    except ValueError as problem:
        raise fits(problem) from None
    leave = given.exit_price or even
    opening, closing = (
        held.bill(first, given.price, given.quantity), held.bill(second, leave, given.quantity)
    )  # fmt: skip
    both, money = opening.plus(closing), MONEY[given.market]
    gross = (leave - given.price) * given.quantity * (-1 if given.short else 1)
    facts = [
        Fact(label="Break-even price", value=float(even), unit=money,
             how="first price step at which the result after all charges is not negative"),
        Fact(label="Move needed", value=round(float(abs(even / given.price - 1) * 100), 3),
             unit="%"),
        Fact(label="All charges", value=float(both.total), unit=money, how="both orders together"),
        Fact(label="Charges of the traded value", unit="%", how="charges / first order",
             value=round(float(both.total / (given.price * given.quantity) * 100), 3)),
    ]  # fmt: skip
    if given.exit_price:
        facts += [
            Fact(label="Result before charges", value=float(gross), unit=money),
            Fact(label="Result after charges", value=float(gross - both.total), unit=money),
        ]
    facts += held.facts
    return Answer(
        headline=f"You break even at {show(float(even), money)}; "
        f"the charges are {show(float(both.total), money)}.",
        facts=facts,
        tables=[
            Table(
                title="Charges", columns=["Charge", "First order", "Second order", "Together"],
                units=["", money, money, money],
                rows=[
                    [n, float(opening.lines.get(n, 0)), float(closing.lines.get(n, 0)), float(v)]
                    for n, v in both.lines.items()
                ],
            )
        ],
        notes=[*held.notes, *more, *_exercise(ctx, given, day),
               "Income tax on a profit is not included."],
        data={"break_even": even, "charges": both.total, "net": gross - both.total,
              "lines": both.lines},
        market=given.market, as_of=day, status="partial" if held.missing else "ok",
        reason_code="charges_missing" if held.missing else "",
    )  # fmt: skip


def _even(ctx: Context, given: CostInput, held: Tariff, day: date) -> tuple[Decimal, list[str]]:
    """The break-even price on a step the exchange accepts, whichever price it goes by.

    The step belongs to a share for a whole month, so near a border it can be that of the entry
    or that of the break-even price. A price on the coarser one is right in both cases.
    """

    def look(price: Decimal) -> tuple[Decimal, list[str]]:
        return price_step(ctx, given.market, given.segment, price, given.price_step, day)

    def find(step: Decimal) -> Decimal:
        return break_even(
            given.price, given.quantity, lambda side, p: held.bill(side, p, given.quantity),
            tick=step, short=given.short,
        )  # fmt: skip

    step, notes = look(given.price)
    even = find(step)
    other, _ = look(even)
    if other == step:
        return even, notes
    said = (f"The entry and the break-even price have different price steps, so the coarser one "
            f"counts: {max(step, other):f}.")  # fmt: skip
    return (find(other) if other > step else even), [*notes, said]


def _exercise(ctx: Context, given: CostInput, day: date) -> list[str]:
    """The tax on an option that is exercised falls on another amount, so it is only named."""
    if given.segment != "option" or given.market != "IN":
        return []
    try:
        rate = f", {ctx.data.rule('stt.option.exercise', day).value}% of the amount in the money"
    except DataGap:
        rate = ""
    return [f"If a bought option is exercised at expiry, the buyer pays STT for that{rate}. It is "
            "not in this sheet, which counts a second order."]  # fmt: skip

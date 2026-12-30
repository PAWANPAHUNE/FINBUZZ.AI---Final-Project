"""Fixed formulas for the two sums that a model is most likely to set up wrongly."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from finbuzz.finance import loans, returns
from finbuzz.services.kit import Answer, Context, Fact, Given, Table, capability
from finbuzz.services.words import show


class LoanInput(Given):
    amount: float = Field(gt=0, le=1e12, description="Money borrowed, in rupees")
    yearly_rate: float = Field(ge=0, le=60, description="Interest each year in percent")
    months: int = Field(ge=1, le=600, description="Number of monthly payments")


@capability(
    id="sums.loan", service="Personal Finance & Retirement", title="Loan payment",
    does="Monthly payment, total interest and yearly balance of a loan with equal payments",
    items=(), example={"amount": 5000000, "yearly_rate": 8.5, "months": 240},
)  # fmt: skip
def loan(ctx: Context, given: LoanInput) -> Answer:
    plan = loans.schedule(given.amount, given.yearly_rate / 100, given.months)
    paid = sum(p.payment for p in plan)
    years = [p for p in plan if p.month % 12 == 0 or p.month == given.months]
    return Answer(
        headline=f"The payment is {show(plan[0].payment, 'INR')} a month.",
        facts=[
            Fact(label="Monthly payment", value=round(plan[0].payment, 2), unit="INR",
                 how="amount x r x (1+r)^n / ((1+r)^n - 1), r = yearly rate / 12"),
            Fact(label="Total interest", value=round(paid - given.amount, 2), unit="INR"),
            Fact(label="Total paid", value=round(paid, 2), unit="INR"),
        ],
        tables=[
            Table(
                title="Balance at the end of each year",
                columns=["Month", "Interest so far", "Balance"], units=["", "INR", "INR"],
                rows=[
                    [p.month, round(sum(q.interest for q in plan[: p.month]), 2),
                     round(p.balance, 2)]
                    for p in years
                ],
            )
        ],
        notes=["The last payment is adjusted by a few paise so the balance ends at zero."],
    )  # fmt: skip


class SipInput(Given):
    monthly: float = Field(gt=0, le=1e10, description="Rupees put in each month")
    yearly_return: float = Field(ge=-50, le=60, description="Assumed return each year in percent")
    months: int = Field(ge=1, le=720, description="Number of monthly investments")
    yearly_step_up: float = Field(0, ge=0, le=100, description="Raise the amount each year, in %")
    when: Literal["start", "end"] = Field("start", description="Pay at the start or end of a month")
    rate_kind: Literal["effective", "nominal"] = Field(
        "effective",
        description="effective: 12% means 12% after a year. nominal: 12% means 1% each month",
    )


def _assumes(given: SipInput) -> str:
    """Two readings of one question give two answers, so the one that was taken is named."""
    rate, twelfth = show(given.yearly_return, "%"), show(given.yearly_return / 12, "%")
    if given.rate_kind == "effective":
        means = f"{rate} is what one year gives in all, not {twelfth} each month"
    else:
        means = f"{rate} a year is read as {twelfth} each month"
    return f"Paid at the {given.when} of each month. {means}. You can choose both differently."


@capability(
    id="sums.sip", service="Mutual Funds, ETFs & Gold", title="Monthly investment (SIP)",
    does="What a fixed monthly investment grows to at an assumed return", items=(),
    example={"monthly": 10000, "yearly_return": 12, "months": 120},
)  # fmt: skip
def sip(ctx: Context, given: SipInput) -> Answer:
    grown = returns.sip_value(
        given.monthly, given.yearly_return / 100, given.months,
        step_up=given.yearly_step_up / 100, at_start=given.when == "start",
        effective=given.rate_kind == "effective",
    )  # fmt: skip
    return Answer(
        headline=f"{show(round(grown.paid), 'INR')} put in could become "
        f"{show(round(grown.value), 'INR')}, if the return holds.",
        facts=[
            Fact(label="Value at the end", value=round(grown.value, 2), unit="INR"),
            Fact(label="Money put in", value=round(grown.paid, 2), unit="INR"),
            Fact(label="Growth", value=round(grown.value - grown.paid, 2), unit="INR"),
            Fact(label="Monthly rate used", value=round(grown.monthly_rate * 100, 6), unit="%",
                 how="(1 + yearly)^(1/12) - 1" if given.rate_kind == "effective"
                 else "yearly / 12"),
            Fact(label="Not taken off", value="tax, exit load and the cost of the fund"),
        ],
        notes=[
            _assumes(given),
            "The return is your assumption. Real returns change every month and can be negative.",
            "Tax, exit load and fund cost are not taken off.",
        ],
    )  # fmt: skip

"""The commission plan of a fund against its direct plan, in rupees, with your own payments."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from pydantic import Field

from finbuzz.finance.returns import cagr, years_between
from finbuzz.services.funds.common import (
    FUND_HELP,
    SERVICE,
    Fund,
    day_of,
    fund,
    growth_only,
    percent,
    values,
)  # fmt: skip
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

LONGEST = 40
LONG_BREAK = 10
"""Days without a value that holidays can explain."""


class Payment(Given):
    day: date = Field(description="The day of the payment")
    amount: Money = Field(gt=0, description="Money put in, in rupees")


PAYMENTS = rows_of(Payment, "day", "amount")


class PlansInput(Given):
    commission_plan: str = Field(
        min_length=3, max_length=200, description=f"The plan you hold. {FUND_HELP}"
    )
    direct_plan: str = Field(
        min_length=3, max_length=200, description="The direct plan of the same fund and the same "
        "option. " + FUND_HELP
    )  # fmt: skip
    payments: PAYMENTS = lines(
        "What you put in, one payment on each line, as: 2021-04-05, 5000. Or use the three boxes "
        "below", 600
    )  # fmt: skip
    since: date | None = Field(None, description="First day, for the next two boxes")
    once: Money | None = Field(None, gt=0, description="Money put in on that day, in rupees")
    monthly: Money | None = Field(None, gt=0, description="Money put in every month from then on")
    years_more: int | None = Field(
        None, ge=1, le=LONGEST, description="How many more years you want to keep it, to see what "
        "the same gap would cost by then"
    )  # fmt: skip
    same_fund: bool = Field(
        False, description="Tick it if both are the same fund although their names differ"
    )


@capability(
    id="funds.plans", service=SERVICE, title="Direct against regular plan",
    does="What the commission in your plan has cost you in rupees, and what it will cost if the "
    "gap stays", items=("N-33", "X-AF-9"), private=True,
    example={"commission_plan": "122640", "direct_plan": "122639", "since": "2021-01-01",
             "monthly": 10000, "years_more": 15},
)  # fmt: skip
def plans(ctx: Context, given: PlansInput) -> Answer:
    today = local_day("IN")
    mine, direct = fund(ctx, given.commission_plan), fund(ctx, given.direct_plan)
    _same(mine, direct, given.same_fund)
    begin = _first_day(given, today)
    held = [values(ctx, f.number, begin, today) for f in (mine, direct)]
    if (late := day_of(held[1], 0)) > begin and day_of(held[0], 0) < late:
        raise CannotDo(
            f"the direct plan has no value before {late:%d %b %Y}, and your money went in on "
            f"{begin:%d %b %Y}. Enter payments from that day on", "no_direct_value",
        )  # fmt: skip
    if (gap_days := (max(late, day_of(held[0], 0)) - begin).days) > LONG_BREAK:
        raise CannotDo(
            f"there is no value of a plan before {begin + timedelta(gap_days):%d %b %Y}, and your "
            f"money went in on {begin:%d %b %Y}. Enter payments from that day on", "no_value",
        )  # fmt: skip
    table = pd.concat(held, axis=1, join="inner").dropna()
    if len(table) < 2:
        raise CannotDo("the two plans have no days in common")
    ctx.own("the payments you entered")
    paid = _payments(given, table)
    units = [sum(a / float(table.iloc[at, n]) for at, a in paid) for n in (0, 1)]
    ends = [u * float(table.iloc[-1, n]) for n, u in enumerate(units)]
    whole, cost = sum(a for _, a in paid), ends[1] - ends[0]
    first, last = day_of(table, 0), day_of(table, -1)
    years = years_between(first, last)
    if years < 1:
        raise CannotDo("the plans must be compared over at least one year", "too_short")
    rates = [cagr(float(table.iloc[0, n]), float(table.iloc[-1, n]), years) for n in (0, 1)]
    gap = (1 + rates[1]) / (1 + rates[0]) - 1
    odd = cost < 0
    return Answer(
        headline=(
            f"The commission plan has cost you {show(round(cost, 2), 'INR')} up to "
            f"{last:%d %b %Y}: {show(round(ends[0], 2), 'INR')} instead of "
            f"{show(round(ends[1], 2), 'INR')}." if not odd else
            "The plan you called direct did worse than the other one. They may be mixed up."
        ),
        facts=[
            Fact(label="Cost of the commission so far", value=round(cost, 2), unit="INR",
                 how="worth in the direct plan - worth in your plan"),
            Fact(label="Paid in", value=round(whole, 2), unit="INR"),
            Fact(label="Worth in your plan", value=round(ends[0], 2), unit="INR",
                 how="units bought on each day x last value"),
            Fact(label="Worth in the direct plan", value=round(ends[1], 2), unit="INR"),
            Fact(label="Gap a year", value=percent(gap), unit="%",
                 how="growth of the direct plan / growth of yours, a year"),
        ],
        tables=[
            Table(title="The two plans", columns=["Plan", "Return a year", "Worth"],
                  units=["", "%", "INR"],
                  rows=[[f.name, percent(r), round(e, 2)]
                        for f, r, e in zip((mine, direct), rates, ends, strict=True)]),
            *_later(given, ends[0], gap),
        ],
        charts=[_chart(table, paid)],
        notes=[
            f"Return a year counts from {first:%d %b %Y} to {last:%d %b %Y} for both plans.",
            "To move into the direct plan is a sale and a new purchase: tax on the gain and an "
            "exit load may be due. The tax page works out the gain.",
            "In a direct plan nobody advises you. Whether advice you got was worth this sum, only "
            "you can say.",
        ],
        data={"cost": cost, "paid": whole, "mine": ends[0], "direct": ends[1], "gap": gap},
        status="partial" if odd else "ok", reason_code="plans_mixed_up" if odd else "",
        as_of=last, market="IN",
    )  # fmt: skip


def _same(mine: Fund, direct: Fund, sure: bool) -> None:
    for held in (mine, direct):
        growth_only(held)
    if mine.number == direct.number:
        raise CannotDo("both are the same plan")
    if direct.said.plan != "direct":
        raise CannotDo(f"{direct.name} is not called a direct plan. Enter its direct plan",
                       "not_direct")  # fmt: skip
    if mine.said.plan == "direct":
        raise CannotDo(f"{mine.name} is a direct plan already: no commission is taken from it",
                       "is_direct")  # fmt: skip
    if mine.said.base != direct.said.base and not sure:
        raise CannotDo(
            f"these look like two funds: {mine.name} and {direct.name}. Tick 'same fund' if they "
            "are one", "two_funds",
        )  # fmt: skip


def _first_day(given: PlansInput, today: date) -> date:
    short = (given.since, given.once or given.monthly)
    if bool(given.payments) == any(short) or (any(short) and not all(short)):
        raise CannotDo("enter your payments, or a first day with a sum put in once or every month")
    begin = min(p.day for p in given.payments) if given.payments else given.since
    if begin >= today or any(p.day > today for p in given.payments):
        raise CannotDo("a payment lies in the future")
    return begin


def _payments(given: PlansInput, table: pd.DataFrame) -> list[tuple[int, float]]:
    """The place of the value each payment got: that of its day or the next one."""
    index = pd.DatetimeIndex(table.index)
    asked: list[tuple[pd.Timestamp, float]] = [
        (pd.Timestamp(p.day), float(p.amount)) for p in given.payments
    ]
    if given.since:
        first = pd.Timestamp(given.since)
        if given.once:
            asked.append((first, float(given.once)))
        months = 0
        while given.monthly and (day := first + pd.DateOffset(months=months)) < index[-1]:
            asked.append((day, float(given.monthly)))
            months += 1
    places = [(int(index.searchsorted(day)), amount) for day, amount in asked]
    if any(at >= len(index) for at, _ in places):
        raise CannotDo("the last payment has no value of the fund yet")
    return places


def _later(given: PlansInput, worth: float, gap: float) -> list[Table]:
    """Growth is left out on purpose: the gap takes the same part of any growth."""
    if not given.years_more or gap <= 0:
        return []
    part = 1 - 1 / (1 + gap) ** given.years_more
    return [Table(
        title="If the gap stays and you put in nothing more",
        columns=["More years", "Part of the end sum that is lost", "Of what you have now"],
        units=["", "%", "INR"], rows=[[given.years_more, percent(part), round(worth * part, 2)]],
    )]  # fmt: skip


def _chart(table: pd.DataFrame, paid: list[tuple[int, float]]) -> Chart:
    bought = pd.DataFrame(0.0, index=table.index, columns=[0, 1])
    for at, amount in paid:
        for n in (0, 1):
            bought.iloc[at, n] += amount / float(table.iloc[at, n])
    worth = bought.cumsum().to_numpy() * table.to_numpy()
    gap = pd.Series(worth[:, 1] - worth[:, 0], index=table.index).resample("ME").last().dropna()
    return Chart(title="Cost of the commission over time", kind="area",
                 x=[d.date() for d in gap.index], unit="INR",
                 series={"Cost so far": [round(v, 2) for v in gap]})  # fmt: skip

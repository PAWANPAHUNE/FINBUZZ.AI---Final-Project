"""PPF, EPF and NPS year by year, at rates that are named, and what they are worth in today's
money."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import numpy as np
from pydantic import Field

from finbuzz.data.contracts import DataGap, Rule
from finbuzz.finance import goals
from finbuzz.services.goals.common import PRICES, SERVICE, money
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money
from finbuzz.services.saving import local_day
from finbuzz.services.tax.law import title
from finbuzz.services.words import show

NPS_SWING = 8


class SchemesInput(Given):
    years: int = Field(ge=1, le=45, description="How many years to look ahead")
    prices_rise: Decimal = Field(
        Decimal(PRICES), ge=-5, le=30, description="Rise of prices a year you assume, in percent"
    )
    ppf_balance: Money | None = Field(None, description="PPF: balance now. Empty: no PPF")
    ppf_yearly: Money = Field(Decimal(0), description="PPF: what you put in each year from April")
    ppf_now: Money = Field(
        Decimal(0), description="PPF: what you will still put in before the end of this March"
    )
    ppf_monthly: bool = Field(
        False, description="PPF: tick it if you pay every month and not all at once in April"
    )
    ppf_ends: date | None = Field(None, description="PPF: the day it matures")
    ppf_rate: Percent | None = Field(
        None, description="PPF: rate you assume, in percent. Empty: today's rate"
    )
    epf_balance: Money | None = Field(None, description="EPF: balance now. Empty: no EPF")
    epf_pay: Money | None = Field(
        None, gt=0, description="EPF: your monthly basic pay with dearness allowance"
    )
    epf_raise: Percent = Field(
        Decimal(0), description="EPF: by how much your pay rises each April, in percent"
    )
    epf_full_pay: bool = Field(
        False, description="EPF: tick it if the 12% is taken from your full pay and not only up to "
        "the legal ceiling. Your pay slip shows it"
    )  # fmt: skip
    epf_no_pension: bool = Field(
        False, description="EPF: tick it if you are not in the pension scheme EPS"
    )
    epf_extra: Money = Field(
        Decimal(0), description="EPF: what you pay each month of your own will (VPF)"
    )
    epf_rate: Percent | None = Field(
        None, description="EPF: rate you assume, in percent. Empty: the last declared one"
    )
    nps_balance: Money | None = Field(None, description="NPS: balance now. Empty: no NPS")
    nps_monthly: Money = Field(Decimal(0), description="NPS: what goes in each month")
    nps_grows: Decimal | None = Field(
        None, ge=-20, le=30, description="NPS: growth a year you assume, in percent. It has no "
        "fixed rate, so Finbuzz does not choose one"
    )  # fmt: skip
    nps_swings: Decimal = Field(
        Decimal(NPS_SWING), ge=0, le=60, description="NPS: how much a year may differ from that"
    )
    nps_pension_part: Percent | None = Field(
        None, description="NPS: part that buys a pension, in percent. Empty: the least the law asks"
    )
    nps_pension_rate: Percent | None = Field(
        None, description="NPS: yearly pension for each 100 rupees, as an insurer quotes it"
    )


@dataclass(frozen=True)
class Made:
    name: str
    years: list[goals.Year]
    rate: str


@capability(
    id="goals.schemes", service=SERVICE, title="PPF, EPF and NPS ahead",
    does="The balance of PPF, EPF and NPS year by year at rates you choose, the pension NPS would "
    "buy, and all of it in today's money", items=("N-49", "X-AF-15"), private=True,
    example={"years": 20, "ppf_balance": 600000, "ppf_yearly": 150000, "epf_balance": 900000,
             "epf_pay": 80000, "epf_raise": 6, "nps_balance": 300000, "nps_monthly": 5000,
             "nps_grows": 9, "nps_pension_rate": 6},
)  # fmt: skip
def schemes(ctx: Context, given: SchemesInput) -> Answer:
    today = local_day("IN")
    start = _next_month(today)
    ends = date(start.year + given.years, start.month, 1)
    ctx.own("the balances and payments you entered")
    book = _Book(ctx)
    made: list[Made] = []
    notes: list[str] = []
    if given.ppf_balance is not None or given.ppf_yearly or given.ppf_now:
        made.append(_ppf(book, given, today, start, ends, notes))
    if given.epf_balance is not None or given.epf_pay:
        made.append(_epf(book, given, today, start, notes))
    nps = _nps(book, given, today, notes) if given.nps_balance is not None or given.nps_monthly \
        else None  # fmt: skip
    if not made and nps is None:
        raise CannotDo("enter at least one: PPF, EPF or NPS")
    fixed = sum(m.years[-1].balance for m in made)
    whole = fixed + (nps.middle if nps else 0)
    prices = (1 + float(given.prices_rise) / 100) ** given.years
    return Answer(
        headline=f"In {given.years} years about {show(money(whole), 'INR')} would be there, like "
        f"{show(money(whole / prices), 'INR')} today, if the rates hold.",
        facts=[
            Fact(label="All together at the end", value=money(whole), unit="INR",
                 how="PPF + EPF + the middle outcome of NPS"),
            Fact(label="The same in today's money", value=money(whole / prices), unit="INR",
                 how="divided by the rise of prices"),
            *(Fact(label=f"{m.name} at the end", value=money(m.years[-1].balance), unit="INR")
              for m in made),
            *(nps.facts() if nps else []),
        ],
        tables=[
            Table(title="How it was worked out", columns=["Scheme", "Rate", "Put in", "Interest"],
                  units=["", "", "INR", "INR"],
                  rows=[[m.name, m.rate, money(sum(y.paid for y in m.years)),
                         money(sum(y.interest for y in m.years))] for m in made]),
            *(Table(title=f"{m.name} by year", columns=["Until", "Put in", "Interest", "Balance"],
                    units=["", "INR", "INR", "INR"],
                    rows=[[y.ends, money(y.paid), money(y.interest), money(y.balance)]
                          for y in m.years]) for m in made),
            book.table(),
        ],
        charts=[_chart(made)] if made else [],
        notes=[
            "The government sets the rates of PPF and EPF anew again and again. Twenty years ago "
            "they were not what they are today, so take this as a sum and not as a promise.",
            *notes, *book.notes(),
        ],
        data={"ends": whole, "today": whole / prices,
              **{m.name.lower(): m.years[-1].balance for m in made},
              **({"nps": nps.middle} if nps else {})},
        as_of=today, market="IN",
    )  # fmt: skip


class _Book:
    """The dated rules that were used."""

    def __init__(self, ctx: Context) -> None:
        self._data, self.used = ctx.data, {}

    def __call__(self, name: str, on: date) -> float:
        return float(self.rule(name, on).value)

    def rule(self, name: str, on: date) -> Rule:
        rule = self._data.rule(name, on)
        self.used[name] = rule
        return rule

    def last(self, name: str, on: date) -> Rule:
        """The rate of a running year is often declared late. Then the year before counts."""
        for year in range(4):
            try:
                return self.rule(name, on.replace(year=on.year - year, day=1))
            except DataGap:
                continue
        raise CannotDo(f"no rate is known for {title(name)}. Enter one", "no_rate")

    def table(self) -> Table:
        return Table(
            title="Rules that were used",
            columns=["Rule", "Value", "Unit", "From", "Verified", "Page"],
            rows=[[title(r.name), str(r.value), r.unit, r.start, r.verified, r.link]
                  for r in self.used.values()],
        )  # fmt: skip

    def notes(self) -> list[str]:
        names = ", ".join(sorted({title(r.name) for r in self.used.values() if not r.verified}))
        return [f"Not verified against the official page: {names}."] if names else []


def _next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def _this_year(balance: float, rate: float, today: date) -> tuple[float, float, float]:
    """The balance to start with, the interest since April that is still to come, and the interest
    already put into that balance. Both schemes add it on 31 March, and the way ahead begins next
    month: in March that is after it was added."""
    months = (today.month - 4) % 12 + 1
    interest = balance * rate / 1200 * months
    return (balance + interest, 0.0, interest) if months == 12 else (balance, interest, 0.0)


def _said(added: float) -> str:
    return f" {show(round(added), 'INR')} of it is added on 31 March." if added else ""


def _ppf(
    book: _Book, given: SchemesInput, today: date, start: date, ends: date, notes: list[str]
) -> Made:  # fmt: skip
    most = book("ppf.most_a_year", today)
    if max(float(given.ppf_yearly), float(given.ppf_now)) > most:
        raise CannotDo(f"PPF takes at most {show(most, 'INR')} in a financial year", "above_limit")
    rate, said = _rate(book, "ppf.interest", given.ppf_rate, today)
    balance, earned, added = _this_year(float(given.ppf_balance or 0), rate, today)
    last = date(ends.year - (ends.month == 1), (ends.month - 2) % 12 + 1, 1)
    years = goals.ppf(
        balance, start, last, float(given.ppf_yearly), rate, monthly=given.ppf_monthly,
        now=float(given.ppf_now), earned=earned,
    )  # fmt: skip
    day = int(book("ppf.counts_from_day", today))
    notes.append(f"PPF is worked out for money that arrives before the {day}th of the month. Later "
                 "money earns nothing for that month.")  # fmt: skip
    if earned or added:
        notes.append("Interest since April is counted on today's PPF balance. If you put money in "
                     "after April, it is a little less." + _said(added))  # fmt: skip
    if given.ppf_ends is None:
        notes.append("Enter the day your PPF matures, to see whether it must be made longer.")
    elif given.ppf_ends < ends:
        longer = int(book("ppf.longer_by", today))
        notes.append(
            f"Your PPF matures on {given.ppf_ends:%d %b %Y}. To go on paying in, it must be made "
            f"longer by {longer} years at a time, within a year of that day."
        )
    return Made("PPF", years, said)


def _rate(book: _Book, name: str, typed: Decimal | None, today: date) -> tuple[float, str]:
    if typed is not None:
        return float(typed), f"{typed:g}% (yours)"
    rule = book.last(name, today)
    return float(rule.value), f"{float(rule.value):g}% (from {rule.start:%b %Y})"


def _epf(book: _Book, given: SchemesInput, today: date, start: date, notes: list[str]) -> Made:
    rate, said = _rate(book, "epf.interest", given.epf_rate, today)
    balance, earned, added = _this_year(float(given.epf_balance or 0), rate, today)
    pay = float(given.epf_pay or 0)
    share, pension = book("epf.share", today), book("epf.pension_share", today)
    ceiling = book("epf.pay_ceiling", today)
    if not pay:
        notes.append("Without your pay the EPF balance only earns interest: nothing is added.")

    def shares(now: float) -> goals.Shares:
        return goals.epf_shares(now, share, pension, ceiling, on_full_pay=given.epf_full_pay,
                                in_pension=not given.epf_no_pension)  # fmt: skip

    years = goals.epf(balance, start, given.years * 12, pay, float(given.epf_raise) / 100, rate,
                      shares, float(given.epf_extra), earned)  # fmt: skip
    if pay:
        now = shares(pay)
        notes.append(
            f"EPF each month now: {show(round(now.own, 2), 'INR')} from you, "
            f"{show(round(now.fund, 2), 'INR')} from the employer into your balance and "
            f"{show(round(now.pension, 2), 'INR')} into the pension scheme, which is not in your "
            f"balance. The ceiling of {show(ceiling, 'INR')} is taken as it is today."
        )
    free = book("epf.own_payments_free_up_to", today)
    if (shares(pay).own + float(given.epf_extra)) * 12 > free:
        notes.append(
            f"You pay more than {show(free, 'INR')} a year into EPF yourself. The interest on the "
            "part above it is taxed, which is not taken off here."
        )
    if earned or added:
        notes.append("Interest since April is counted on today's EPF balance, so it is a little "
                     "too high." + _said(added))  # fmt: skip
    return Made("EPF", years, said)


@dataclass(frozen=True)
class _Nps:
    low: float
    middle: float
    high: float
    part: float
    rate: float | None
    whole_up_to: float

    def facts(self) -> list[Fact]:
        buys = self.middle * self.part / 100
        return [
            Fact(label="NPS at the end, middle outcome", value=money(self.middle), unit="INR",
                 how="half of the tried futures ended above it"),
            Fact(label="NPS, one of ten ended below", value=money(self.low), unit="INR"),
            Fact(label="NPS, one of ten ended above", value=money(self.high), unit="INR"),
            Fact(label="NPS that must buy a pension", unit="INR",
                 value=0.0 if self.middle <= self.whole_up_to else money(buys),
                 how="middle outcome x the part that buys a pension"),
            *([Fact(label="Pension a month from it", value=money(buys * self.rate / 1200),
                    unit="INR", how="that sum x the quoted rate / 12; it is taxed as income")]
              if self.rate is not None and self.middle > self.whole_up_to else []),
        ]  # fmt: skip


def _nps(book: _Book, given: SchemesInput, today: date, notes: list[str]) -> _Nps:
    if given.nps_grows is None:
        raise CannotDo("NPS has no fixed rate. Enter the growth a year you assume for it",
                       "no_rate")  # fmt: skip
    months = given.years * 12
    paths = goals.growth([(months, float(given.nps_grows) / 100, float(given.nps_swings) / 100)])
    found = goals.ends(paths, np.full(months, float(given.nps_monthly)),
                       float(given.nps_balance or 0))  # fmt: skip
    least = book("nps.pension_part", today)
    part = least if given.nps_pension_part is None else float(given.nps_pension_part)
    if part < least:
        raise CannotDo(f"at least {least:g}% of NPS must buy a pension at the normal exit",
                       "below_limit")  # fmt: skip
    notes.append(
        f"NPS: the normal exit is after 15 years or at 60. The {least:g}% is the rule for people "
        "who do not work for the government; for them it is 40%. Leaving earlier, 80% must buy a "
        "pension."
    )
    if given.nps_pension_rate is None:
        notes.append("Enter the pension an insurer quotes for each 100 rupees to see your pension.")
    low, middle, high = (float(v) for v in np.percentile(found, (10, 50, 90)))
    rate = None if given.nps_pension_rate is None else float(given.nps_pension_rate)
    return _Nps(low, middle, high, part, rate, book("nps.all_at_once_up_to", today))


def _chart(made: list[Made]) -> Chart:
    longest = max((m.years for m in made), key=len)
    return Chart(
        title="Balance by year", kind="area", x=[y.ends for y in longest], unit="INR",
        series={m.name: [money(y.balance) for y in m.years]
                + [None] * (len(longest) - len(m.years)) for m in made},
    )  # fmt: skip

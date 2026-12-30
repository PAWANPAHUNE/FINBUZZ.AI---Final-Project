"""One sale that is only thought of: its tax beside the other gains of that year, and from which
day on the same sale is taxed less. No price is looked up here and no rate stands here."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from fractions import Fraction

from finbuzz.data.contracts import DataGap, Rule
from finbuzz.finance import tax
from finbuzz.finance.lots import ONE, VALUED, ZERO, Sold
from finbuzz.finance.money import exact
from finbuzz.finance.tax import Asset, Gain, Settled
from finbuzz.services.kit import Context
from finbuzz.services.tax.law import Law

DAY = timedelta(1)
LEAST = Fraction(1)
"""A rupee of tax. A smaller difference is no reason to name a day."""


class Ahead(Law):
    """The rules of a day to come. Where the book ends before it, those of today stand in."""

    def __init__(self, ctx: Context, today: date) -> None:
        super().__init__(ctx)
        self.today = today
        self.stood_in: dict[str, Rule] = {}

    def __call__(self, name: str, on: date) -> object:
        try:
            return super().__call__(name, on)
        except DataGap:
            if on <= self.today:
                raise
        value = super().__call__(name, self.today)
        self.stood_in[name] = next(r for (n, _), r in reversed(self.used.items()) if n == name)
        return value


@dataclass(frozen=True)
class Others:
    """What the person has besides this sale, in the year of the sale."""

    short: Fraction = ZERO
    long: Fraction = ZERO
    rate: Fraction | None = None
    """Of the highest slab, in percent."""
    income: Fraction | None = None


@dataclass(frozen=True)
class Taxed:
    """One sale on one day."""

    sold: date
    gain: Gain
    before: Settled
    after: Settled
    tax: Fraction
    """What this sale adds to the tax of the year, with cess. Below zero: a loss saves tax."""
    unused: Fraction = ZERO
    """Of a low income's free part, what covered gains."""
    no_longer_waived: Fraction = ZERO
    """The part of `tax` that falls on other income: this sale lifts the year above the limit up
    to which the tax on it is waived."""

    @property
    def free_used(self) -> Fraction:
        return self.after.free_used - self.before.free_used

    @property
    def carried(self) -> Fraction:
        """The part of the loss that is left for later years."""
        now = sum((loss.amount for loss in self.after.carried), ZERO)
        return now - sum((loss.amount for loss in self.before.carried), ZERO)


def taxed(law: Law, kind: Asset, piece: Sold, others: Others, value_2018: Fraction | None) -> Taxed:
    this = tax.gain(kind, piece, law, value_2018=value_2018)
    year = tax.year_of(piece.sold_on)
    besides = _others(law, others, piece.sold_on)

    def sums(gains: list[Gain]) -> tuple[Settled, Owed]:
        settled = tax.settle(gains, (), year, law, top_rate=others.rate or ZERO)
        return settled, _owed(law, settled, others, piece.sold_on)

    before, first = sums(besides)
    after, then = sums([*besides, this])
    cess = 1 + Fraction(exact(law("tax.cess", piece.sold_on))) / 100  # type: ignore[arg-type]
    return Taxed(piece.sold_on, this, before, after, (then.tax - first.tax) * cess, then.covered,
                 max(ZERO, first.waived - then.waived) * cess)  # fmt: skip


def _others(law: Law, others: Others, on: date) -> list[Gain]:
    made = []
    for term, amount in (("short", others.short), ("long", others.long)):
        if amount:
            rate = Fraction(exact(law(f"tax.equity.{term}_term", on)))  # type: ignore[arg-type]
            made.append(Gain("share", term, "equity", rate, amount))  # type: ignore[arg-type]
    return made


@dataclass(frozen=True)
class Owed:
    """The tax of the year, without cess."""

    tax: Fraction
    covered: Fraction
    """Of the gains, what the free part of a low income covered."""
    waived: Fraction = ZERO
    """Of the tax by the slabs, what the rebate takes off."""


def _owed(law: Law, settled: Settled, others: Others, on: date) -> Owed:
    """With an income the slabs of the new regime are worked through; without it the highest slab
    counts for all that is taxed like income, and other income is left out."""
    lines = sorted((x for x in settled.lines if x.rate is not None), key=lambda x: -x.rate)
    unused = ZERO
    if others.income is None:
        owed = settled.like_income * (others.rate or ZERO) / 100
    else:
        by_slabs = others.income + settled.like_income
        owed = slab_tax(law, by_slabs, on)
        if others.rate is not None:
            owed = settled.like_income * others.rate / 100
        unused = max(ZERO, _nothing_up_to(law, on) - by_slabs)
    covered = ZERO
    for line in lines:
        used = min(unused - covered, line.left)
        covered += used
        owed += (line.left - used) * line.rate / 100
    if others.income is None or others.rate is not None:
        return Owed(owed, covered)
    # What is free up to 1.25 lakh is free of tax, but it is income of the year all the same.
    whole = by_slabs + sum((x.left + x.free for x in lines), ZERO)
    waived = _waived(law, whole, slab_tax(law, by_slabs, on), owed, on)
    return Owed(owed - waived, covered, waived)


def _waived(law: Law, whole: Fraction, by_slabs: Fraction, owed: Fraction, on: date) -> Fraction:
    """The rebate: the whole tax by the slabs, when everything earned in the year is within the
    limit. A little above it, so much that no more is due than what the income is above it."""
    limit = Fraction(exact(law("tax.new_regime.rebate_up_to", on)))  # type: ignore[arg-type]
    if whole <= limit:
        return by_slabs
    return min(by_slabs, max(ZERO, owed - (whole - limit)))


def _nothing_up_to(law: Law, on: date) -> Fraction:
    first, rate = law("tax.new_regime.slabs", on)[0]  # type: ignore[index]
    return Fraction(exact(first)) if not rate else ZERO


def slab_tax(law: Law, income: Fraction, on: date) -> Fraction:
    """Of the new regime, before the rebate."""
    owed, below = ZERO, ZERO
    for up_to, rate in law("tax.new_regime.slabs", on):  # type: ignore[attr-defined]
        top = income if up_to is None else min(income, Fraction(exact(up_to)))
        owed += max(ZERO, top - below) * Fraction(exact(rate)) / 100
        below = max(below, top)
    return owed


# Later days


def piece(
    kind: Asset, quantity: Fraction, bought: date, sold: date, *, proceeds: Fraction,
    expenses: Fraction, cost: Fraction, stt: Fraction,
) -> Sold:  # fmt: skip
    return Sold(
        symbol=kind, account="", sold_on=sold, held_from=bought, quantity=quantity,
        proceeds=proceeds, expenses=expenses, cost=cost, stt=stt, came="bought", grown=ONE,
    )  # fmt: skip


def first_long_day(law: Law, kind: Asset, one: Sold) -> date | None:
    """The first day on which this sale would be long-term, if there is such a day."""
    this = tax.gain(kind, one, law)
    if this.term == "long":
        return None
    months = {"share": "equity", "equity_fund": "equity", "trust": "equity", "gold": "gold"}
    sort = months.get(kind) or ("listed" if kind in tax.LISTED else "unlisted")
    after = int(law(f"tax.{sort}.long_term_after", one.sold_on))  # type: ignore[call-overload]
    day = one.held_from + timedelta(30 * after - 3)
    while not tax.held_longer(one.held_from, day, after):
        day += DAY
    later = replace(one, sold_on=max(day, one.sold_on))
    return later.sold_on if tax.gain(kind, later, law).term == "long" else None


def later_days(
    law: Law, kind: Asset, one: Sold, now: Taxed, others: Others, value_2018: Fraction | None
) -> list[Taxed]:
    """The days from which the same sale at the same price is taxed less, the first one first and
    each cheaper than the one before. In a year to come nothing else counts as gained yet."""
    if now.tax < LEAST:
        return []
    long_day = first_long_day(law, kind, one)
    begins = tax.first_day(tax.year_of(one.sold_on) + 1)
    days = {begins} | ({long_day, tax.first_day(tax.year_of(long_day) + 1)} if long_day else set())
    found, least = [], now.tax
    for day in sorted(d for d in days if d and d > one.sold_on):
        same_year = tax.year_of(day) == tax.year_of(one.sold_on)
        besides = others if same_year else replace(others, short=ZERO, long=ZERO)
        then = taxed(law, kind, replace(one, sold_on=day), besides, value_2018)
        if then.tax <= least - LEAST:
            found.append(then)
            least = then.tax
    return found


def needs_2018(kind: Asset, bought: date) -> bool:
    return kind in ("share", "equity_fund", "trust") and bought <= VALUED

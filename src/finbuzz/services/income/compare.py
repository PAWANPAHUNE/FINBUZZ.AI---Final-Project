"""A deposit, a bond and a debt fund for the same money and the same day, after tax."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import bonds as fixed
from finbuzz.finance.bonds import Bond
from finbuzz.finance.money import exact
from finbuzz.finance.returns import NoRate, real, xirr, years_between
from finbuzz.finance.tax import held_longer
from finbuzz.services.income.paper import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money
from finbuzz.services.saving import local_day
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.person import (
    ABROAD,
    Person,
    person,
    resident_field,
    top_rate_field,
    with_cess,
)
from finbuzz.services.words import show

LONGEST = 40


class CompareInput(Given):
    amount: Money = Field(gt=0, description="Money to put away, in rupees")
    until: date = Field(description="The day you need it. The bond is one that ends then")
    top_rate: Percent | None = top_rate_field()
    resident: bool | None = resident_field()
    deposit_rate: Percent | None = Field(
        None, description="Interest of the deposit a year in percent, as the bank writes it"
    )
    compounding: Literal[1, 2, 4, 12] = Field(
        4, description="How often a year the bank adds interest. Most Indian banks: 4"
    )
    bond_coupon: Percent | None = Field(None, description="Interest of the bond in percent")
    bond_price: Decimal = Field(
        Decimal(100), gt=0, le=500, description="Quoted price of the bond for 100 of face value"
    )
    bond_listed: bool | None = Field(
        None, description="Is the bond listed on a stock exchange? A gain at its end is then taxed "
        "less. It matters for a bond bought below 100"
    )  # fmt: skip
    bond_times: Literal[1, 2, 4, 12] = Field(2, description="Interest payments of the bond a year")
    fund_return: Percent | None = Field(
        None, description="What you assume the debt fund earns a year, after its costs. A guess"
    )
    inflation: Percent | None = Field(
        None, description="Price rise a year you expect, in percent, to see what is left after it"
    )


@capability(
    id="income.compare", service=SERVICE, title="Deposit, bond or debt fund after tax",
    does="What each leaves a year after your tax, for the same money until the same day",
    items=("N-36",),
    example={"amount": 100000, "until": "2031-12-24", "deposit_rate": 7, "bond_coupon": 7.18,
             "bond_price": 101.5, "fund_return": 7, "top_rate": 30, "resident": True},
)  # fmt: skip
def compare(ctx: Context, given: CompareInput) -> Answer:
    today = local_day("IN")
    years = years_between(today, given.until)
    if not 0 < years <= LONGEST:
        raise CannotDo(f"the day must be in the future and at most {LONGEST} years away")
    asked = [given.deposit_rate, given.bond_coupon, given.fund_return]
    if sum(x is not None for x in asked) < 2:
        raise CannotDo("enter the rates of at least two of deposit, bond and debt fund")
    law = Law(ctx)
    who = person(law, given.top_rate, given.resident, today)
    tax = None if who.rate is None else float(with_cess(law, who.rate, today))
    rows = []
    if given.deposit_rate is not None:
        yearly = (1 + float(given.deposit_rate) / 100 / given.compounding) ** given.compounding - 1
        rows.append(("Deposit", yearly, None if tax is None else yearly * (1 - tax)))
    if given.bond_coupon is not None:
        rows.append(("Bond", *_bond(given, today, tax, law)))
    if given.fund_return is not None:
        rows.append(("Debt fund", *_fund(given, today, years, tax, law)))
    which = 1 if tax is None else 2
    ranked = sorted(rows, key=lambda r: -r[which])
    ends = [float(given.amount) * (1 + r[which]) ** years for r in rows]
    price_rise = None if given.inflation is None else float(given.inflation) / 100
    left = "before" if tax is None else "after"
    best = ranked[0]
    unsure = tax is not None and given.bond_listed is None and _long_gain(given, today, law)
    more = who.says() + (" The gain on the bond counts at the dearer rate, because you did not "
                         "say whether it is listed." if unsure else "")  # fmt: skip
    why = who.code or ("bond_listed_not_told" if unsure else "")
    return Answer(
        headline=f"{best[0]} leaves the most {left} tax: {show(_pct(best[which]), '%')} a year, "
        f"against {show(_pct(ranked[1][which]), '%')} for the {ranked[1][0].lower()}, if every "
        f"rate you entered comes true.{more}",
        facts=[
            Fact(label=f"{name}, {left} tax", value=_pct((before, after)[which - 1]), unit="%",
                 how=HOW[name][which - 1])
            for name, before, after in rows
        ],
        tables=[
            Table(title="Side by side",
                  columns=["", "Before tax", "After tax", f"Money {left} tax on that day",
                           *([] if price_rise is None else ["A year after price rise"])],
                  units=["", "%", "%", "INR", *([] if price_rise is None else ["%"])],
                  rows=[[r[0], _pct(r[1]), _pct(r[2]), round(end, 2),
                         *([] if price_rise is None else [_pct(real(r[which], price_rise))])]
                        for r, end in zip(rows, ends, strict=True)]),
            *([law.table()] if law.used else []),
        ],
        charts=[Chart(title=f"A year, {left} tax", kind="bar", x=[r[0] for r in rows], unit="%",
                      series={f"{left.capitalize()} tax": [_pct(r[which]) for r in rows]})],
        notes=_notes(given, who, law),
        data={r[0]: {"before": r[1], "after": r[2]} for r in rows},
        status="partial" if why else "ok", reason_code=why, as_of=today, market="IN",
    )  # fmt: skip


HOW = {
    "Deposit": ("interest on interest over a year", "tax on the interest of every year"),
    "Bond": ("yield to its end", "tax on each interest payment, and on a gain at the end"),
    "Debt fund": ("your assumption", "tax once, on the whole gain, at the end"),
}


def _pct(value: float | None) -> float | None:
    return None if value is None else round(value * 100, 2)


def _bond(
    given: CompareInput, today: date, tax: float | None, law: Law
) -> tuple[float, float | None]:
    bond = Bond(float(given.bond_coupon or 0) / 100, given.until, given.bond_times)
    clean = float(given.bond_price)
    paid = clean + fixed.accrued(bond, today)
    days = fixed.periods(bond, today).coming
    each = 100 * bond.coupon / bond.times
    gain = max(100 - clean, 0)

    def yearly(on_interest: float, on_gain: float) -> float:
        flows = [(today, -paid), *((d, each * (1 - on_interest)) for d in days),
                 (given.until, 100 - gain * on_gain)]  # fmt: skip
        try:
            return xirr(flows)
        except NoRate as error:
            raise CannotDo(f"the bond has no yearly return: {error}") from error

    if tax is None:
        return yearly(0, 0), None
    on_gain = tax
    if given.bond_listed is not False and _long_gain(given, today, law):
        own = Fraction(exact(law("tax.other.long_term", today)))  # type: ignore[arg-type]
        listed = float(with_cess(law, own, today))
        on_gain = listed if given.bond_listed else max(tax, listed)
    elif given.bond_listed is False and gain:
        law("tax.unlisted_bond", today)
    return yearly(0, 0), yearly(tax, on_gain)


def _long_gain(given: CompareInput, today: date, law: Law) -> bool:
    """Whether the bond ends with a gain that a listed one would have taxed at the lower rate."""
    if given.bond_coupon is None or given.bond_price >= 100:
        return False
    months = int(law("tax.listed.long_term_after", today))  # type: ignore[call-overload]
    return held_longer(today, given.until, months)


def _fund(
    given: CompareInput, today: date, years: float, tax: float | None, law: Law
) -> tuple[float, float | None]:  # fmt: skip
    yearly = float(given.fund_return or 0) / 100
    if tax is None:
        return yearly, None
    try:
        law("tax.specified_fund", today)
    except DataGap as gap:
        raise CannotDo(f"the tax on debt funds bought today is not known: {gap.reason}") from gap
    end = 1 + ((1 + yearly) ** years - 1) * (1 - tax)
    return yearly, end ** (1 / years) - 1


def _notes(given: CompareInput, who: Person, law: Law) -> list[str]:
    said = [
        "The money at the end supposes that all interest is put in again at the same rate.",
        "They are not equally safe. A bank deposit is insured only up to a limit, a government "
        "bond is paid by the state but its price moves before the end, and a debt fund can lose.",
    ]
    if given.fund_return is not None:
        said.append("The return of the debt fund is your guess. Nobody promises it.")
    if who.rate is None:
        return [*said, ABROAD]
    return [
        *said,
        "Tax rules of today are used until that day. Surcharge, rebate and what you pay to trade "
        "are not in it. A bond that is bought above 100 gets no tax back for the loss at its end. "
        "A bond whose interest hangs on a market, such as an index, is taxed at your slab in full.",
        *law.notes(),
    ]

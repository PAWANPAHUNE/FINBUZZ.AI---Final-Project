"""What your shares pay in a year, when, and what buying more with it would have done."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import dividends as dv
from finbuzz.finance.dividends import Paid
from finbuzz.finance.money import exact
from finbuzz.services import held
from finbuzz.services.held import HOLDINGS, Held
from finbuzz.services.income.paper import (
    MOST,
    SERVICE,
    SPECIALS,
    SPECIALS_HELP,
    Paper,
    read_many,
)  # fmt: skip
from finbuzz.services.income.trusts import PARTS, income_in, parts_field
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.priced import priced
from finbuzz.services.risk.common import MARKET, MONEY, Market, Percent
from finbuzz.services.rows import lines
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
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

AHEAD = 90
LARGE = 25
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class PlanInput(Given):
    holdings: HOLDINGS = held.typed()
    file: UUID | None = held.statement()
    market: Market = MARKET
    top_rate: Percent | None = top_rate_field()
    resident: bool | None = resident_field()
    parts: PARTS = parts_field("Property and infrastructure trusts: what each payment was made of")
    specials: SPECIALS = lines(SPECIALS_HELP)


@capability(
    id="income.plan", service=SERVICE, title="Dividend income of a year",
    does="What your shares paid in the last year, month by month, their yield on price and on "
    "cost, what comes next and what stays after tax", items=("X-DIV-09",), private=True,
    slow=True, example={"holdings": "INFY, 100, 1400\nTCS, 20, 3300\nITC, 500, 400",
                        "top_rate": 30, "resident": True},
)  # fmt: skip
def plan(ctx: Context, given: PlanInput) -> Answer:
    mine, notes = held.read(ctx, given.holdings, given.file)
    if len(mine) > MOST:
        raise CannotDo(f"{len(mine)} holdings are too many at once. Take at most {MOST}")
    day, money = local_day(given.market), MONEY[given.market]
    papers, missing = read_many(
        ctx, [h.symbol for h in mine], given.market, day, given.specials, history=2, figures=False
    )
    for symbol in [s for s, p in papers.items() if p.paid is None]:
        papers.pop(symbol)
        missing[symbol] = "its dividends are not known"
    rows = [(h, papers[h.symbol], dv.last_round(papers[h.symbol].paid or [], day))
            for h in mine if h.symbol in papers]  # fmt: skip
    rows, back, unsorted = _own_money(given, rows)
    yearly = {h.symbol: _sum(h, got) for h, _, got in rows}
    total = sum(yearly.values(), Fraction(0))
    worth = sum((Fraction(h.quantity) * Fraction(exact(p.price)) for h, p, _ in rows), Fraction(0))
    law = Law(ctx)
    who = person(law, given.top_rate, given.resident, day)
    kept, about_tax = _tax(given, who, yearly, total, law, day)
    odd = sorted(s for s, p in papers.items() if any(q in p.odd for q in dv.last_round(
        p.paid or [], day)))  # fmt: skip
    late = sorted(h.symbol for h, p, _ in rows if p.paid and p.lately() == "late")
    months = _months(rows)
    facts = [
        Fact(label="Dividends of a year", value=_two(total), unit=money,
             how="shares now x what one paid in the last year"),
        Fact(label="A month, on average", value=_two(total / 12), unit=money),
        Fact(label="Yield on today's value", value=_part(total, worth), unit="%"),
        *([Fact(label="Left after tax", value=_two(kept), unit=money, how="dividends - "
                f"{'the highest slab' if who.assumed else 'your rate'} and cess")]
          if kept is not None else []),
        *([Fact(label="Your own capital paid back", value=_two(sum(back.values(), Fraction(0))),
                unit=money, how="no income, and not in the sums above")] if back else []),
    ]  # fmt: skip
    why = [code for code, is_so in (
        ("not_all_known", missing), ("trusts_not_told", unsorted), ("special_unclear", odd),
        (who.code, given.market == "IN" and total),
    ) if code and is_so]  # fmt: skip
    return Answer(
        headline=f"Your shares paid {show(_two(total), money)} before tax in the last year, "
        "counted with the shares you hold now."
        + (f" {len(missing)} of your holdings could not be counted." if missing else "")
        + (f" {show(_two(unsorted), money)} of it is from trusts and may partly be your own "
           "capital paid back, which is no income; type what the payments were made of."
           if unsorted else "")
        + (f" After tax {show(_two(kept), money)} is left.{who.says()}" if kept else ""),
        facts=facts,
        tables=[
            _by_share(rows, yearly, total, money),
            Table(title="Announced for the next months", columns=["Symbol", "Ex-day", "What"],
                  rows=_announced(ctx, given, list(papers), day, notes)),
            Table(title="Not counted", columns=["Symbol", "Why"],
                  rows=[[s, w] for s, w in sorted(missing.items())]),
            *([law.table()] if law.used else []),
        ],
        charts=[Chart(title="Dividends by month of the ex-day", kind="bar", x=MONTHS,
                      series={"Before tax": [_two(m) for m in months]}, unit=money)],
        notes=[
            "This is what was paid, not a promise. A company may pay less, more or nothing.",
            "The money comes some weeks after the ex-day.", *about_tax, *notes,
            *_risk(yearly, total),
            *([f"Payments of {', '.join(odd)} look special and may not come again. Name them "
               "under specials to leave them out."] if odd else []),
            *([f"Overdue: a dividend of {', '.join(late)} that came the year before did not come "
               "again, or the data misses it."] if late else []),
            *dict.fromkeys(n for p in papers.values() for n in p.notes),
        ],
        data={"yearly": _two(total), "after_tax": None if kept is None else _two(kept),
              "shares": {s: _two(v) for s, v in yearly.items()},
              "months": [_two(m) for m in months], "missing": missing},
        status="partial" if why else "ok", reason_code=why[0] if why else "",
        as_of=min([p.price_day for p in papers.values()], default=day), market=given.market,
    )  # fmt: skip


def _two(value: Fraction) -> float:
    return float(round(value, 2))


def _part(part: Fraction, whole: Fraction) -> float | None:
    return float(round(part / whole * 100, 2)) if whole else None


def _sum(h: Held, got: list[Paid]) -> Fraction:
    return Fraction(h.quantity) * sum((p.amount for p in got), Fraction(0))


def _own_money(
    given: PlanInput, rows: list[tuple[Held, Paper, list[Paid]]]
) -> tuple[list[tuple[Held, Paper, list[Paid]]], dict[str, Fraction], Fraction]:
    """The rows with income only. Of property and infrastructure trusts: capital paid back, and
    what nobody has explained."""
    made, back, unsorted = [], {}, Fraction(0)
    for h, paper, got in rows:
        income, each, unknown = income_in(given.parts, h.symbol, got)
        made.append((h, paper, income))
        if each:
            back[h.symbol] = Fraction(h.quantity) * each
        if paper.group == "trust":
            unsorted += Fraction(h.quantity) * unknown
    return made, back, unsorted


def _by_share(
    rows: list[tuple[Held, Paper, list[Paid]]], yearly: dict[str, Fraction], total: Fraction,
    money: str,
) -> Table:  # fmt: skip
    made = []
    for h, paper, got in sorted(rows, key=lambda r: -yearly[r[0].symbol]):
        each = sum((p.amount for p in got), Fraction(0))
        cost = Fraction(h.average_cost) if h.average_cost else Fraction(0)
        made.append([
            h.symbol, float(h.quantity), _two(each), _two(yearly[h.symbol]),
            _part(each, Fraction(exact(paper.price))), _part(each, cost),
            _part(yearly[h.symbol], total), got[-1].day if got else None,
        ])  # fmt: skip
    return Table(
        title="By share", columns=["Symbol", "Shares", "For one share", "For yours", "Yield",
                                   "Yield on cost", "Part of all", "Last ex-day"],
        units=["", "", money, money, "%", "%", "%", ""], rows=made,
    )  # fmt: skip


def _months(rows: list[tuple[Held, Paper, list[Paid]]]) -> list[Fraction]:
    sums = [Fraction(0)] * 12
    for h, _, got in rows:
        for p in got:
            sums[p.day.month - 1] += Fraction(h.quantity) * p.amount
    return sums


def _announced(
    ctx: Context, given: PlanInput, symbols: list[str], day: date, notes: list[str]
) -> list[list]:  # fmt: skip
    if not symbols:
        return []
    try:
        found = ctx.data.events(day, day + timedelta(AHEAD), symbols=symbols, market=given.market)
    except DataGap as gap:
        notes.append(f"Coming ex-days are not known: {gap.reason}.")
        return []
    notes += found.notes
    return [[e.symbol, e.day, e.title] for e in found if e.kind == "dividend"]


def _tax(
    given: PlanInput, who: Person, yearly: dict[str, Fraction], total: Fraction, law: Law,
    day: date,
) -> tuple[Fraction | None, list[str]]:  # fmt: skip
    """What is left after tax, and what the company takes off before it pays."""
    if given.market != "IN":
        return None, ["Tax is only worked out for India. The United States page has its own sheet."]
    said = []
    try:
        above, percent = (Fraction(exact(law(f"tax.dividend_deducted{n}", day)))  # type: ignore
                          for n in ("_above", ""))  # fmt: skip
        many = sorted(s for s, v in yearly.items() if v > above)
        if many:
            said.append(
                f"{', '.join(many)}: {float(percent):g}% is taken off before you get it, because "
                "one company pays you more than the free amount. It counts towards your tax."
            )
    except DataGap as gap:
        said.append(f"What companies take off before they pay is not known: {gap.reason}.")
    if who.rate is None:
        return None, [ABROAD]
    try:
        rate = with_cess(law, who.rate, day)
    except DataGap:
        return None, [*said, "The cess of this year is not known, so no tax is shown."]
    return total * (1 - rate), [*said, "A surcharge on high incomes is not in it.", *law.notes()]


def _risk(yearly: dict[str, Fraction], total: Fraction) -> list[str]:
    if not total or len(yearly) < 2:
        return []
    first = max(yearly, key=lambda s: yearly[s])
    if yearly[first] / total * 100 < LARGE:
        return []
    return [f"{first} pays more than {LARGE}% of it. If it cuts its dividend, you feel it."]


# Buying more with the dividends


class ReinvestInput(Given):
    symbol: Symbol = Field(description="One share, such as ITC")
    quantity: Decimal = Field(gt=0, le=Decimal("1e9"), description="Shares at the start")
    start: date = Field(description="First day, as 2020-01-01")
    end: date | None = Field(None, description="Last day. Left out, today")
    market: Market = MARKET
    top_rate: Percent | None = Field(
        None, description="The rate of your highest slab in percent, such as 30. 0: before tax. "
        "Empty: the highest there is counts. Outside India: the tax on the dividend, or 0"
    )  # fmt: skip
    resident: bool | None = resident_field()
    wait: int = Field(30, ge=0, le=90, description="Days from the ex-day until the money arrives")


@capability(
    id="income.reinvest", service=SERVICE, title="Dividends used to buy more",
    does="What the dividends of a share would have bought, against keeping them as money",
    items=("X-AT-021",),
    example={"symbol": "ITC", "quantity": 500, "start": "2021-01-01", "top_rate": 30,
             "resident": True},
)  # fmt: skip
def reinvest(ctx: Context, given: ReinvestInput) -> Answer:
    today, money = local_day(given.market), MONEY[given.market]
    end = min(given.end or today, today)
    if given.start >= end:
        raise CannotDo("the first day must be before the last one")
    bars = priced(ctx.data.bars(given.symbol, given.start, end, market=given.market,
                                adjusted=False))  # fmt: skip
    if (bars.rows[0].day - given.start).days > 14:
        raise CannotDo(f"prices of {given.symbol} start on {bars.rows[0].day:%d %b %Y}. Take a "
                       "later first day", "no_early_price")  # fmt: skip
    acts = ctx.data.actions(given.symbol, market=given.market)
    law, rate, who = Law(ctx), Fraction(given.top_rate or 0) / 100, None
    if given.market == "IN" and given.top_rate != 0:
        who = person(law, given.top_rate, given.resident, end)
        rate = with_cess(law, who.rate, end) if who.rate is not None else Fraction(0)
    paid = [Paid(a.ex_day, Fraction(exact(a.value))) for a in acts if a.kind == "dividend"]
    shared_out = [(a.ex_day, Fraction(exact(a.value))) for a in acts
                  if a.kind in ("split", "bonus")]  # fmt: skip
    prices = [(b.day, Fraction(exact(round(b.close, 4)))) for b in bars.rows]
    done = dv.reinvest(Fraction(given.quantity), paid, shared_out, prices, rate, given.wait)
    last = prices[-1][1]
    more, kept = done.shares * last + done.left, done.kept_shares * last + done.kept_cash
    return Answer(
        headline=f"With every dividend used to buy more you would have "
        f"{show(_two(more), money)}, against {show(_two(kept), money)} with the money kept."
        + _about(given, who),
        facts=[
            Fact(label="Value with buying more", value=_two(more), unit=money,
                 how="shares x last price + money left"),
            Fact(label="Value with the money kept", value=_two(kept), unit=money,
                 how="shares x last price + dividends after tax, without interest"),
            Fact(label="Shares at the end", value=float(done.shares), unit="shares"),
            Fact(label="Shares without buying", value=float(done.kept_shares), unit="shares"),
            Fact(label="Bought with dividends", value=sum(b.shares for b in done.bought),
                 unit="shares", how="as counted on each day, before a later bonus or split"),
        ],
        tables=[Table(title="Purchases", columns=["Day", "Price", "Money", "Shares bought"],
                      units=["", money, money, "shares"],
                      rows=[[b.day, _two(b.price), _two(b.money), b.shares] for b in done.bought])],
        notes=[
            f"The past, not a forecast. Money is spent {given.wait} days after the ex-day at the "
            "close, in whole shares. Brokerage and taxes on the purchase are not counted.",
            *(["The tax rate of today is used for all years, because old slabs are not known here.",
               *law.notes()] if rate and given.market == "IN" else
              ["Before tax. Enter your slab to take it off."] if not rate else
              ["Your rate is taken off as you typed it."]),
            "The data does not mark special dividends; all of them are used.", *acts.notes,
            *bars.notes,
        ],
        data={"with": _two(more), "without": _two(kept), "shares": float(done.shares)},
        status="partial" if who and who.code else "ok", reason_code=who.code if who else "",
        as_of=bars.last.day, market=given.market,
    )  # fmt: skip


def _about(given: ReinvestInput, who: Person | None) -> str:
    """What the reader must know about the tax, right after the figures."""
    if who is None:
        return " Before tax." if not given.top_rate else ""
    return who.says() if who.rate is not None else " Before tax."

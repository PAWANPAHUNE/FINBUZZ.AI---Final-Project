"""Gold ETFs against listed gold bonds: price for a gram, cost, interest, time and tax."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import funds
from finbuzz.finance.money import exact
from finbuzz.finance.returns import NoRate, xirr, years_between
from finbuzz.finance.tax import held_longer
from finbuzz.services.funds.common import SERVICE, percent
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.priced import priced
from finbuzz.services.risk.common import RECENT_DAYS, Percent
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.person import ABROAD, person, resident_field, top_rate_field, with_cess
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

ODD = 0.35
NEAR = 0.05
"""Further than this from the price of gold, the grams or the price are wrong."""


class GoldEtf(Given):
    symbol: Symbol = Field(description="The ETF on the exchange, such as GOLDBEES")
    grams: Decimal = Field(gt=0, le=100, description="Gold behind one unit, in grams, as 0.01")
    cost: Decimal = Field(ge=0, le=5, description="Yearly cost in percent, as 0.8")
    price: Decimal | None = Field(None, gt=0, description="Price of one unit. Empty: looked up")


class GoldBond(Given):
    symbol: Symbol = Field(description="The gold bond on the exchange, such as SGBMAR31IV")
    issued_at: Decimal = Field(gt=0, description="Issue price of one gram, in rupees")
    ends: date = Field(description="The day the RBI pays it back")
    price: Decimal | None = Field(None, gt=0, description="Price of one gram. Empty: looked up")


ETFS = rows_of(GoldEtf, "symbol", "grams", "cost", "price")
BONDS = rows_of(GoldBond, "symbol", "issued_at", "ends", "price")


class GoldInput(Given):
    gold_price: Decimal = Field(
        gt=0, le=Decimal("1e6"), description="Price of one gram of fine gold (999) today, in "
        "rupees, without GST. The India Bullion and Jewellers Association shows it each working day"
    )  # fmt: skip
    etfs: ETFS = lines(
        "Gold ETFs, one on each line: symbol, grams behind one unit, yearly cost in percent and, "
        "if you know it, the price, as: GOLDBEES, 0.01, 0.8. The fund house shows grams and cost",
        20,
    )
    bonds: BONDS = lines(
        "Listed gold bonds, one on each line: symbol, issue price of a gram, day it ends and, if "
        "you know it, the price, as: SGBMAR31IV, 5611, 2031-03-14", 40
    )  # fmt: skip
    gold_grows: Decimal = Field(
        Decimal(0), ge=-50, le=50, description="What you assume gold gains a year, in percent. 0: "
        "it stays where it is"
    )  # fmt: skip
    top_rate: Percent | None = top_rate_field()
    resident: bool | None = resident_field()


@dataclass(frozen=True)
class _Row:
    name: str
    gram: float
    cost: float | None
    interest: float | None
    ends: date
    before: float | None
    after: float | None


@capability(
    id="funds.gold", service=SERVICE, title="Gold ETFs and gold bonds compared",
    does="Price for one gram, yearly cost, interest, time left and what stays a year after tax",
    items=("N-35",),
    example={"gold_price": 12500, "etfs": "GOLDBEES, 0.01, 0.8, 124",
             "bonds": "SGBMAR31IV, 5611, 2031-03-14, 12900", "gold_grows": 6, "top_rate": 30,
             "resident": True},
)  # fmt: skip
def gold(ctx: Context, given: GoldInput) -> Answer:
    today = local_day("IN")
    if len(given.etfs) + len(given.bonds) < 2:
        raise CannotDo("name at least two to compare, ETFs or gold bonds")
    if done := [b.symbol for b in given.bonds if b.ends <= today]:
        raise CannotDo(f"{done[0]} has already been paid back")
    prices, days = _prices(ctx, given, today)
    law, growth = Law(ctx), 1 + float(given.gold_grows) / 100
    now = float(given.gold_price)
    interest = float(exact(law("sgb.interest", today)))  # type: ignore[arg-type]
    until = max((b.ends for b in given.bonds), default=today + timedelta(5 * 365))
    who = person(law, given.top_rate, given.resident, today)
    tax = None if who.rate is None else _tax(law, who.rate, today)
    rows = [_etf(e, prices[e.symbol], today, until, growth, tax, law) for e in given.etfs]
    rows += [_bond(b, prices[b.symbol], today, now, growth, interest, tax, law)
             for b in given.bonds]  # fmt: skip
    if odd := [r.name for r in rows if abs(r.gram / now - 1) > ODD]:
        raise CannotDo(
            f"{odd[0]} would cost {show(round(next(r.gram for r in rows if r.name == odd[0]), 2),
            'INR')} for a gram, far from the gold price you entered. Check its grams, its price "
            "and the gold price", "price_far_off",
        )  # fmt: skip
    kind = "before" if tax is None else "after"
    ranked = sorted(rows, key=lambda r: -(getattr(r, kind) if getattr(r, kind) is not None
                                          else -9))  # fmt: skip
    best, cheap = ranked[0], min(rows, key=lambda r: r.gram)
    return Answer(
        headline=f"The cheapest gram is in {cheap.name}: {show(round(cheap.gram, 2), 'INR')}. If "
        f"gold changes by {show(float(given.gold_grows), '%')} a year, {best.name} leaves the most "
        f"{kind} tax: {show(percent(getattr(best, kind)), '%')} a year.{who.says()}",
        facts=[
            Fact(label="Cheapest gram", value=round(cheap.gram, 2), unit="INR",
                 how="price / grams behind it"),
            Fact(label="Price of gold you entered", value=now, unit="INR"),
            Fact(label="Interest of a gold bond", value=interest, unit="%",
                 how="a year, on the issue price"),
        ],
        tables=[
            Table(
                title="Side by side",
                columns=["", "One gram", "Against gold", "Cost a year", "Interest on the price",
                         "Until", "Before tax", "After tax"],
                units=["", "INR", "%", "%", "%", "", "%", "%"],
                rows=[[r.name, round(r.gram, 2), percent(r.gram / now - 1),
                       "none" if r.cost is None else r.cost,
                       "none" if r.interest is None else percent(r.interest),
                       r.ends, percent(r.before), percent(r.after)]
                      for r in ranked],
            ),
            law.table(),
        ],
        notes=[
            "What gold will do is your assumption, and nobody knows it. The order can change with "
            "it.",
            "A gold bond is paid back at the average gold price of the last three working days. "
            "Many trade rarely, so selling before the end may cost several percent.",
            *_off(rows, now),
            f"An ETF has no end. It is worked out until {until:%d %b %Y}, like the longest bond. "
            "What you pay to trade is not in it.",
            "From April 2026 only a person who bought the bond from the RBI and kept it to the end "
            "pays no tax on the gain. Bought on the exchange, as here, the gain is taxed.",
            *([] if tax else [ABROAD]),
            *law.notes(),
        ],
        data={"rows": [vars(r) for r in ranked]},
        status="partial" if who.code else "ok", reason_code=who.code,
        as_of=min(days, default=today), market="IN",
    )  # fmt: skip


def _off(rows: list[_Row], now: float) -> list[str]:
    """An ETF holds gold and can be exchanged for it, so its price stays near."""
    far = [r for r in rows if r.interest is None and abs(r.gram / now - 1) > NEAR]
    return [f"A gram in {r.name} costs {show(abs(percent(r.gram / now - 1)), '%')} "
            f"{'less' if r.gram < now else 'more'} than the gold price you entered. An ETF usually "
            "stays within a few percent, so check its grams, its price and the gold price."
            for r in far]  # fmt: skip


def _prices(ctx: Context, given: GoldInput, today: date) -> tuple[dict[str, float], list[date]]:
    found = {x.symbol: float(x.price) for x in (*given.etfs, *given.bonds) if x.price is not None}
    asked = [x.symbol for x in (*given.etfs, *given.bonds) if x.price is None]
    ctx.own("the gold price and details you entered")
    days = []
    for symbol in asked:
        try:
            bars = priced(ctx.data.bars(symbol, today - timedelta(RECENT_DAYS), adjusted=False))
        except DataGap as gap:
            raise CannotDo(f"there is no recent price of {symbol}: {gap.reason}. Enter it",
                           "no_price") from gap  # fmt: skip
        found[symbol] = bars.last.close
        days.append(bars.last.day)
    return found, days


@dataclass(frozen=True)
class _Taxed:
    income: float
    long: float
    months: int


def _tax(law: Law, slab: Fraction, today: date) -> _Taxed:
    long = Fraction(exact(law("tax.other.long_term", today)))  # type: ignore[arg-type]
    return _Taxed(
        float(with_cess(law, slab, today)),
        float(with_cess(law, long, today)),
        int(law("tax.listed.long_term_after", today)),  # type: ignore[call-overload]
    )


def _on_gain(tax: _Taxed, today: date, until: date) -> float:
    return tax.long if held_longer(today, until, tax.months) else tax.income


def _etf(
    e: GoldEtf, price: float, today: date, until: date, growth: float, tax: _Taxed | None, law: Law
) -> _Row:  # fmt: skip
    years = years_between(today, until)
    yearly = growth * (1 - float(e.cost) / 100) - 1
    end = (1 + yearly) ** years
    after = None
    if tax is not None:
        kept = end - max(end - 1, 0) * _on_gain(tax, today, until)
        after = kept ** (1 / years) - 1
    return _Row(e.symbol, price / float(e.grams), float(e.cost), None, until, yearly, after)


def _bond(
    b: GoldBond, price: float, today: date, now: float, growth: float, interest: float,
    tax: _Taxed | None, law: Law,
) -> _Row:  # fmt: skip
    issued, years = float(b.issued_at), years_between(today, b.ends)
    end = now * growth**years
    flows = funds.bond_flows(today, b.ends, issued, price, end, interest)
    after = None
    if tax is not None:
        everyone = str(law("sgb.redemption_tax_free", b.ends)).startswith("everyone")
        part = 0.0 if everyone else _on_gain(tax, today, b.ends)
        half = issued * interest / 200
        kept = [(d, m * (1 - tax.income) if n else m) for n, (d, m) in enumerate(flows[:-1])]
        last = end - max(end - price, 0) * part + half * (1 - tax.income)
        after = _rate([*kept, (b.ends, last)], b.symbol)
    return _Row(b.symbol, price, None, issued * interest / 100 / price, b.ends,
                _rate(flows, b.symbol), after)  # fmt: skip


def _rate(flows: list[tuple[date, float]], name: str) -> float:
    try:
        return xirr(flows)
    except NoRate as error:
        raise CannotDo(f"{name} has no yearly return: {error}") from error

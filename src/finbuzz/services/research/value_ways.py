"""Ways to value a share from its own accounts: its cash, its profit, and its own past price."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from finbuzz.data.contracts import DataGap
from finbuzz.finance import valuation
from finbuzz.services.kit import CannotDo, Context, Fact, Table
from finbuzz.services.priced import priced
from finbuzz.services.research import reports

OUR_RATES = {"IN": ((11, 14), 5), "US": ((8, 10), 2.5)}
"""Discount rates and growth for ever, in percent. Our choice, not a fact."""
MOST_GROWTH = 20.0
LITTLE = 0.5
"""Below this part of the profit, the cash of three years says little of what a company earns."""
_CRORE = 10**7


@dataclass(frozen=True)
class Company:
    held: reports.Reports
    price: float
    day: date
    currency: str

    @property
    def now(self) -> dict[str, float]:
        return self.held.back(0)

    @property
    def market_value(self) -> float:
        return self.price * self.now["shares"]


@dataclass(frozen=True)
class Rates:
    growth: list[float]
    """Three cases, in percent."""
    asked: list[float]
    forever: float
    ours: bool
    past: float
    """Yearly growth of sales so far."""


@dataclass
class Way:
    """One way to a value, with everything a reader needs to follow it."""

    what: str
    """What grows: free cash, or profit."""
    low: float
    high: float
    assumed: list[float | None]
    """The growth behind the price, one for each return that is asked for. In percent."""
    table: Table
    facts: list[Fact] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    past: str = ""
    """What a share would cost at the price on profit of its own past."""


def rates(own: Company, growth: Sequence, discount: Sequence, forever: object) -> Rates:
    now, before = own.now.get("revenue", 0), own.held.back(2).get("revenue", 0)
    if now <= 0 or before <= 0:
        raise CannotDo("the sales of three years are needed")
    past = 100 * valuation.yearly_growth(before, now, 2)
    top = min(max(past, 0.0), MOST_GROWTH)
    ours, ever = OUR_RATES[own.held.market]
    return Rates(
        sorted({float(g) for g in growth} or {0.0, top / 2, top}),
        sorted({float(r) for r in discount} or set(map(float, ours))),
        float(ever if forever is None else forever),  # type: ignore[arg-type]
        not (growth and discount and forever is not None), past,
    )  # fmt: skip


def _way(
    own: Company, of: Rates, what: str, title: str, worth: Callable[[float, float], float],
    paid: float, one: Callable[[float], float],
) -> Way:  # fmt: skip
    """`worth(growth, return)` is the whole, `one` turns it into the money for one share."""
    try:
        grid = [[one(worth(g / 100, r / 100)) for r in of.asked] for g in of.growth]
        behind = [valuation.growth_behind(paid, lambda g, r=r: worth(g, r / 100)) for r in of.asked]
    except ValueError as problem:
        raise CannotDo(str(problem)) from None
    assumed = [None if g is None else 100 * g for g in behind]
    table = Table(
        title=title,
        columns=["Growth for five years %", *(f"Case {n}" for n in range(1, len(of.asked) + 1))],
        rows=[["Return asked for %", *of.asked],
              *([round(g, 1), *(round(v, 2) for v in row)]
                for g, row in zip(of.growth, grid, strict=True)),
              ["Growth that the price assumes %",
               *("outside -50 to 100" if g is None else round(g, 1) for g in assumed)]],
    )  # fmt: skip
    return Way(what, min(map(min, grid)), max(map(max, grid)), assumed, table)


# Cash


def free_cash(year: dict[str, float]) -> float | None:
    cash = year.get("free_cash_flow")
    if cash is None and {"operating_cash_flow", "capex"} <= year.keys():
        cash = year["operating_cash_flow"] - abs(year["capex"])
    return cash


def from_cash(own: Company, of: Rates) -> Way:
    now, parts = own.now, []
    for year in (own.held.back(n) for n in range(3)):
        cash = free_cash(year)
        if cash is None or year.get("revenue", 0) <= 0:
            raise CannotDo("free cash flow and sales of three years are needed")
        parts.append(cash / year["revenue"])
    if missing := [n for n in ("total_debt", "cash") if n not in now]:
        raise CannotDo(f"missing: {', '.join(missing).replace('_', ' ')}")
    share = sum(parts) / len(parts)
    if share <= 0:
        raise CannotDo("the company earned no cash over three years")
    base = share * now["revenue"]
    made = _way(
        own, of, "free cash", "Value of one share from its cash",
        lambda g, r: valuation.cash_value(base, g, r, of.forever / 100),
        own.market_value + now["total_debt"] - now["cash"],
        lambda worth: valuation.for_one_share(
            worth, now["total_debt"], now["cash"], now["shares"]
        ),
    )  # fmt: skip
    made.facts = [Fact(label="Free cash kept from sales", value=round(100 * share, 1), unit="%",
                       how="average of three years")]  # fmt: skip
    made.notes = [
        "Free cash flow is taken as money for lenders and owners together, and the debt is then "
        "taken off. Where interest was already paid out of it, the value comes out too low."
    ]
    return made


# Profit


def from_profit(own: Company, of: Rates) -> Way:
    now = own.now
    if missing := [n for n in ("net_profit", "equity") if n not in now]:
        raise CannotDo(f"missing: {', '.join(missing).replace('_', ' ')}")
    profit, equity = now["net_profit"], now["equity"]
    before = own.held.back(1).get("equity", equity)
    earns = profit / ((equity + before) / 2) if equity > 0 and equity + before > 0 else 0.0
    made = _way(
        own, of, "profit", "Value of one share from its profit",
        lambda g, r: valuation.owners_value(equity, earns, g, r, of.forever / 100),
        own.market_value, lambda worth: max(0.0, worth) / now["shares"],
    )  # fmt: skip
    kept = 100 * earns
    made.facts = [Fact(label="Profit on the owners' money", value=round(kept, 1), unit="%",
                       how="newest year, on the middle of its first and last day")]  # fmt: skip
    made.notes = [
        "From its profit: to grow by a tenth, the company needs a tenth more stock, shops and "
        "debts of customers. So as much of the profit stays inside as the money of the owners "
        "must grow, and only the rest counts for them. Debt is taken to grow along with sales.",
        f"This takes for granted that new money earns as much as the old, {kept:.0f}% a year. "
        "Lower returns on new shops or plants make the value lower.",
    ]
    return made


# Why the cash is low


@dataclass(frozen=True)
class Went:
    """Where the profit of some years went."""

    fits: bool
    """The cash is a fair picture of what the company earns."""
    why: str
    table: Table | None = None


def where_it_went(own: Company) -> Went:
    """Compares profit and free cash over the years whose growth of stock is known."""
    years = [y for y in (own.held.back(n) for n in range(4)) if y]
    count = len(years) - 1
    named = ("net_profit", "revenue")
    if count < 2 or any(free_cash(y) is None or not all(n in y for n in named)
                        for y in years[:count]):  # fmt: skip
        return Went(True, "")

    def sum_of(name: str) -> float:
        return sum(abs(y.get(name, 0.0)) for y in years[:count])

    def growth(name: str) -> float:
        if name not in years[0] or name not in years[count]:
            return 0.0
        return years[0][name] - years[count][name]

    profit = sum(y["net_profit"] for y in years[:count])
    left = sum(free_cash(y) or 0.0 for y in years[:count])
    stock, owed = growth("inventory"), growth("receivables")
    built = sum_of("capex") - sum_of("depreciation")
    parts = [("Growth of the stock", -stock), ("Growth of what customers owe", -owed),
             ("Plants and shops beyond what wore out", -built)]  # fmt: skip
    rest = left - profit - sum(v for _, v in parts)
    words = {1: "one year", 2: "two years", 3: "three years"}[count]
    unit, name = (_CRORE, f"crore {own.currency}") if profit > _CRORE else (1, own.currency)
    table = Table(
        title=f"Where the profit of {words} went",
        columns=["What", f"In {name}"],
        rows=[["Profit for the owners", round(profit / unit, 2)],
              *([n, round(v / unit, 2)] for n, v in parts if v),
              ["Everything else, such as dues to suppliers, taxes and interest",
               round(rest / unit, 2)],
              ["Free cash left", round(left / unit, 2)]],
    )  # fmt: skip
    if profit <= 0 or left >= LITTLE * profit:
        return Went(True, "", table)
    gone = profit - left
    grew = [(n, v) for n, v in (("stock", stock), ("debts of customers", owed),
                                ("plants and shops", built)) if v > 0.1 * gone]  # fmt: skip
    share = f"Of the profit of {words} only {max(0, round(100 * left / profit))}% was left as cash"
    if sum(v for _, v in grew) < LITTLE * gone:
        return Went(True, (
            f"{share}, and neither stock nor debts of customers nor new plants explain it. Find "
            "out why before you trust the profit."
        ), table)  # fmt: skip
    grew.sort(key=lambda x: -x[1])
    amounts = " and ".join(f"{v / unit:,.0f} {name} went into {n}" for n, v in grew)
    return Went(False, (
        f"{share}: {amounts}. That is the price of growing and no loss, so the value from cash "
        "is far too low here, and the value from profit is used."
    ), table)  # fmt: skip


# Its own past


def own_past(ctx: Context, own: Company) -> Table:
    """Price on profit at the end of each month since the first year of accounts was known."""
    held = own.held
    known = {
        end + timedelta(65): y["net_profit"] / y["shares"]
        for end, y in held.years.items() if y.get("net_profit", 0) > 0 and y.get("shares", 0) > 0
    }  # fmt: skip
    days = sorted(d for d in known if d <= held.day)
    if len(days) < 2:
        raise CannotDo("fewer than two years of profit were known")
    try:
        bars = priced(ctx.data.bars(held.symbol, days[0], held.day, market=held.market,
                                    adjusted=True, known_on=held.day))  # fmt: skip
    except DataGap as gap:
        raise CannotDo(gap.reason) from None
    months = {(r.day.year, r.day.month): r for r in bars.rows}
    times = [
        r.close / known[max(d for d in days if d <= r.day)] for r in months.values()
        if r.day >= days[0]
    ]  # fmt: skip
    if len(times) < 12:
        raise CannotDo("less than a year of prices beside its profits is known")
    low, middle, high = valuation.middle_half(times)
    earns = known[days[-1]]
    return Table(
        title="Price on profit against its own past",
        columns=["Lower quarter", "Middle", "Upper quarter", "Now", "Share at the lower quarter",
                 "Share at the upper quarter", "Months", "Since"],
        rows=[[round(low, 1), round(middle, 1), round(high, 1), round(own.price / earns, 1),
               round(low * earns, 2), round(high * earns, 2), len(times), days[0]]],
    )  # fmt: skip

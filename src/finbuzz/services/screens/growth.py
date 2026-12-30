"""Companies that grow and are not dear, after the rules of the original's undervalued growth.

The original asks a paid American service for the accounts and the estimates of the whole market.
Here the accounts come from Finbuzz's data. The estimates come from the person: no free source has
them for India with the day and the number of analysts, and without both they prove nothing.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from pydantic import Field

from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens.common import SERVICE, US_TUNED, ListInput, World, load
from finbuzz.services.screens.measured import CRORE, Share, Unknown
from finbuzz.services.theses.store import Symbol

TAX = 0.25
"""Tax on the profit of the business. Our choice, close to the rate of Indian companies."""
TURNOVER = {"IN": (5 * CRORE, "₹5 crore"), "US": (5_000_000, "$5 million")}
"""Money traded a day. The American one is the original's, the Indian one our choice."""
BACK = 3
LEAST_BACK = 2
"""Growth is that of three years, or of two when no third is known."""
FIRST_YEAR_DAYS = 430
"""The first estimate must be for a year that ends within so many days, as in the original."""
MOST_ESTIMATES = 120


@dataclass(frozen=True)
class Limits:
    """All of the original's, by the names in its screening-config."""

    growth: float = 12
    """minimum_per_share_growth_pct: a wish. Below `near` it is out."""
    near: float = 8
    sales: float = 8
    roic: float = 8
    debt: float = 3
    dilution: float = 5
    cash_yield: float = 3
    ev_to_cash: float = 30
    multiple: float = 20
    fast_multiple: float = 30
    fast: float = 20
    upside: float = 30
    low_upside: float = 15
    contraction: float = 20
    analysts: int = 3


LIMITS = Limits()


class Estimate(Given):
    symbol: Symbol = Field(description="Share")
    year_ends: date = Field(description="Last day of the financial year, such as 2027-03-31")
    profit: Decimal = Field(gt=0, description="Average estimate of the profit per share")
    lowest: Decimal = Field(description="Lowest estimate of the profit per share")
    analysts: int = Field(ge=1, le=200, description="How many analysts stand behind it")


class GrowthInput(ListInput):
    estimates: list[Estimate] = Field(
        [], max_length=MOST_ESTIMATES, description="Estimates of the profit per share, one line "
        "for each share and year, at least this year and the year after next. Your broker's page "
        "shows them. Without them a share is judged by its accounts only",
    )  # fmt: skip


@dataclass
class Found:
    symbol: str
    price: float
    held: dict[str, float] = field(default_factory=dict)
    against: list[str] = field(default_factory=list)
    """Which limits it breaks."""
    mind: list[str] = field(default_factory=list)
    """A wish that is not met. It does not put the share out."""
    lost: list[str] = field(default_factory=list)


@capability(
    id="screens.undervalued_growth", service=SERVICE, title="Growing and not dear",
    does="Finds companies that grew, earn well on their capital, make cash and are not dear, and "
    "with estimates you type, what their growth alone could bring", slow=True,
    items=("skill:us-undervalued-growth-screener", "command:us-undervalued-growth-screen"),
    example={"index": "NIFTY50"},
)  # fmt: skip
def undervalued_growth(ctx: Context, given: GrowthInput) -> Answer:
    typed = _sorted(given.estimates)
    if typed:
        ctx.own("estimates you typed")
    world = load(ctx, given, 21, least=20)
    if strange := sorted(set(typed) - set(world.asked)):
        raise CannotDo(f"your list does not have {', '.join(strange[:5])}, but an estimate does",
                       "estimates")  # fmt: skip
    found, wrong_kind, together = [], {}, {}
    for n, (symbol, bars) in enumerate(world.bars.items(), 1):
        if n % 10 == 0:
            ctx.progress(f"{n} of {len(world.bars)} companies read")
        share = Share(symbol, given.market, bars, ctx, together)
        try:
            if share.reports.finance:
                wrong_kind[symbol] = (f"{share.reports.why_finance}. These rules mean nothing for "
                                      "it")  # fmt: skip
                continue
        except Unknown:
            pass  # The accounts are named as missing below.
        found.append(accounts(share))
    for symbol, why in wrong_kind.items():
        world.leave_out(symbol, why)
    ahead = {s: _ahead(f, typed[s], world.day) for f in found if (s := f.symbol) in typed}
    world.notes += Share.said(together)
    return _answer(world, found, ahead)


def _sorted(estimates: list[Estimate]) -> dict[str, list[Estimate]]:
    made: dict[str, list[Estimate]] = {}
    for e in sorted(estimates, key=lambda e: e.year_ends):
        if any(o.year_ends == e.year_ends for o in made.get(e.symbol, [])):
            raise CannotDo(f"{e.symbol} has two lines for the year to {e.year_ends:%b %Y}",
                           "estimates")  # fmt: skip
        if e.lowest > e.profit:
            raise CannotDo(f"the lowest estimate of {e.symbol} for {e.year_ends:%b %Y} is above "
                           "the average", "estimates")  # fmt: skip
        made.setdefault(e.symbol, []).append(e)
    return made


# The accounts


def accounts(share: Share) -> Found:
    """What the yearly accounts and the price say, with each limit the share breaks."""
    made = Found(share.symbol, share.price)

    def value(name: str, of: Callable[[], float], needed: bool = True) -> float | None:
        try:
            made.held[name] = of()
        except Unknown as missing:
            (made.lost if needed else made.mind).append(f"{NAMES[name].lower()}: {missing}")
            return None
        return made.held[name]

    def judge(name: str, breaks: Callable[[float], bool]) -> None:
        if (v := made.held.get(name)) is not None and breaks(v):
            made.against.append(_said(name, v))

    if value("multiple_now", lambda: _multiple(share)) is None:
        # Without a profit there is no growth to speak of and no multiple.
        made.lost.clear()
        try:
            loss = share.figure("net_profit") <= 0
        except Unknown as missing:
            made.lost.append(str(missing))
            return made
        if loss:
            made.against.append("it made no profit last year")
            return made
    value("growth", lambda: 100 * _yearly(share, _each))
    value("roic", lambda: 100 * _roic(share))
    value("debt", lambda: _debt(share))
    value("dilution", lambda: 100 * _yearly(share, lambda s, b: s.figure("shares", b)))
    value("turnover", lambda: _turnover(share))
    judge("growth", lambda v: v < LIMITS.near)
    judge("roic", lambda v: v < LIMITS.roic)
    judge("debt", lambda v: v > LIMITS.debt)
    judge("dilution", lambda v: v > LIMITS.dilution)
    if made.held.get("turnover", math.inf) < TURNOVER[share.market][0]:
        made.against.append("too little of it is traded in a day")
    if (cash := value("cash_yield", lambda: 100 * _cash(share) / share.market_value())) is not None:
        if cash <= 0:
            made.against.append("the business left no cash for its owners")
        else:
            # Either of the two is enough, so the second counts only when the first fails.
            enough = cash >= LIMITS.cash_yield
            whole = value("ev_to_cash", lambda: _whole(share) / _cash(share), needed=not enough)
            if not enough and whole is not None and whole > LIMITS.ev_to_cash:
                made.against.append(
                    f"{_said('cash_yield', cash)}, and {_said('ev_to_cash', whole)}"
                )
    # Wishes. They put no share out.
    sales = value("sales", lambda: 100 * _yearly(share, lambda s, b: s.figure("revenue", b)), False)
    if sales is not None and sales < LIMITS.sales:
        made.mind.append(_said("sales", sales))
    if (each := made.held.get("growth")) is not None and LIMITS.near <= each < LIMITS.growth:
        made.mind.append(f"{_said('growth', each)}, below the wish of {LIMITS.growth:g}%")
    return made


def _said(name: str, value: float) -> str:
    return f"{NAMES[name].lower()} {value:.1f}{UNITS[name]}"


def _multiple(share: Share) -> float:
    profit = share.figure("net_profit")
    if profit <= 0:
        raise Unknown("no profit")
    return share.market_value() / profit


NAMES = {
    "growth": "Growth of profit per share", "sales": "Growth of sales",
    "roic": "Return on capital", "cash_yield": "Cash left for owners on its price",
    "debt": "Net debt on yearly profit before interest, tax and write-offs",
    "dilution": "New shares a year", "multiple_now": "Price on last year's profit",
    "ev_to_cash": "Whole price on cash left", "turnover": "Money traded a day",
}  # fmt: skip
UNITS = dict.fromkeys(("growth", "sales", "roic", "cash_yield", "dilution"), "%") | dict.fromkeys(
    ("debt", "multiple_now", "ev_to_cash"), " times") | {"turnover": ""}  # fmt: skip


def _each(share: Share, back: int) -> float:
    if (shares := share.figure("shares", back)) <= 0:
        raise Unknown("no shares")
    return share.figure("net_profit", back) / shares


def _yearly(share: Share, of: Callable[[Share, int], float]) -> float:
    """Growth for each year, over the longest time that is known."""
    now = of(share, 0)
    for back in range(BACK, LEAST_BACK - 1, -1):
        try:
            old = of(share, back)
        except Unknown:
            continue
        if old <= 0 or now <= 0:
            raise Unknown("a year without profit has no growth rate")
        return (now / old) ** (1 / back) - 1
    raise Unknown(f"the figures of {LEAST_BACK} years before are needed")


def _cash(share: Share) -> float:
    try:
        return share.figure("free_cash_flow")
    except Unknown:
        return share.figure("operating_cash_flow") - abs(share.figure("capex"))


def _owed(share: Share, back: int = 0) -> float:
    return share.figure("total_debt", back) - share.figure("cash", back)


def _whole(share: Share) -> float:
    """What the whole business costs: its shares and its debt, without the cash it holds."""
    return share.market_value() + _owed(share)


def _debt(share: Share) -> float:
    owed = _owed(share)
    if owed <= 0:
        return 0.0
    if (earned := share.figure("ebitda")) <= 0:
        raise Unknown("no profit before interest, tax and write-offs to compare it with")
    return owed / earned


def _roic(share: Share) -> float:
    """Profit of the business after tax on the capital in it, the middle of two year ends."""
    capital = [share.figure("equity", b) + _owed(share, b) for b in (0, 1)]
    if (whole := sum(capital) / 2) <= 0:
        raise Unknown("it holds more cash than it has capital, so the rate means nothing")
    return share.figure("ebit") * (1 - TAX) / whole


def _turnover(share: Share) -> float:
    rows = share.bars.rows[-20:]
    if len(rows) < 20:
        raise Unknown(f"only {len(rows)} days of prices")
    return sum(r.close * r.volume for r in rows) / len(rows)


# The years ahead


@dataclass
class Ahead:
    multiple: float
    ends: date
    years: int
    """From the first estimated year to the last one."""
    pace: float
    upside: float
    stressed: float
    low: float
    analysts: int
    spread: float
    against: list[str]


def _ahead(found: Found, rows: list[Estimate], day: date) -> Ahead | str:
    """What the estimates bring if the price stays the same number of times the profit."""
    rows = [r for r in rows if r.year_ends > day]
    if not rows or rows[0].year_ends > day + timedelta(FIRST_YEAR_DAYS):
        return "the estimate for the running financial year is missing"
    first, last = rows[0], None
    for r in rows[1:]:
        years = round((r.year_ends - first.year_ends).days / 365.25)
        if years in (1, 2):
            last = r
    if last is None:
        return "an estimate for one or two years after the running one is missing"
    now, then, low = float(first.profit), float(last.profit), float(last.lowest)
    years = round((last.year_ends - first.year_ends).days / 365.25)
    multiple, pace = found.price / now, 100 * ((then / now) ** (1 / years) - 1)
    upside = 100 * (then / now - 1)
    stressed = 100 * (then / now * (1 - LIMITS.contraction / 100) - 1)
    least = 100 * (low / now - 1)
    count = min(first.analysts, last.analysts)
    against = []
    most = LIMITS.fast_multiple if pace >= LIMITS.fast else LIMITS.multiple
    if multiple > most:
        against.append(f"{multiple:.1f} times this year's profit, more than {most:g}")
    if upside < LIMITS.upside:
        against.append(f"growth alone brings {upside:.0f}%, less than {LIMITS.upside:g}%")
    if least < LIMITS.low_upside:
        against.append(f"with the lowest estimate {least:.0f}%, less than {LIMITS.low_upside:g}%")
    if count < LIMITS.analysts:
        against.append(f"only {count} analysts, and {LIMITS.analysts} are needed")
    spread = 200 * (then - low) / then
    return Ahead(multiple, last.year_ends, years, pace, upside, stressed, least, count, spread,
                 against)  # fmt: skip


# The answer


def _answer(world: World, found: list[Found], ahead: dict[str, Ahead | str]) -> Answer:
    judged = [f for f in found if not f.lost or f.against]
    unknown = [f for f in found if f.lost and not f.against]
    first = sorted((f for f in judged if not f.against), key=lambda f: -f.held["growth"])
    whole = [f for f in first if isinstance(a := ahead.get(f.symbol), Ahead) and not a.against]
    waiting = [f for f in first if not isinstance(ahead.get(f.symbol), Ahead)]
    head = f"{len(first)} of {len(judged)} companies pass by their accounts"
    head += f", {len(whole)} of them by the estimates too" if ahead else ""
    head += f", on {world.day:%d %b %Y}."
    if waiting:
        head += (f" For {len(waiting)} that pass, the years ahead are not judged: type the "
                 "estimates.")  # fmt: skip
    if unknown:
        head += f" {len(unknown)} could not be judged, a figure is missing."
    part = {}
    if world.left or unknown or waiting:
        part = {"status": "partial", "reason_code": "no_estimates" if waiting else
                "not_all_judged"}  # fmt: skip
    money = next(iter(world.bars.values())).currency
    tables = [_passed(first), _forward(first, ahead, money), _out(judged), _unsure(unknown)]
    return Answer(
        headline=f"{head}{world.rest}",
        facts=[*world.facts(len(first)), Fact(label="Could not be judged", value=len(unknown))],
        tables=[*(t for t in tables if t), *world.tables()], notes=_notes(world, ahead),
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "accounts": [f.symbol for f in first],
              "fits": [f.symbol for f in whole], "waiting": [f.symbol for f in waiting],
              "against": {f.symbol: f.against for f in judged if f.against},
              "unknown": {f.symbol: f.lost for f in unknown},
              "values": {f.symbol: f.held for f in found}, "left_out": world.left},
        **part,
    )  # fmt: skip


SHOWN = ("growth", "sales", "roic", "cash_yield", "ev_to_cash", "debt", "dilution", "multiple_now")


def _passed(first: list[Found]) -> Table | None:
    if not first:
        return None
    return Table(
        title="Pass by their accounts, fastest growth first",
        columns=["Company", *(NAMES[n] for n in SHOWN), "Keep in mind"],
        units=["", *(UNITS[n].strip() for n in SHOWN), ""],
        rows=[[f.symbol, *(None if (v := f.held.get(n)) is None else round(v, 2) for n in SHOWN),
               "; ".join(f.mind)] for f in first],
    )  # fmt: skip


def _forward(first: list[Found], ahead: dict[str, Ahead | str], money: str) -> Table | None:
    rows = []
    for f in first:
        a = ahead.get(f.symbol)
        if a is None:
            continue
        if isinstance(a, str):
            rows.append([f.symbol, f.price, *[None] * 7, a])
            continue
        rows.append([f.symbol, f.price, *(round(v, 2) for v in (
            a.multiple, a.pace, a.upside, a.stressed, a.low)), a.ends, a.analysts,
            "; ".join(a.against) or "passes"])  # fmt: skip
    if not rows:
        return None
    return Table(
        title="With your estimates, if the price stays as many times the profit as today",
        columns=["Company", "Price", "Price on this year's profit", "Growth a year",
                 "Growth alone brings", f"If the multiple falls by {LIMITS.contraction:g}%",
                 "With the lowest estimate", "Until", "Analysts", "Result"],
        units=["", money, "times", "%", "%", "%", "%", "", "", ""], rows=rows,
    )  # fmt: skip


def _out(judged: list[Found]) -> Table | None:
    rows = [[f.symbol, "; ".join(f.against)] for f in judged if f.against]
    return Table(title="Do not pass, and why", columns=["Company", "Why"],
                 rows=sorted(rows)) if rows else None  # fmt: skip


def _unsure(unknown: list[Found]) -> Table | None:
    rows = [[f.symbol, "; ".join(f.lost)] for f in unknown]
    return Table(title="Could not be judged", columns=["Company", "What is missing"],
                 rows=sorted(rows)) if rows else None  # fmt: skip


def _notes(world: World, ahead: dict) -> list[str]:
    x = LIMITS
    return [
        f"Limits: profit per share grew by {x.near:g}% a year or more ({x.growth:g}% is the "
        f"wish), return on capital {x.roic:g}%, net debt at most {x.debt:g} times the yearly "
        f"profit before interest, tax and write-offs, at most {x.dilution:g}% new shares a year, "
        f"and cash left for owners of {x.cash_yield:g}% of the price or a whole price of at most "
        f"{x.ev_to_cash:g} times that cash.",
        f"Money traded a day: at least {TURNOVER[world.market][1]}"
        + (", our choice for India." if world.market == "IN" else "."),
        f"Tax on the profit of the business is taken as {TAX:.0%}. The cash held may belong in "
        "part to customers.",
        "Not checked, because no free source has it: pay in shares, the reasons behind the "
        "estimates, and whether this year is a peak of a cycle. The original gives no final rank "
        "without them, and neither does this: read the filings of what passes.",
        *(["The estimates are yours. They were not checked."] if ahead else []),
        US_TUNED, *world.notes,
    ]  # fmt: skip

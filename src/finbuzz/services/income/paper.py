"""Everything the dividend services need to know about one share, read once.

What nobody could say stays missing and is named. A special dividend is only known to be one when
you say so: the data does not mark them.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap, Figure, Instrument
from finbuzz.finance import dividends as dv
from finbuzz.finance.dividends import Paid
from finbuzz.finance.money import exact
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.priced import corrected_only
from finbuzz.services.risk.common import MONEY, RECENT_DAYS
from finbuzz.services.rows import rows_of
from finbuzz.services.theses.store import Symbol

SERVICE = "Income, Bonds & Tax"
FIRST_MONTH = {"IN": 4, "US": 1}
"""India adds up a financial year, because a final dividend is paid in the next one."""
FINANCE = ("financ", "bank", "insur", "nbfc", "lending", "broker", "capital markets")
RECEIPT = re.compile(r"\b(adr|ads|gdr)s?\)?$|\bdepositary\b", re.IGNORECASE)
"""How the name of a receipt ends, or what it says. One of them can stand for a part of a share or
for several."""
TRUST = ("reit", "invit", "investment trust", "infrastructure trust")
FIGURES = [
    "revenue", "net_profit", "ebit", "interest_expense", "equity", "total_debt", "cash",
    "current_assets", "current_liabilities", "operating_cash_flow", "capex", "dividends_paid",
    "shares",
]  # fmt: skip
MOST = 100


CLEAR, NEAR = 0.3, 0.1
"""Logarithms of a step in the number of shares: at least 1.35 times, and within a tenth."""


class Special(Given):
    symbol: Symbol = Field(description="The share")
    day: date = Field(description="Ex-day of the dividend")
    amount: Decimal | None = Field(
        None, gt=0, description="The special part, as paid that day. Empty: all of it"
    )
    ordinary: bool = Field(False, description="yes: it looks special but is an ordinary one")


SPECIALS = rows_of(Special, "symbol", "day", "amount")
SPECIALS_HELP = (
    "Dividends you know to be special, one on each line, as: TCS, 2023-01-16, 67. For one that "
    "looks special but is ordinary: TCS, 2023-01-16, ordinary: yes"
)


@dataclass
class Paper:
    known: Instrument
    day: date
    price: float
    price_day: date
    closes: list[tuple[date, float]]
    """In today's shares."""
    paid: list[Paid] | None
    """Ordinary dividends in today's shares. None: nobody could say."""
    specials: list[Paid] = field(default_factory=list)
    odd: list[Paid] = field(default_factory=list)
    """Look special, and nobody said."""
    years: list[dict] = field(default_factory=list)
    """Yearly reports, newest first: "end" and what is known of FIGURES."""
    no_worth: str = ""
    """Why its price cannot be set against its reports. Empty: it can."""
    notes: list[str] = field(default_factory=list)

    @property
    def symbol(self) -> str:
        return self.known.symbol

    @property
    def first_month(self) -> int:
        return FIRST_MONTH[self.known.market]

    @property
    def group(self) -> str:
        """finance, trust, company, or "" when nobody says what it does."""
        words = f"{self.known.sector} {self.known.industry} {self.known.name}".lower()
        if any(w in words for w in TRUST):
            return "trust"
        if not (self.known.sector or self.known.industry):
            return ""
        words = f"{self.known.sector} {self.known.industry}".lower()
        return "finance" if any(w in words for w in FINANCE) else "company"

    def figure(self, name: str, back: int = 0) -> float | None:
        return self.years[back].get(name) if back < len(self.years) else None

    def worth(self) -> float | None:
        """What the whole company costs at this price, in the money of its reports."""
        shares = self.figure("shares")
        return None if self.no_worth or not shares else self.price * shares

    def by_year(self) -> dict[int, Fraction]:
        """Whole years since the first payment, one without a payment as zero."""
        now = dv.year_of(self.day, self.first_month)
        return dv.whole_years(self.paid or [], self.first_month, now)

    def empty_years(self) -> str:
        """The years without a payment among the last five whole ones."""
        return ", ".join(self.year_name(y) for y, v in list(self.by_year().items())[-5:] if not v)

    def lately(self) -> str:
        """fine, cut, late or less. See `dividends.Lately`."""
        state = dv.lately(self.paid or [], self.day).state
        # After a payment that looks special a lower one is no proof of a cut.
        return "less" if state == "cut" and self.odd else state

    def year_name(self, start: int) -> str:
        return f"{start}-{(start + 1) % 100:02d}" if self.first_month > 1 else str(start)


def read_many(
    ctx: Context, symbols: list[str], market: str, day: date, specials: list[Special],
    *, history: int = 6, figures: bool = True,
) -> tuple[dict[str, Paper], dict[str, str]]:  # fmt: skip
    """The papers, and for each share without one the reason."""
    start = day - timedelta(366 * history)
    found, gaps = corrected_only(
        *ctx.data.many_bars(symbols, start, day, market=market, known_on=day)
    )
    missing = {s: g.reason for s, g in gaps.items()}
    papers = {}
    for n, (symbol, bars) in enumerate(found.items(), 1):
        ctx.progress(f"Reading share {n} of {len(found)}")
        try:
            papers[symbol] = _read(ctx, symbol, market, day, bars, specials, figures)
        except DataGap as gap:
            missing[symbol] = gap.reason
    return papers, missing


def _read(
    ctx: Context, symbol: str, market: str, day: date, bars: Bars, specials: list[Special],
    figures: bool,
) -> Paper:  # fmt: skip
    last = bars.last
    if (day - last.day).days > RECENT_DAYS:
        raise DataGap("old_prices", f"the last price is from {last.day:%d %b %Y}")
    known = ctx.data.instrument(symbol, market)
    closes = [(b.day, b.close) for b in bars.rows]
    paper = Paper(known, day, last.close, last.day, closes, None, notes=list(bars.notes))
    shared_out: list[tuple[date, Fraction]] = []
    try:
        acts = ctx.data.actions(symbol, market=market, known_on=day)
    except DataGap as gap:
        paper.notes.append(f"Dividends of {symbol} are not known: {gap.reason}.")
    else:
        paper.notes += acts.notes
        shared_out = [(a.ex_day, Fraction(exact(a.value))) for a in acts
                      if a.kind in ("split", "bonus")]  # fmt: skip
        raw = dv.one_a_day(Paid(a.ex_day, Fraction(exact(a.value))) for a in acts
                           if a.kind == "dividend")  # fmt: skip
        _sort(paper, raw, shared_out, [s for s in specials if s.symbol.upper() == symbol])
    if figures:
        paper.years = _years(ctx, symbol, market, day, shared_out, paper)
    return paper


def _sort(
    paper: Paper, raw: list[Paid], shared_out: list[tuple[date, Fraction]], said: list[Special]
) -> None:  # fmt: skip
    parts = {s.day: s for s in said if s.day <= paper.day}
    if later := sorted(s.day for s in said if s.day > paper.day):
        paper.notes.append(f"{paper.symbol}: the special dividend of {later[0]:%d %b %Y} is later "
                           f"than {paper.day:%d %b %Y}, so it does not count here.")  # fmt: skip
    if strange := sorted(parts.keys() - {p.day for p in raw}):
        raise CannotDo(f"the data has no dividend of {paper.symbol} on {strange[0]:%d %b %Y}")
    ordinary, special = [], []
    for p in raw:
        told = parts.get(p.day)
        part = Fraction(0)
        if told and not told.ordinary:
            part = min(p.amount, Fraction(told.amount)) if told.amount else p.amount
        if part:
            special.append(Paid(p.day, part))
        if p.amount > part:
            ordinary.append(Paid(p.day, p.amount - part))
    paper.paid = dv.in_todays_shares(ordinary, shared_out)
    paper.specials = dv.in_todays_shares(special, shared_out)
    recent = [p for p in paper.paid if (paper.day - p.day).days <= 366 * 6]
    paper.odd = [p for p in dv.odd_ones(recent) if p.day not in parts]


def _years(
    ctx: Context, symbol: str, market: str, day: date, shared_out: list, paper: Paper
) -> list[dict]:  # fmt: skip
    try:
        rows = ctx.data.figures(symbol, FIGURES, market=market, known_on=day)
    except DataGap as gap:
        paper.notes.append(f"Company figures of {symbol} are not known: {gap.reason}.")
        return []
    rows = [f for f in rows if f.period == "year"
            or (f.period == "point" and f.name in ("shares", "equity"))]  # fmt: skip
    money = _money(rows) or MONEY[market]
    years: dict[date, dict] = {}
    for f in rows:
        year = years.setdefault(f.period_end, {"end": f.period_end})
        # Figures in a second money are not mixed with the others: they stay unknown.
        if f.name == "shares" or f.unit == money:
            year[f.name] = f.value
    unsure = _count_as_today(years, shared_out)
    paper.no_worth = _no_worth(paper.known, money, MONEY[market], unsure)
    if paper.no_worth:
        paper.notes.append(f"{symbol}: price to earnings and price to book are left out, because "
                           f"{paper.no_worth}.")  # fmt: skip
    # A lone figure of a balance sheet is no yearly report.
    whole = [y for y in years.values() if "revenue" in y or "net_profit" in y]
    return sorted(whole, key=lambda y: y["end"], reverse=True)


def _money(rows: list[Figure]) -> str:
    """The money of the newest profit or revenue."""
    main = [f for f in rows if f.name in ("net_profit", "revenue")]
    return max(main, key=lambda f: (f.period_end, f.name)).unit if main else ""


def _no_worth(known: Instrument, money: str, of_price: str, unsure: bool) -> str:
    if money != of_price:
        return f"the company reports in {money} and its price is in {of_price}"
    if RECEIPT.search(known.name.strip()):
        return "it is a depositary receipt, and one of them can stand for several shares"
    if unsure:
        return ("it had a bonus or split after its last report, and nobody says whether the "
                "number of shares in that report contains it")  # fmt: skip
    return ""


def _count_as_today(years: dict[date, dict], shared_out: list[tuple[date, Fraction]]) -> bool:
    """Share counts of old reports as shares are counted now. Some sources count all of them anew
    after a bonus or split, some none, and a yearly report in the United States only the year
    before. The step between two reports tells. True when no report came after a bonus or split, so
    that nobody can tell."""
    counts = {end: y["shares"] for end, y in sorted(years.items()) if y.get("shares")}
    ends = list(counts)
    steps: dict[int, float] = {}
    unsure = False
    for ex_day, factor in shared_out:
        after = next((n for n, end in enumerate(ends) if end >= ex_day), None)
        if after:
            steps[after] = steps.get(after, 1.0) * float(factor)
        elif after is None and ends and factor != 1:
            unsure = True
    for after, factor in steps.items():
        if place := _where(counts, after, factor, steps):
            for end in ends[:place]:
                years[end]["shares"] *= factor
    return unsure


def _where(counts: dict[date, float], after: int, factor: float, steps: dict) -> int | None:
    """The report from which on the count holds the bonus or split. None: all of them do."""
    many, size = list(counts.values()), math.log(factor)
    jumps = {n: math.log(many[n] / many[n - 1]) for n in range(1, len(many))}
    if abs(jumps[after] - size) < abs(jumps[after]):
        return after
    # One or two reports earlier only a clear step counts: new shares look like a small bonus.
    return next((n for n in (after - 1, after - 2) if n in jumps and n not in steps
                 and abs(size) > CLEAR and abs(jumps[n] - size) < NEAR), None)  # fmt: skip


def universe(ctx: Context, symbols: list[str], index: str, day: date) -> list[str]:
    """The shares to look at: those named, or the members of an index."""
    named = list(dict.fromkeys(s.upper() for s in symbols))
    if named and index:
        raise CannotDo("name shares or an index, and empty the other box")
    if index:
        named = [i.symbol for i in ctx.data.members(index.upper(), day)]
    if not named:
        raise CannotDo("name at least one share, or an index such as NIFTY50")
    if len(named) > MOST:
        raise CannotDo(f"{len(named)} shares are too many at once. Name at most {MOST}")
    return named

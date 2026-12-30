"""The tables of the tax page."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

from finbuzz.finance import tax
from finbuzz.finance.money import exact
from finbuzz.services.kit import Table
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.years import Facts, Year, soon_long

MOST_ROWS = 200
BY = {"paid": "what you paid", "value_2018": "value on 31 January 2018", "index": "inflation index"}
SORTS = {("short", "equity"): "Short, shares and equity funds", ("short", "other"): "Taxed like "
         "income", ("long", "equity"): "Long, shares and equity funds", ("long", "other"):
         "Long, everything else"}  # fmt: skip


def money(value: Fraction) -> float:
    return float(round(value, 2))


def sorts(settled: tax.Settled) -> Table:
    return Table(
        title="From gains to what is taxed",
        columns=["Sort", "Rate", "Gain or loss", "Losses of the year", "Older losses",
                 "Free amount", "Taxed"],
        units=["", "%", "INR", "INR", "INR", "INR", "INR"],
        rows=[
            [SORTS[x.term, x.group], None if x.rate is None else float(x.rate),
             *map(money, (x.gain, x.losses_now, x.losses_old, x.free, x.left))]
            for x in settled.lines
        ],
    )  # fmt: skip


def lots(year: Year) -> Table:
    taxed = sorted(year.taxed, key=lambda t: (t.piece.sold_on, t.piece.symbol, t.piece.held_from))
    return Table(
        title="Sold lots, first in first out",
        columns=["Symbol", "Held from", "Sold on", "Quantity", "Sale", "Cost that counts",
                 "Cost comes from", "Gain", "Held", "Rate"],
        units=["", "", "", "", "INR", "INR", "", "INR", "", "%"],
        rows=[
            [t.piece.symbol, t.piece.held_from, t.piece.sold_on, float(t.piece.quantity),
             money(t.piece.proceeds), money(t.gain.cost), BY[t.gain.by], money(t.gain.amount),
             t.gain.term, "free" if t.gain.free else "own" if t.gain.rate is None
             else float(t.gain.rate)]
            for t in taxed[:MOST_ROWS]
        ],
    )  # fmt: skip


def losses(settled: tax.Settled) -> Table:
    rows = [[tax.name_of(x.year), x.term, money(x.amount), "to carry forward"]
            for x in settled.carried]  # fmt: skip
    rows += [[tax.name_of(x.year), x.term, money(x.amount), "too old"] for x in settled.lapsed]
    return Table(title="Losses", columns=["Year", "Held", "Left", "State"], units=["", "", "INR",
                 ""], rows=rows)  # fmt: skip


def checklist(facts: Facts, year: Year, today: date, dividends: bool, law: Law) -> Table:
    """Facts to look at before the year ends. None of them says what to sell."""
    rows, end = [], tax.last_day(year.start)
    if year.start == tax.year_of(today):
        left = _free_left(year, law)
        rows.append(["Free amount of long gains on shares not used yet", left, "INR", end])
        for lot in soon_long(facts.book.held, facts.kinds, today)[:MOST_ROWS]:
            rows.append([f"{lot.symbol}, bought {lot.held_from:%d %b %Y}: long-term before the end "
                         "of the year", float(lot.quantity), "shares", end])  # fmt: skip
    if year.settled.carried:
        rows.append(["File the return in time, or this year's loss cannot be carried forward",
                     None, "", None])  # fmt: skip
    if dividends:
        rows.append(["Compare the dividends and the tax taken off with your Form 26AS and AIS",
                     None, "", None])  # fmt: skip
    return Table(title="Checklist", columns=["What", "How much", "Unit", "Until"], rows=rows)


def _free_left(year: Year, law: Law) -> float:
    lines = [x for x in year.settled.lines if x.group == "equity" and x.term == "long"]
    if any(x.left for x in lines):
        return 0.0
    most = Fraction(exact(law("tax.equity.long_term_free", tax.last_day(year.start))))  # type: ignore[arg-type]
    return money(most - year.settled.free_used)

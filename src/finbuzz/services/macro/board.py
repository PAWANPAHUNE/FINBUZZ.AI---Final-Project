"""The economy in figures: where each stands, where it goes, and what shares did after that."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Literal, NamedTuple

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap, Figure
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.macro.common import SERVICE, checked, points
from finbuzz.services.market.common import ON, index_rows, last_session, say_day

QUARTER = 63
FEWEST_CASES = 8
STEADY = 0.05
"""A change smaller than this, in the unit of the series, counts as none."""
YEARS_BACK = 10


class Line(NamedTuple):
    series: str
    name: str
    unit: str
    every: int
    """Days from one value to the next, at most. A value older than twice that is old."""
    usual: str
    yearly: bool = False
    """An index level: its change in a year is shown."""
    extra: bool = False
    """The board is whole without it: RBI names no day for it, so no past day has one."""


INDIA = (
    Line("in.cpi_yoy", "Inflation", "%", 31, "Higher inflation leaves RBI less room to cut its "
                                             "rate"),
    Line("in.food_cpi_yoy", "Food inflation", "%", 31, "Food moves Indian inflation the most"),
    Line("in.iip_yoy", "Factory output, change in a year", "%", 31,
         "Rising output helps metal, power and machine makers"),
    Line("in.gdp_real_yoy", "Growth of the economy", "%", 92, "Company sales follow growth"),
    Line("in.repo_rate", "Repo rate of RBI", "%", 4000,
         "A cut lowers loan costs; banks, homes and cars feel it first"),
    Line("in.10y", "Ten-year government bond yield", "%", 7,
         "Higher yields make shares less attractive against bonds"),
    Line("in.bill_91d", "Yield of 91-day treasury bills, last auction", "%", 7,
         "Shows what money costs for a few months", extra=True),
    Line("fx.usdinr", "Rupees for a dollar", "INR", 7,
         "A weaker rupee helps exporters such as software and medicine, and makes oil dearer"),
)  # fmt: skip
AMERICA = (
    Line("us.cpi_index", "Inflation", "%", 31, "It decides how fast the Fed can cut", True),
    Line("us.unemployment", "People without work", "%", 31, "A fast rise often comes with a "
                                                           "shrinking economy"),
    Line("us.fed_funds", "Rate of the Fed", "%", 7, "Higher US rates pull money out of India"),
    Line("us.10y", "Ten-year government bond yield", "%", 7,
         "Higher US yields pull money out of India"),
    Line("us.2y", "Two-year government bond yield", "%", 7, "Shows what the market expects of the "
                                                           "Fed"),
)  # fmt: skip
LINES = {"IN": INDIA, "US": AMERICA}


class Standing(NamedTuple):
    line: Line
    now: Figure
    value: float
    before: float | None
    year_ago: float | None
    way: str
    old: bool


def yearly(found: Sequence[Figure]) -> list[Figure]:
    """An index level as its change in a year. Each keeps the day its own month was published."""
    by_month = {(f.period_end.year, f.period_end.month): f for f in found}
    return [
        f.model_copy(update={"value": round((f.value / b.value - 1) * 100, 2), "unit": "%"})
        for f in found
        if (b := by_month.get((f.period_end.year - 1, f.period_end.month))) and b.value > 0
    ]


def way(values: Sequence[float]) -> str:
    """The direction over the last three changes."""
    last = values[-4:]
    if len(last) < 2:
        return "not known"
    moved = last[-1] - last[0]
    return "rising" if moved > STEADY else "falling" if moved < -STEADY else "steady"


def standing(
    ctx: Context, line: Line, day: date
) -> tuple[Standing | None, list[Figure], list[str]]:
    found, said = checked(ctx, line.series, line.name, day)
    found = yearly(found) if line.yearly else found
    if not found:
        return None, [], said
    now = found[-1]
    ago = [f for f in found if f.period_end <= now.period_end - timedelta(360)]
    return Standing(
        line, now, now.value, found[-2].value if len(found) > 1 else None,
        ago[-1].value if ago and (now.period_end - ago[-1].period_end).days < 460 else None,
        way([f.value for f in found]), (day - now.period_end).days > 2 * line.every + 31,
    ), found, said  # fmt: skip


class BoardInput(Given):
    country: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    on: date | None = ON


@capability(
    id="macro.board", service=SERVICE, title="Economy board",
    does="Inflation, growth, output, rates and the currency, with their trend and what followed",
    items=("N-13", "X-DIV-02", "X-AT-038"), example={"country": "IN"},
)  # fmt: skip
def board(ctx: Context, given: BoardInput) -> Answer:
    day = last_session(ctx, given.on, given.country)
    seen: list[Standing] = []
    histories: dict[str, list[Figure]] = {}
    missing, without = [], []
    doubts: list[str] = []
    for line in LINES[given.country]:
        ctx.progress(f"Reading {line.name.lower()}")
        one, found, said = standing(ctx, line, day)
        doubts += said
        if one is None:
            (without if line.extra else missing).append(line.name.lower())
            continue
        seen.append(one)
        histories[line.series] = found
    if not seen:
        raise CannotDo(f"no figure of the economy is known for {say_day(day)}", "no_series",
                       "missing")  # fmt: skip
    index = {"IN": "NIFTY50", "US": "SP500"}[given.country]
    closes = _closes(ctx, index, day, given.country)
    after = [r for s in seen if (r := followed(s.line, histories[s.line.series], closes))]
    guessed = [s.line.name.lower() for s in seen if s.now.known_on_guessed]
    old = [s.line.name.lower() for s in seen if s.old]
    lead = seen[0]
    wrong = any(d.startswith("Looks wrong") for d in doubts)
    return Answer(
        headline=f"{lead.line.name} was {lead.value:g}% in {lead.now.period_end:%b %Y}, "
                 f"{lead.way}. {len(seen)} figures as known on {say_day(day)}.",
        facts=[Fact(label=s.line.name, value=round(s.value, 2), unit=s.line.unit,
                    how="published by the day in the table") for s in seen],
        tables=[
            Table(title="Where each stands",
                  columns=["Figure", "Value", "Unit", "For", "Known since", "Before",
                           "A year ago", "Direction", "What it usually touches"],
                  rows=[[s.line.name, round(s.value, 2), s.line.unit, s.now.period_end,
                         s.now.known_on, _round(s.before), _round(s.year_ago), s.way,
                         s.line.usual] for s in seen]),
            *([Table(title="Shares in the three months after such a move",
                     columns=["Figure", "Move", "Times", "Middle change of the index",
                              "Times it rose"],
                     units=["", "", "", "%", ""], rows=after)] if after else []),
        ],
        charts=[_chart(s, histories[s.line.series]) for s in seen[:3]],
        notes=[
            *doubts,
            *([f"Not known: {', '.join(missing + without)}."] if missing or without else []),
            *(_india(ctx, seen, day) if given.country == "IN" else []),
            *([f"The day of publication is a safe late guess for {', '.join(guessed)}."]
              if guessed else []),
            *([f"Old, no newer value is known: {', '.join(old)}."] if old else []),
            "Official figures are revised later. This board shows the values that the source gives "
            "now, so an old value can differ from the one first published.",
            *(["What shares did after a move is history with few cases that overlap. It is not a "
               "forecast."] if after else []),
        ],
        as_of=day, market=given.country, output_class="data",
        status="stale" if len(old) == len(seen)
               else "partial" if missing or old or wrong else "ok",
        reason_code="looks_wrong" if wrong else "old_figures" if old
                    else "series_missing" if missing else "",
        data={"day": day, "figures": {
            s.line.series: {"name": s.line.name, "value": round(s.value, 4), "unit": s.line.unit,
                            "period": s.now.period_end, "known_on": s.now.known_on, "way": s.way,
                            "old": s.old}
            for s in seen}, "missing": missing},
    )  # fmt: skip


def _india(ctx: Context, seen: Sequence[Standing], day: date) -> list[str]:
    """Which bond the ten-year yield is of, and a check of the rule book's repo rate."""
    said, now = [], {s.line.series: s.now for s in seen}
    bond = [points(ctx, n, day) for n in ("in.10y_coupon", "in.10y_year")]
    if (ten := now.get("in.10y")) and all(bond):
        coupon, year = (f[-1] for f in bond)
        if coupon.period_end == year.period_end == ten.period_end:
            said.append(f"The ten-year yield is of the {coupon.value:.2f}% government bond of "
                        f"{year.value:.0f}, on {say_day(ten.period_end)}, from RBI.")  # fmt: skip
    repo, shown = now.get("in.repo_rate"), points(ctx, "in.rbi_repo", day)
    if repo and shown and shown[-1].value != repo.value:
        said.append(f"RBI's page names a repo rate of {shown[-1].value:g}%, the rule book of "
                    f"Finbuzz {repo.value:g}%. Trust RBI's page.")  # fmt: skip
    return said


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _closes(ctx: Context, index: str, day: date, market: str) -> pd.Series | None:
    try:
        return index_rows(ctx, index, day, YEARS_BACK * 250, market)["close"]
    except DataGap:
        return None


def followed(line: Line, found: Sequence[Figure], closes: pd.Series | None) -> list | None:
    """What the index did in the 63 trading days after each value that moved like the last one,
    counted from the first close after its publication. None below eight finished cases."""
    if closes is None or line.every <= 7 or len(found) < 2:
        return None
    last = found[-1].value - found[-2].value
    if abs(last) < STEADY:
        return None
    moves = []
    for one, two in zip(found, found[1:], strict=False):
        if (two.value - one.value) * last <= 0 or abs(two.value - one.value) < STEADY:
            continue
        start = int(closes.index.searchsorted(pd.Timestamp(two.known_on), side="right"))
        if two.known_on < closes.index[0].date() or start + QUARTER >= len(closes):
            continue
        moves.append((closes.iloc[start + QUARTER] / closes.iloc[start] - 1) * 100)
    if len(moves) < FEWEST_CASES:
        return None
    rose = sum(m > 0 for m in moves)
    return [line.name, "up" if last > 0 else "down", len(moves),
            round(float(pd.Series(moves).median()), 1), rose]  # fmt: skip


def _chart(one: Standing, found: Sequence[Figure]) -> Picture:
    shown = found[-60:]
    return Picture(title=one.line.name, unit=one.line.unit, x=[f.period_end for f in shown],
                   series={one.line.name: [round(f.value, 2) for f in shown]})  # fmt: skip

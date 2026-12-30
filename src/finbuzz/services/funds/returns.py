"""What a fund really gave: every holding period and not only the last one."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from pydantic import Field

from finbuzz.finance import funds, risk
from finbuzz.finance.returns import NoRate, cagr, rolling, xirr, years_between
from finbuzz.services.funds.common import (
    FUND_HELP,
    SERVICE,
    Fund,
    day_of,
    fund,
    growth_only,
    percent,
    values,
)  # fmt: skip
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.priced import corrected
from finbuzz.services.rows import Money
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

PERIODS = (1, 3, 5, 10)
USUAL_YEARS = 10
OLD_VALUE = 10
"""Days after which the last value of a fund is no longer today's."""
MONTHS_TO_SORT = 12
FEW = 250
"""Fewer windows than this overlap so much that they show little."""


class ReturnsInput(Given):
    fund: str = Field(min_length=3, max_length=200, description=FUND_HELP)
    start: date | None = Field(
        None, description=f"First day to look at. Empty: {USUAL_YEARS} years ago"
    )
    end: date | None = Field(None, description="Last day. Empty: today")
    compare_with: str = Field(
        "", max_length=200, description="Something to measure it against: the number of an index "
        "fund, which holds the dividends, or an index such as NIFTY50, which does not. Or the name "
        "of a list of your own under var/import/series, such as nifty50.tri"
    )  # fmt: skip
    changed_on: date | None = Field(
        None, description="If the fund became another kind of fund or took over another one: the "
        "day. Only what came after it counts"
    )  # fmt: skip
    monthly: Money | None = Field(
        None, gt=0, description="A monthly payment in rupees, to see what it became. Empty: 1,000 "
        "as an example"
    )  # fmt: skip


@capability(
    id="funds.returns", service=SERVICE, title="What a fund really gave",
    does="The worst, middle and best return of every holding period, the deepest fall, and "
    "monthly payments against all at once", items=("N-32", "X-AF-9"), slow=True,
    example={"fund": "122639", "compare_with": "NIFTY50", "monthly": 10000},
)  # fmt: skip
def returns(ctx: Context, given: ReturnsInput) -> Answer:
    today = local_day("IN")
    end = min(given.end or today, today)
    start = given.start or date(end.year - USUAL_YEARS, end.month, 1)
    if start >= end:
        raise CannotDo("the first day must be before the last one")
    held = fund(ctx, given.fund)
    growth_only(held)
    ctx.progress("Reading the values of the fund")
    before, line = _parts(values(ctx, held.number, start, end), given.changed_on)
    first, last = day_of(line, 0), day_of(line, -1)
    if len(line) < 2 or years_between(first, last) < 1:
        raise CannotDo(f"there are values from {first:%d %b %Y} to {last:%d %b %Y} only. A return "
                       "a year needs one year", "too_short")  # fmt: skip
    yard, name, about = _yardstick(ctx, given.compare_with, first, last)
    windows = {y: found for y in PERIODS if len(found := rolling(line, y))}
    theirs = {y: rolling(yard, y) for y in windows} if yard is not None else {}
    if not windows:
        raise CannotDo("a return a year needs one year and a day or two more", "too_short")
    fall = risk.max_drawdown(line)
    each = float(given.monthly or 1000)
    put = funds.monthly(line, each)
    once = funds.at_once(line, put.paid)
    try:
        put_rate: float | None = xirr(put.flows(last))
    except NoRate:
        put_rate = None
    whole = cagr(float(line.iloc[0]), float(line.iloc[-1]), years_between(first, last))
    longest = max(windows)
    worst = windows[longest].min()
    old = (today - last).days > OLD_VALUE and given.end is None
    return Answer(
        headline=f"{held.name} gave {show(percent(whole), '%')} a year from {first:%d %b %Y} to "
        f"{last:%d %b %Y}. Whoever held it for {_years(longest)} got between "
        f"{show(percent(worst), '%')} and {show(percent(windows[longest].max()), '%')} a year.",
        facts=[
            Fact(label="Return a year", value=percent(whole), unit="%",
                 how="steady rate from the first value to the last"),
            Fact(label="Deepest fall", value=percent(fall.depth), unit="%",
                 how="from the highest value before it"),
            Fact(label="Paid in monthly", value=round(put.paid, 2), unit="INR"),
            Fact(label="Became, paid monthly", value=round(put.worth, 2), unit="INR",
                 how="units bought on the same day of each month x last value"),
            Fact(label="Return a year, paid monthly", value=percent(put_rate), unit="%",
                 how="the yearly rate that fits all payments"),
            Fact(label="Became, all at once", value=round(once, 2), unit="INR",
                 how="the same money on the first day"),
        ],
        tables=[
            _windows(windows, theirs, name), _wins(line, windows),
            Table(title="The deepest fall", columns=["High on", "Low on", "Back on"],
                  rows=[[fall.peak, fall.trough, fall.back or "not yet"]]),
            *_old_part(before),
        ],
        charts=_charts(line, yard, name),
        notes=[
            "The past, and after the costs of the fund. It says nothing sure about what comes. "
            "Before your own tax, exit load and stamp duty.",
            *about, *_doubts(ctx, held, given, first, windows),
            *([f"The last value is from {last:%d %b %Y}. The fund may have ended or been joined "
               "with another one."] if old else []),
        ],
        data={
            "fund": held.number, "name": held.name, "yearly": whole, "fall": fall.depth,
            "monthly": {"paid": put.paid, "worth": put.worth, "yearly": put_rate, "once": once},
            "windows": {y: {"worst": float(w.min()), "middle": float(w.median()),
                            "best": float(w.max())} for y, w in windows.items()},
        },
        status="stale" if old else "ok", reason_code="old_value" if old else "",
        as_of=last, market="IN",
    )  # fmt: skip


def _years(count: int) -> str:
    return "one year" if count == 1 else f"{count} years"


def _parts(line: pd.Series, changed: date | None) -> tuple[pd.Series | None, pd.Series]:
    if changed is None:
        return None, line
    at = pd.Timestamp(changed)
    before, after = line[line.index < at], line[line.index >= at]
    if after.empty:
        raise CannotDo(f"there is no value on or after {changed:%d %b %Y}")
    return before, after


def _yardstick(
    ctx: Context, text: str, first: date, last: date
) -> tuple[pd.Series | None, str, list[str]]:
    """The values to measure against, their name, and what is missing in them."""
    text = text.strip()
    if not text:
        return None, "", ["Compare it with an index fund of the same kind to see whether it was "
                          "worth its cost."]  # fmt: skip
    if text.isdigit():
        other = fund(ctx, text)
        growth_only(other)
        return values(ctx, other.number, first, last), other.name, []
    if "." in text:
        points = ctx.data.series(text.lower())
        days = pd.DatetimeIndex([p.period_end for p in points])
        line = pd.Series([p.value for p in points], index=days).sort_index()
        line = line[(line.index >= pd.Timestamp(first)) & (line.index <= pd.Timestamp(last))]
        if len(line) < 2:
            raise CannotDo(f"your list {text} has no values for these days")
        return line, text, [f"{text} is a list of your own. Whether it holds the dividends, only "
                            "you know."]  # fmt: skip
    text = text.upper()
    bars = corrected(ctx.data.bars(text, first, last))
    if ctx.data.instrument(text).kind != "index":
        raise CannotDo(f"{text} is no index. Enter an index or the number of a fund")
    return bars.frame()["close"], text, [
        f"{text} is a price index without dividends, so the fund looks better than it was, "
        "by about the dividends of the index each year. An index fund is the fair yardstick.",
        *bars.notes,
    ]  # fmt: skip


def _windows(windows: dict[int, pd.Series], theirs: dict[int, pd.Series], name: str) -> Table:
    rows = []
    for years, found in windows.items():
        row = [_years(years), len(found), *map(percent, (found.min(), found.median(), found.max())),
               percent(float((found < 0).mean()))]  # fmt: skip
        if theirs:
            both = pd.concat([found, theirs[years]], axis=1, join="inner").dropna()
            beat = float((both.iloc[:, 0] > both.iloc[:, 1]).mean()) if len(both) else None
            row += [percent(beat)]
        rows.append(row)
    return Table(
        title="Every holding period", rows=rows,
        columns=["Held for", "Periods", "Worst", "Middle", "Best", "Ended with a loss",
                 *(["Better than the yardstick"] if theirs else [])],
        units=["", "", "%", "%", "%", "%", *(["%"] if theirs else [])],
    )  # fmt: skip


def _wins(line: pd.Series, windows: dict[int, pd.Series]) -> Table:
    found = {y: funds.once_wins(line, y) for y in windows}
    return Table(
        title="The same money, all at once or monthly",
        columns=["Held for", "Start months tried", "All at once ended higher"],
        units=["", "", "%"],
        rows=[[_years(y), w.windows, percent(w.share)] for y, w in found.items() if w],
    )  # fmt: skip


def _old_part(before: pd.Series | None) -> list[Table]:
    if before is None or len(before) < 2:
        return []
    first, last = day_of(before, 0), day_of(before, -1)
    years = years_between(first, last)
    whole = cagr(float(before.iloc[0]), float(before.iloc[-1]), years) if years >= 1 else None
    return [Table(title="Before the change, not counted above",
                  columns=["From", "To", "Return a year"], units=["", "", "%"],
                  rows=[[first, last, percent(whole)]])]  # fmt: skip


def _charts(line: pd.Series, yard: pd.Series | None, name: str) -> list[Chart]:
    """100 rupees on the first common day, at the end of each month."""
    lines = {"The fund": line} | ({name: yard} if yard is not None else {})
    table = pd.concat(lines, axis=1).ffill().dropna().resample("ME").last().dropna()
    if table.empty:
        return []
    grown = table / table.iloc[0] * 100
    return [Chart(title="100 rupees over time", x=[d.date() for d in grown.index], unit="INR",
                  series={str(c): [round(v, 2) for v in grown[c]] for c in grown})]  # fmt: skip


def _doubts(
    ctx: Context, held: Fund, given: ReturnsInput, first: date, windows: dict[int, pd.Series]
) -> list[str]:  # fmt: skip
    said = []
    if held.commission:
        said.append("This plan is not called direct, so a commission is taken from it every year. "
                    "'Direct against regular plan' shows how much.")  # fmt: skip
    if few := [_years(y) for y, w in windows.items() if len(w) < FEW]:
        said.append(f"There are only few periods of {' and '.join(few)}, and they overlap. They "
                    "are nearly one and the same period.")  # fmt: skip
    if given.changed_on is None:
        said.append("The data holds only today's name. If the fund was joined with another one or "
                    "became another kind of fund, enter the day.")  # fmt: skip
        sorted_on = ctx.data.rule("fund.fixed_kinds").start
        if sorted_on and first < sorted_on + timedelta(MONTHS_TO_SORT * 30):
            said.append(f"On {sorted_on:%d %b %Y} SEBI had all open funds sorted into fixed kinds, "
                        "and many were joined or changed in the months after. Values from before "
                        "may belong to another kind of fund.")  # fmt: skip
    return said

"""Did a planned breakout happen during the day, on five-minute prices? It places no order."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap, Slot, Slots
from finbuzz.finance import intraday
from finbuzz.finance.intraday import REFERENCES, STEP, Levels, Verdict
from finbuzz.services import saving
from finbuzz.services.charts.common import SERVICE
from finbuzz.services.charts.hours import day_chart, hours
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens.common import US_TUNED, usual_limit
from finbuzz.services.theses.store import Symbol

LOOK_BACK = 45
"""Days in which 20 full sessions fit, also around holidays."""
CLOCK = re.compile(r"([01]?\d|2[0-3])[:.]([0-5]\d)")
WORDS = {
    "SESSION_SLOT_MISSING": "five minutes of the day have no price, so nothing after them counts",
    "REFERENCE_SESSION_INCOMPLETE": "the usual volume is not known: prices of the days before miss",
    "REFERENCE_VOLUME_NONPOSITIVE": "the usual volume of these five minutes is zero in the data",
    "NEXT_BAR_MISSING": "the five minutes after the breakout have no price",
    "STRUCTURAL_STOP_TOUCHED_BEFORE_CONFIRMATION": "the price touched the stop before a breakout",
    "NO_NEXT_REGULAR_BAR": "it broke out in the last five minutes, too late to buy that day",
    "SIGNAL_WINDOW_ENDED": "the five minutes to act on it are over",
    "CHECK_CURRENT_EXECUTABLE_PRICE_MANUALLY": "check the price now: it must still be between the "
    "pivot and your highest price",
    "AWAITING_COMPLETED_NEXT_BAR_FOR_REPLAY": "the next five minutes are not over",
    "NEXT_OPEN_OUTSIDE_BUY_RANGE": "the next price was already outside your range",
    "MODELED_NEXT_OPEN_NOT_AN_ACTUAL_FILL": "the next price was inside your range",
    "SESSION_ENDED_WITHOUT_CONFIRMATION": "no five minutes met every rule",
    "NO_COMPLETED_QUALIFYING_CROSS": "no five minutes met every rule so far",
}
FIRST = {
    "CONFIRMED": "{s} broke out in the five minutes to {at}",
    "REPLAY_ELIGIBLE": "{s} broke out in the five minutes to {at}, and could be bought after it",
    "EXPIRED": "{s} broke out in the five minutes to {at}, and it is too late to act on it",
    "SKIP": "No entry in {s}", "WAIT": "No entry in {s} yet",
    "INVALIDATED": "The plan for {s} is over", "DATA_INSUFFICIENT": "{s} cannot be judged",
    "LOCKED": "{s} rose to a usual upper limit, where often nobody sells",
}  # fmt: skip
UNKNOWN = "DATA_INSUFFICIENT"


class EntryInput(Given):
    symbol: Symbol = Field(description="Exchange symbol of the share, such as INFY")
    pivot: float = Field(gt=0, description="The price it must close above, from your plan")
    stop: float = Field(gt=0, description="The stop of your plan")
    most: float = Field(gt=0, description="The highest price at which you would still buy")
    planned_on: date = Field(description="The day you fixed these three prices")
    planned_at: str = Field(
        max_length=12, description="The time you fixed them, such as 18:30. A plan made during the "
        "day it is for does not count",
    )  # fmt: skip
    on: date | None = Field(None, description="The day to check. Empty: today")
    other_days: Literal["whole days", "same five minutes"] = Field(
        "whole days", description="What must be there of the 20 days before to know the usual "
        "volume. Same five minutes is less strict and only for a past day",
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")


@capability(
    id="charts.entry_check", service=SERVICE, title="Check a breakout during the day",
    does="Reads five-minute prices and says whether your planned breakout happened: a close above "
    "the pivot, in the upper part of its range, on 1.5 times the usual volume. It places no order",
    items=("skill:vcp-intraday-entry", "X-AT-014"), private=True,
    example={"symbol": "INFY", "pivot": 1650, "stop": 1560, "most": 1680,
             "planned_on": "2025-12-15", "planned_at": "18:30", "on": "2025-12-16"},
)  # fmt: skip
def entry_check(ctx: Context, given: EntryInput) -> Answer:
    levels = Levels(given.pivot, given.stop, given.most)
    if why := intraday.unusable(levels):
        raise CannotDo(why, "levels")
    ctx.own("your plan")
    now = saving.now(given.market)
    day = given.on or now.date()
    past = day < now.date()
    if day > now.date():
        raise CannotDo("this day has not come yet", "on")
    if given.other_days == "same five minutes" and not past:
        raise CannotDo("for today the 20 days before must be whole", "other_days")
    sessions = _sessions(ctx, day, given.market)
    if day not in sessions:
        raise CannotDo(f"the market was closed on {day:%d %b %Y}", "on")
    _in_time(given, sessions, day)
    held = ctx.data.minutes(given.symbol, sessions[0], market=given.market)
    bars = {s.start: s for s in held.rows}
    _no_split(ctx, given, sessions[0], now.date())
    grids = {d: intraday.grid(*hours(d, given.market)) for d in sessions}
    if past and not any(t in bars for t in grids[day]):
        raise DataGap("no_minutes", f"there are no five-minute prices of {given.symbol} for the "
                      f"normal hours of {day:%d %b %Y}")  # fmt: skip
    before, other = _references(sessions, day, grids, bars, given.market)
    found = intraday.judge(
        grids[day], bars, [grids[d] for d in before], levels, now, past=past,
        same_slot=given.other_days == "same five minutes",
    )  # fmt: skip
    limit = _limit(ctx, given, found, bars, sessions[sessions.index(day) - 1])
    return _answer(given, day, held, grids[day], found, limit, other, now, past)


def _sessions(ctx: Context, day: date, market: str) -> list[date]:
    return list(ctx.data.trading_days(day - timedelta(LOOK_BACK), day, market=market))


def _in_time(given: EntryInput, sessions: list[date], day: date) -> None:
    """A plan made after the open could know the breakout already."""
    clock = CLOCK.fullmatch(given.planned_at.strip())
    if not clock:
        raise CannotDo("write the time as hours and minutes, such as 18:30", "planned_at")
    zone = saving.ZONES[given.market]
    made = datetime.combine(given.planned_on, time(*map(int, clock.groups())), zone)
    at = sessions.index(day)
    if at < 1:
        raise DataGap("no_trading_day", "the trading day before is not known")
    closed, opens = hours(sessions[at - 1], given.market)[1], hours(day, given.market)[0]
    if not closed <= made < opens:
        raise CannotDo(
            f"a plan for {day:%d %b %Y} is fixed between the close of "
            f"{sessions[at - 1]:%d %b %Y} and the opening of that day. Yours is of "
            f"{made:%d %b %Y, %H:%M}", "planned_on"
        )  # fmt: skip


def _no_split(ctx: Context, given: EntryInput, first: date, today: date) -> None:
    """Nobody confirms how the source corrects old five-minute prices, so none is compared."""
    for a in ctx.data.actions(given.symbol, market=given.market):
        if a.kind in ("split", "bonus") and first <= a.ex_day <= today:
            raise DataGap("split_inside", f"{given.symbol} had a {a.kind} on {a.ex_day:%d %b %Y}. "
                          "Prices and volumes of five minutes before and after it cannot be "
                          "compared safely")  # fmt: skip


def _references(
    sessions: Sequence[date], day: date, grids: Mapping[date, list[datetime]],
    bars: Mapping[datetime, Slot], market: str,
) -> tuple[list[date], list[date]]:  # fmt: skip
    """The 20 full sessions before the day, and days with other hours, such as Diwali."""
    usual = max(len(g) for g in grids.values())
    traded = {t.astimezone(saving.ZONES[market]).date() for t in bars}
    found, other = [], []
    for d in reversed([d for d in sessions if d < day]):
        if len(found) == REFERENCES:
            break
        evening = d in traded and not any(t in bars for t in grids[d])
        if len(grids[d]) < usual or evening or d.weekday() > 4:
            other.append(d)
        else:
            found.append(d)
    return found, other


def _limit(
    ctx: Context, given: EntryInput, found: Verdict, bars: Mapping[datetime, Slot], before: date
) -> str:
    """At its upper limit a share has often no seller, so a breakout there cannot be bought."""
    if given.market != "IN" or found.status not in ("CONFIRMED", "REPLAY_ELIGIBLE", "EXPIRED"):
        return ""
    close = ctx.data.bars(given.symbol, before, before, adjusted=False).last.close
    move = bars[found.signal].close / close - 1
    band = usual_limit(100 * move) if move > 0 else None
    return (
        f"{100 * move:.1f}% above the close before, and {band:g}% is a usual limit" if band else ""
    )


def _answer(
    given: EntryInput, day: date, held: Slots, today: list[datetime], found: Verdict, limit: str,
    other: list[date], now: datetime, past: bool,
) -> Answer:  # fmt: skip
    zone, money = saving.ZONES[given.market], held.currency
    status = "LOCKED" if limit else found.status
    over = f"{(found.signal + STEP).astimezone(zone):%H:%M}" if found.signal else ""
    rows = [s for s in held.rows if today[0] <= s.start < today[-1] + STEP]
    marks = [{"y": given.pivot, "label": "pivot"}, {"y": given.stop, "label": "stop"},
             {"y": given.most, "label": "highest price"}]  # fmt: skip
    chart = day_chart(f"{given.symbol} on {day:%d %b %Y}", rows, zone, money, marks=marks)
    notes = ["A breakout must close above the pivot after a close at or below it, in the upper "
             "40% of its range, on 1.5 times the median volume of the same five minutes on the 20 "
             "full days before. A touch of the stop comes first."]  # fmt: skip
    if not past:
        last = f"{(rows[-1].start + STEP).astimezone(zone):%H:%M}" if rows else "none"
        notes.insert(0, f"The newest price is of {last}, and it is {now:%H:%M}. This source can "
                     "be late, so this is no live alert.")  # fmt: skip
    if other:
        notes.append("Not compared, because the market had other hours: "
                     f"{', '.join(f'{d:%d %b %Y}' for d in sorted(other))}.")  # fmt: skip
    if given.other_days != "whole days":
        notes.append("The less strict comparison was used: parts of the days before may miss.")
    paid = found.paid
    return Answer(
        headline=f"{FIRST[status].format(s=given.symbol, at=over)}: "
        f"{limit or WORDS[found.reason]}.",
        facts=[
            Fact(label="Volume against the usual", unit="times",
                 value=None if found.volume is None else round(found.volume, 2)),
            Fact(label="Price of the next five minutes", value=found.next_open, unit=money),
            Fact(label="The same with a slip of 0.05%", unit=money,
                 value=None if paid is None else round(paid, 2)),
            Fact(label="Loss for one share at your highest price", unit=money,
                 value=round(given.most - given.stop, 2)),
        ],
        tables=[Table(title="Your plan", columns=["Pivot", "Stop", "Highest price"],
                      units=[money] * 3, rows=[[given.pivot, given.stop, given.most]])],
        charts=[chart] if rows else [], notes=[*notes, US_TUNED], output_class="security_opinion",
        as_of=day, market=given.market,
        data={"symbol": given.symbol, "day": day, "status": status.lower(), "why": found.reason,
              "at": over, "volume_ratio": found.volume, "next_open": found.next_open},
        status="partial" if found.status == UNKNOWN else "ok",
        reason_code="cannot_judge" if found.status == UNKNOWN else "",
    )  # fmt: skip

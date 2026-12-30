"""Results days, dividends, splits and meetings of companies."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta

from pydantic import Field

from finbuzz.data.contracts import DataGap, Event
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market.common import (
    OnDay,
    local_day,
    members_gap,
    say_day,
    title,
)
from finbuzz.services.market.saves import exact
from finbuzz.services.news.common import SERVICE, followed, known_on
from finbuzz.services.theses.store import Symbol

MOST_MEMBERS = 60


def shares(ctx: Context, symbols: Sequence[str], index: str, day: date) -> tuple[list[str], str]:
    """The members of an index, the shares named, or those of the user's trade ideas."""
    if not index:
        return followed(ctx, symbols)
    try:
        members = [i.symbol for i in ctx.data.members(index, day)]
    except DataGap as gap:
        raise members_gap(index, gap) from gap
    if len(members) > MOST_MEMBERS:
        raise CannotDo(
            f"{title(index)} has {len(members)} members. Each is asked for by itself, so take an "
            f"index with at most {MOST_MEMBERS}", "too_many",
        )  # fmt: skip
    return members, ""


def coming(
    ctx: Context, names: Sequence[str], start: date, days: int, known_on: date | None = None
) -> tuple[list[Event], list[str]]:
    end = start + timedelta(days)
    try:
        found = ctx.data.events(start, end, symbols=list(names), known_on=known_on, as_far=True)
    except DataGap as gap:
        raise DataGap(gap.reason_code, exact(gap.reason), gap.status) from gap
    once = {(e.symbol, e.kind, e.day): e for e in reversed(list(found))}
    dated = sorted(once.values(), key=lambda e: (e.day, e.symbol, e.kind))
    return dated, [exact(n) for n in found.notes]


class CalendarInput(OnDay):
    symbols: list[Symbol] = Field(
        [], max_length=100,
        description="Shares, such as INFY, one on each line. Empty: those of your trade ideas",
    )  # fmt: skip
    index: str = Field("", max_length=40, description="Or all members of an index, such as NIFTY50")
    ahead: int = Field(30, ge=1, le=180, description="Days to look ahead")
    only_results: bool = Field(False, description="Tick to see results days only")


@capability(
    id="news.calendar", service=SERVICE, title="Company events ahead",
    does="Shows results days, dividends, bonus shares, splits and meetings of your shares or of "
         "an index",
    items=("skill:earnings-calendar", "X-AT-039", "N-38", "X-DIV-11"),
    example={"symbols": ["INFY"]}, private=True, slow=True, explains=False,
)  # fmt: skip
def calendar(ctx: Context, given: CalendarInput) -> Answer:
    start = given.on or local_day("IN")
    names, whose = shares(ctx, given.symbols, given.index, start)
    found, said = coming(ctx, names, start, given.ahead, known_on(given.on))
    if given.only_results:
        found = [e for e in found if e.kind == "results"]
    kinds = Counter(e.kind for e in found)
    without = sorted(set(names) - {e.symbol for e in found})
    first = found[0] if found else None
    return Answer(
        headline=f"{len(found)} events on {len(names)} shares in the next {given.ahead} days. The "
                 f"first is on {say_day(first.day)}."
        if first else f"No event is known on these shares in the next {given.ahead} days.",
        facts=[Fact(label="Events", value=len(found)),
               Fact(label="Results days", value=kinds["results"]),
               Fact(label="Dividends", value=kinds["dividend"]),
               Fact(label="Shares without a known event", value=len(without))],
        tables=[
            Table(title="Events by day", columns=["Day", "Share", "Kind", "Event", "Told by"],
                  rows=[[e.day, e.symbol, e.kind.replace("_", " "), e.title, e.source.provider]
                        for e in found]),
            Table(title="Shares without a known event", columns=["Share"],
                  rows=[[n] for n in without]),
        ],
        notes=[*([whose] if whose else []), *said,
               "A company may move its results day, and a day given by Yahoo can be an estimate. "
               "The time of day is not known. A share without an event may still have one that no "
               "source here has."],
        as_of=start,
        data={"events": [{"day": e.day, "symbol": e.symbol, "kind": e.kind, "title": e.title}
                         for e in found], "without": without},
    )  # fmt: skip

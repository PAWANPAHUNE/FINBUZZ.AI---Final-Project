"""What was told about the shares you follow, and what is still to come for them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, NamedTuple

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.data.order import INDIA, PRESS
from finbuzz.finance import stories
from finbuzz.finance.notices import NOTICE
from finbuzz.finance.stories import Story, Told, Weight
from finbuzz.services.kit import Answer, Context, Fact, Table, capability
from finbuzz.services.market.common import (
    INDICES,
    OnDay,
    frame,
    index_rows,
    local_day,
    reading_day,
    sector_of,
)
from finbuzz.services.news.calendar import coming
from finbuzz.services.news.common import (
    BY_RULE,
    HEADLINES,
    SERVICE,
    companies_of,
    followed,
    known_on,
    told,
)
from finbuzz.services.priced import corrected_only
from finbuzz.services.theses.store import Symbol

CLOSE = time(15, 30)
WEIGHTY = 5
"""The original looks closer at events above this weight."""
OTHERS = {"GOLDBEES": 0.5, "fx.usdinr": 0.3}
"""Gold and the rupee, and from which percent of a day their move is more than small."""


class Followed(OnDay):
    symbols: list[Symbol] = Field(
        [], max_length=100,
        description="Shares, such as INFY, one on each line. Empty: those of your trade ideas",
    )  # fmt: skip


class MonitorInput(Followed):
    days: int = Field(10, ge=1, le=30, description="Days to look back")
    forward: Literal["single event", "confirms", "new direction", "against"] = Field(
        "single event", description="What the events mean for the time ahead, if you judge it"
    )


NAMED = frozenset({"google_news", *PRESS})
APART = "From the same feed, does not name the company"


class Read(NamedTuple):
    """The events of a look: those that name a share asked for, and the others."""

    named: list[Story]
    others: list[Story]


def collected(ctx: Context, names: Sequence[str], days: int, on: date | None) -> Read:
    """Reports up to and with that day, each event once. A report is of the shares it names, by
    headline or text; what names none of them is kept apart."""
    items = ctx.data.news(list(names), days=days, known_on=known_on(on))
    companies = companies_of(ctx, names)
    named, others = [], []
    for item in items:
        # A notice is filed under the company; its words may be anything. A headline of a paper was
        # compared with the names of all listed companies when it came.
        if item.kind == NOTICE or item.source.provider in NAMED:
            ours = [c for c in companies if c.symbol in item.symbols]
        else:
            ours = [c for c in companies if c.named_in(f"{item.title}. {item.text}")]
        heading = told(item)
        if ours:
            own = frozenset(w for c in ours for n in c.names for w in stories.words(n))
            named.append(replace(heading, symbols=tuple(c.symbol for c in ours), own=own))
        else:
            others.append(heading)
    return Read(stories.stories(named), stories.stories(others))


def apart(found: Sequence[Story], most: int = 40) -> Table:
    """What came in a share's feed without naming it: shown, and weighed with nothing."""
    none = Weight(0, 1.0, 0.0)
    return reports([(s, None, none) for s in found[:most]], APART)


def left_apart(found: Sequence[Story]) -> str:
    count = len(found)
    one = "does" if count == 1 else "do"
    return f" {count} more from the same feed {one} not name the company." if count else ""


def answered(told: Told, days: pd.DatetimeIndex) -> date | None:
    """The first trading day whose prices can answer a report of that moment. A notice without a
    time is compared with its own day."""
    local = told.at.astimezone(INDIA)
    first = local.date() + timedelta(told.timed and local.time() >= CLOSE)
    place = days.searchsorted(pd.Timestamp(first))
    return days[place].date() if place < len(days) else None


def _moves(ctx: Context, name: str, day: date) -> pd.Series:
    """Percent from close to close, by day. Empty when there are no prices."""
    try:
        rows = index_rows(ctx, name, day, 40)
    except DataGap:
        return pd.Series(dtype=float)
    return rows["close"].pct_change(fill_method=None) * 100


def _others(ctx: Context, day: date) -> dict[date, int]:
    """How many of gold and the rupee moved more than a little on each day."""
    count: Counter[date] = Counter()
    for name, least in OTHERS.items():
        if "." in name:
            try:
                points = [p for p in ctx.data.series(name, known_on=day) if p.value is not None]
            except DataGap:
                continue
            held = pd.Series({pd.Timestamp(p.period_end): p.value for p in points}, dtype=float)
            moved = held.sort_index().tail(40).pct_change() * 100
        else:
            moved = _moves(ctx, name, day)
        count.update(d.date() for d in moved.index[moved.abs() >= least])
    return dict(count)


def weighed(
    ctx: Context, found: Sequence[Story], names: Sequence[str], day: date, forward: str
) -> list[tuple[Story, float | None, Weight | None]]:
    """Every event with the move of its share on the day that answered it, and its weight."""
    start = day - timedelta(70)
    bars, _ = corrected_only(*ctx.data.many_bars(list(names), start, day, known_on=day))
    moved = {n: frame(b)["close"].pct_change(fill_method=None) * 100 for n, b in bars.items()}
    index = _moves(ctx, "NIFTY50", day)
    try:
        sectors = sector_of(ctx, list(names), day)
    except DataGap:
        sectors = {}
    of_sector = {s: _moves(ctx, s, day) for s in set(sectors.values()) if s in INDICES}
    others = _others(ctx, day)
    made = []
    for story in found:
        name = next((s for s in story.symbols if s in moved), None)
        on = answered(story.first, moved[name].index) if name else None
        if name is None or on is None or pd.isna(moved[name].get(pd.Timestamp(on))):
            made.append((story, None, None))
            continue
        at = pd.Timestamp(on)
        sector = of_sector.get(sectors.get(name, ""), pd.Series(dtype=float)).get(at)
        share = float(moved[name][at])
        made.append((story, share, stories.weigh(share, _some(sector), _some(index.get(at)),
                                                 others.get(on, 0), forward)))  # fmt: skip
    return made


def _order(row: tuple[Story, float | None, Weight | None]) -> tuple:
    """The weightiest first, among equals what the company told the exchange. What every company
    sends in its season, such as a closed trading window, comes last."""
    story, _, weight = row
    return story.routine, -(weight.score if weight else 0), not story.official


def _some(value: float | None) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _when(told: Told) -> str:
    form = "%d %b %Y %H:%M" if told.timed else "%d %b %Y"
    return told.at.astimezone(INDIA).strftime(form)


def reports(found: Sequence[tuple[Story, float | None, Weight | None]], title: str) -> Table:
    return Table(
        title=title, told=True, units=["", "", "", "", "", "%", "", "", ""],
        columns=["Share", "First told", "Kind", "Tone", "Headline", "Share moved", "Weight",
                 "Places that told it", "Story"],
        rows=[[", ".join(s.symbols), _when(s.first),
               s.kind, s.tone, s.first.shown, None if move is None else round(move, 2),
               weight.score if weight else None, len({t.who for t in s.told}), s.first.link]
              for s, move, weight in found],
    )  # fmt: skip


@capability(
    id="news.monitor", service=SERVICE, title="News on your shares",
    does="Collects the news on your shares, puts reports of one event together, and shows its "
         "tone, how the share moved and how weighty it was",
    items=("skill:market-news-analyst", "X-AT-040", "N-12", "X-DIV-03"),
    example={"symbols": ["INFY"]}, private=True, slow=True, explains=False,
    remade=datetime(2026, 12, 30, 5, tzinfo=UTC),
)  # fmt: skip
def monitor(ctx: Context, given: MonitorInput) -> Answer:
    names, whose = followed(ctx, given.symbols)
    ctx.progress("Reading the news")
    found, others = collected(ctx, names, given.days, given.on)
    ctx.progress("Comparing with the prices")
    rows = weighed(ctx, found, names, reading_day(ctx, given.on), given.forward)
    rows = sorted(rows, key=_order)
    heavy = [r for r in rows if r[2] and r[2].score > WEIGHTY and not r[0].routine]
    silent = [n for n in names if not any(n in s.symbols for s in found)]
    count = sum(len(s.told) for s in found)
    return Answer(
        headline=(f"{len(found)} events from {count} reports in {given.days} days, "
                  f"{len(heavy)} of them on a day of a large move." if found
                  else f"No news that names these shares in the last {given.days} days.")
        + left_apart(others),
        facts=[
            Fact(label="Events", value=len(found)),
            Fact(label="Reports", value=count),
            Fact(label="Weighty events", value=len(heavy),
                 how="weight above 5: how much the share, its sector or the market moved that day"),
            Fact(label="Shares without news", value=len(silent)),
        ],
        tables=[reports(rows[:40], "Events, the weightiest first"), _tones(names, found),
                apart(others)],
        notes=[*([whose] if whose else []), BY_RULE, HEADLINES,
               "Weight = points for the larger move of the day (share, sector or index) times how "
               "wide it went, changed by what you say about the time ahead. The steps are those of "
               "the original for the US, not calibrated for India. A move on the same day is no "
               "proof that the news caused it.",
               "A report after 15:30 is compared with the next trading day. A notice of which only "
               "the day is known is compared with its own day, although it may have come after the "
               "close."],
        as_of=given.on or local_day("IN"),
        data={"events": len(found), "reports": count, "weighty": len(heavy), "silent": silent,
              "stories": [_kept(s, move, w) for s, move, w in rows[:40]]},
    )  # fmt: skip


def _kept(story: Story, move: float | None, weight: Weight | None) -> dict:
    return {
        "symbols": list(story.symbols), "title": story.first.shown, "link": story.first.link,
        "at": story.first.at, "kind": story.kind, "tone": story.tone, "reports": len(story.told),
        "move": move, "weight": weight.score if weight else None,
    }  # fmt: skip


def _tones(names: Sequence[str], found: Sequence[Story]) -> Table:
    counts = {n: Counter(s.tone for s in found if n in s.symbols) for n in names}
    order = ("good", "bad", "mixed", "not clear")
    return Table(title="Tone for each share", columns=["Share", *(t.capitalize() for t in order)],
                 rows=[[n, *(c[t] for t in order)] for n, c in counts.items()])  # fmt: skip


class CatalystInput(Followed):
    back: int = Field(10, ge=1, le=30, description="Days of news to look back")
    ahead: int = Field(45, ge=1, le=120, description="Days of known events to look ahead")


@capability(
    id="news.catalysts", service=SERVICE, title="What can move your shares",
    does="Lists dated events ahead and recent events of a known kind, such as results, orders or "
         "a court case, for each share",
    items=("X-AT-041", "X-DIV-03"), example={"symbols": ["INFY"]}, private=True, slow=True,
    explains=False,
)  # fmt: skip
def catalysts(ctx: Context, given: CatalystInput) -> Answer:
    names, whose = followed(ctx, given.symbols)
    today = given.on or local_day("IN")
    notes, down = [whose] if whose else [], 0
    try:
        ahead, said = coming(ctx, names, today, given.ahead, known_on(given.on))
        notes += said
    except DataGap as gap:
        ahead, down = [], down + 1
        notes.append(f"Dates ahead are missing: {gap.reason}.")
    try:
        read = collected(ctx, names, given.back, given.on)
        found, others = [s for s in read.named if s.kind != "other"], read.others
    except DataGap as gap:
        if down:
            raise
        found, others, down = [], [], down + 1
        notes.append(f"News is missing: {gap.reason}.")
    kinds = Counter(s.kind for s in found) + Counter(e.kind for e in ahead)
    return Answer(
        headline=f"{len(ahead)} dated events in the next {given.ahead} days and {len(found)} "
                 f"recent ones on {len(names)} shares.",
        facts=[Fact(label="Events ahead", value=len(ahead)),
               Fact(label="Recent events", value=len(found)),
               Fact(label="Next event", value=ahead[0].day if ahead else None)],
        tables=[
            Table(title="Ahead", columns=["Day", "Share", "Kind", "Event"],
                  rows=[[e.day, e.symbol, e.kind.replace("_", " "), e.title] for e in ahead]),
            Table(title="Lately", told=True,
                  columns=["Share", "First told", "Kind", "Tone", "Headline", "Story"],
                  rows=[[", ".join(s.symbols), s.first.at.astimezone(INDIA).date(), s.kind, s.tone,
                         s.first.shown, s.first.link] for s in found[:40]]),
            apart(others),
        ],
        notes=[*notes, BY_RULE, HEADLINES,
               "An event on this list says that a share can move, not where to."],
        status="partial" if down else "ok", reason_code="source_missing" if down else "",
        as_of=today,
        data={"ahead": len(ahead), "recent": len(found), "kinds": dict(kinds)},
    )  # fmt: skip

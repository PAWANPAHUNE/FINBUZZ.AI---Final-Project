"""Do breakouts hold at the moment, and how long do falls last?"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd
from pydantic import Field

from finbuzz.finance import turns
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.market.breadth import MEMBERS_NOTE
from finbuzz.services.market.common import (
    INDICES,
    PRICED,
    SERVICE,
    US_LIMITS,
    OnDay,
    Universe,
    behind,
    reading_day,
    say_day,
    sector_of,
    too_few,
    universe,
)
from finbuzz.services.theses.store import Symbol

NEEDED = turns.HIGH_OF + turns.PAUSE + turns.HELD + 2 * turns.POOL
"""Trading days that can change the reading of one day and of the 20 days before."""
SHOWN = 60


class IndexMembers(OnDay):
    index: Symbol = Field(
        "NIFTY500", description="Index whose members are read, such as NIFTY500 or NIFTY50"
    )


def _whole(held: Universe, index: str, days: int) -> list[str]:
    """Stops when the last day has too few prices; says so for the days before."""
    priced = held.priced.tail(days)
    if priced.iloc[-1] < PRICED:
        raise too_few(held, held.member & held.closes.notna(), index)
    bad = int((priced < PRICED).sum())
    return [f"{bad} of the {days} days that count have prices for fewer than {PRICED:.0%} of the "
            "members."] if bad else []  # fmt: skip


@capability(
    id="market.breakouts", service=SERVICE, title="Do breakouts work now",
    does="Counts how many new 63-day highs were worth buying, over the last 20 trading days",
    items=("skill:breakout-breadth-analyzer",), example={"index": "NIFTY50"}, slow=True,
)  # fmt: skip
def breakouts(ctx: Context, given: IndexMembers) -> Answer:
    day = reading_day(ctx, given.on)
    held = universe(ctx, given.index, day, NEEDED + SHOWN)
    notes = _whole(held, given.index, NEEDED)
    events = turns.breakouts(held.column("open"), held.column("high"), held.closes, held.member)
    end = len(held.closes)
    now, before = turns.rate(events, end), turns.rate(events, end - turns.POOL)
    share = None if now.share is None else round(100 * now.share, 1)
    verdict = (
        "too few breakouts"
        if not now.enough
        else "breakouts hold"
        if (now.share or 0) >= turns.HALF
        else "breakouts fail"
    )
    line = [turns.rate(events, n) for n in range(end - SHOWN + 1, end + 1)]
    shown = held.closes.index[-SHOWN:]
    waiting = int(events["finish"].ge(end).sum())
    lost = int(events[events["finish"].between(end - turns.POOL, end - 1)]["worked"].isna().sum())
    said = f"{now.wins} of {now.count} breakouts held" if now.count else "No breakout is finished"
    return Answer(
        headline=f"{said} in the 20 trading days up to {say_day(day)}: {verdict}.",
        facts=[
            Fact(label="Breakouts that held", value=share, unit="%",
                 how="the close five days after the signal is above the next day's opening price, "
                     "after 0.1% cost each way"),
            Fact(label="Breakouts counted", value=now.count, how="30 are needed for a verdict"),
            Fact(label="The 20 days before", unit="%",
                 value=None if before.share is None else round(100 * before.share, 1)),
            Fact(label="Not finished yet", value=waiting),
            Fact(label="Left out, a price is missing", value=lost),
        ],
        tables=[_latest(events, held.closes.index)],
        charts=[Picture(title="Breakouts that held, 20 days pooled", unit="%",
                        x=list(shown.date),
                        series={"Held": [None if r.share is None or not r.enough
                                         else round(100 * r.share, 1) for r in line]})],
        notes=[US_LIMITS, *behind(ctx, given.on, day), MEMBERS_NOTE, *notes,
               "The original halves the size of new positions below 50% and gives no verdict under "
               "30 breakouts. Taxes and the real cost of a small share are not in it."],
        as_of=day,
        data={"day": day, "worked": now.wins, "judged": now.count, "share": share,
              "verdict": verdict},
    )  # fmt: skip


def _latest(events: pd.DataFrame, days: pd.DatetimeIndex) -> Table:
    rows = events.sort_values(["signal", "share"], ascending=[False, True]).head(20)
    says = {True: "held", False: "failed", None: "not known"}
    return Table(
        title="Latest breakouts", columns=["Share", "Day", "After five days"],
        rows=[[r.share, days[r.signal].date(),
               "not finished" if r.finish >= len(days) else says[r.worked]]
              for r in rows.itertuples()],
    )  # fmt: skip


class FallsInput(IndexMembers):
    years: int = Field(3, ge=1, le=10, description="Years of prices to look back over")


@capability(
    id="market.falls", service=SERVICE, title="How long falls last",
    does="How many trading days falls of 5% or more took from high to low, by sector",
    items=("skill:downtrend-duration-analyzer",), example={"index": "NIFTY50", "years": 1},
    slow=True,
)  # fmt: skip
def falls(ctx: Context, given: FallsInput) -> Answer:
    day = reading_day(ctx, given.on)
    held = universe(ctx, given.index, day, given.years * 250)
    notes = _whole(held, given.index, 1)
    members = held.member.columns[held.member.iloc[-1]]
    sectors = sector_of(ctx, list(members), day)
    found: dict[str, list[turns.Fall]] = defaultdict(list)
    short = 0
    for name in members:
        close = held.closes[name].dropna()
        if len(close) < 2 * turns.PAUSE + 1:
            short += 1
            continue
        found[sectors.get(name, "")] += turns.falls(close)
    every = [f for group in found.values() for f in group]
    whole = turns.lengths([f.days for f in every])
    if whole is None:
        raise CannotDo("no fall of 5% or more is finished in that time", "no_falls")
    groups = {n: g for n, held_ in found.items() if (g := turns.lengths([f.days for f in held_]))}
    depth = sorted(f.depth for f in every)[len(every) // 2]
    return Answer(
        headline=f"Half of the {whole.count} falls ended within {whole.middle:.0f} trading days, "
                 f"nine of ten within {whole.nine_tenths:.0f}.",
        facts=[
            Fact(label="Falls found", value=whole.count),
            Fact(label="Half ended within", value=round(whole.middle, 1), unit="days"),
            Fact(label="Average", value=round(whole.average, 1), unit="days"),
            Fact(label="A quarter ended within", value=round(whole.quarter, 1), unit="days"),
            Fact(label="Three quarters ended within", value=round(whole.three_quarters, 1),
                 unit="days"),
            Fact(label="Nine of ten ended within", value=round(whole.nine_tenths, 1), unit="days"),
            Fact(label="Middle depth", value=round(depth, 1), unit="%"),
        ],
        tables=[Table(
            title="By sector", columns=["Sector", "Falls", "Half ended within", "Average"],
            units=["", "", "days", "days"],
            rows=[[INDICES.get(n, n) or "In no sector index", g.count, round(g.middle, 1),
                   round(g.average, 1)]
                  for n, g in sorted(groups.items(), key=lambda x: x[1].middle)])],
        charts=[_spread([f.days for f in every])],
        notes=[*behind(ctx, given.on, day),
               *notes, *([f"{short} members have too few prices."] if short else []),
               "Only members of today are read, so companies that left the index are missing "
               "and real falls were longer and deeper.",
               "A fall counts from a high of 20 days on both sides to the lowest such low, 5% or "
               "more. A fall that still goes on is not in it.",
               "The original also groups by market value. No free source has market values of the "
               "past, so choose a smaller index instead."],
        as_of=day,
        data={"day": day, "count": whole.count, "quarter": whole.quarter, "middle": whole.middle,
              "three_quarters": whole.three_quarters, "nine_tenths": whole.nine_tenths,
              "groups": {n or "none": {"count": g.count, "middle": g.middle}
                         for n, g in groups.items()}},
    )  # fmt: skip


def _spread(days: list[int]) -> Picture:
    edges = [0, 10, 20, 30, 40, 60, 80, 120, 10_000]
    names = [f"{a + 1} to {b}" for a, b in zip(edges, edges[1:-1], strict=False)] + ["over 120"]
    counts = pd.cut(pd.Series(days), edges, labels=names).value_counts(sort=False)
    return Picture(title="Length of the falls in trading days", kind="bar", x=names,
                   series={"Falls": counts.tolist()})  # fmt: skip

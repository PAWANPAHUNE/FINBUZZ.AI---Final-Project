"""How many shares take part: the breadth of an index, and the part of it in an uptrend."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import NamedTuple

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import breadth, uptrend
from finbuzz.finance.breadth import Part
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.market.common import (
    INDICES,
    JUDGED,
    SERVICE,
    US_LIMITS,
    OnDay,
    Universe,
    behind,
    index_rows,
    reading_day,
    roster,
    say_day,
    title,
    too_few,
    universe,
    usable,
)
from finbuzz.services.theses.store import Symbol

WARM_UP = 200
SHOWN = 250
PART_NAMES = {
    "level": "Level and trend", "crossover": "Fast line against slow line",
    "cycle": "Place in the cycle", "bearish": "Warning flag", "percentile": "Rank in its past",
    "divergence": "Against the index", "overall": "Share in an uptrend",
    "sectors": "Sectors that take part", "rotation": "Which sectors lead",
    "momentum": "Speed", "distribution": "Selling days", "leaders": "Leading groups",
    "technical": "Condition of the index", "mood": "Mood",
}  # fmt: skip
WARNINGS = {
    "late_cycle": "Commodity sectors lead, which the method reads as late in a cycle.",
    "high_spread": "The strongest and the weakest sector are far apart.",
    "divergence": "Sectors of the same kind move in different ways.",
}


class BreadthInput(OnDay):
    index: Symbol = Field("NIFTY500", description="Index whose members are counted, such as "
                                                  "NIFTY500 or NIFTY50")  # fmt: skip
    history_days: int = Field(
        500, ge=60, le=1500,
        description="Trading days of breadth to work out. More days need more prices",
    )  # fmt: skip


def score_table(parts: Mapping[str, Part], weights: Mapping[str, float]) -> Table:
    return Table(
        title="Parts of the score", columns=["Part", "Score", "Weight", "What it says"],
        units=["", "", "%", ""],
        rows=[[PART_NAMES[n], None if p.score is None else round(p.score, 1),
               round(100 * weights[n]), p.says] for n, p in parts.items()],
    )  # fmt: skip


def from_parts(parts: Mapping[str, Part], names: Mapping[str, str] = PART_NAMES) -> str:
    """What the first line of a score adds when some of its parts are missing."""
    missing = [names[n].lower() for n, p in parts.items() if p.score is None]
    if not missing:
        return ""
    return (f", from {len(parts) - len(missing)} of {len(parts)} parts "
            f"(without {', '.join(missing)})")  # fmt: skip


def left_out(parts: Mapping[str, Part]) -> list[str]:
    missing = [PART_NAMES[n] for n, p in parts.items() if p.score is None]
    return (
        [f"Not in the score, the others count for more: {', '.join(missing)}."] if missing else []
    )


def coverage_facts(held: Universe, judged: pd.DataFrame) -> list[Fact]:
    members = int(held.member.iloc[-1].sum())
    priced = int((held.member & held.closes.notna()).iloc[-1].sum())
    return [
        Fact(label="Members on that day", value=members, unit="shares"),
        Fact(label="Members with a price", value=priced, unit="shares"),
        Fact(label="Members that could be judged", value=int(judged.iloc[-1].sum()), unit="shares",
             how="members with a price and 200 earlier ones"),
    ]  # fmt: skip


def judged_days(held: Universe, judged: pd.DataFrame, index: str) -> pd.Series:
    """True for the days with a reading. Stops when the last day has none."""
    good = usable(held, judged)
    if not good.iloc[-1]:
        raise too_few(held, judged, index)
    return good


def holes(good: pd.Series) -> list[str]:
    bad = int((~good.iloc[WARM_UP - 1 :]).sum())
    return [f"{bad} earlier days have too few prices and are left out."] if bad else []


MEMBERS_NOTE = (
    "Only shares that were in the index at that time are counted, from lists read once a month."
)


class Sectors(NamedTuple):
    found: dict[str, tuple[float, float]]
    """By sector index: the part of its members in an uptrend and the change of its average."""
    without: list[str]
    """Sectors with no reading."""
    unlisted: list[str]
    """Of those, the index codes of which no members are known at all."""
    listed: list[str]
    """Sectors read with the members of the day alone, as no earlier lists are known."""


def sector_trends(ctx: Context, day: date) -> Sectors:
    """For each Nifty sector index: the part of its own members in an uptrend on `day` and the
    change of its 10-day average."""
    held_by = Sectors({}, [], [], [])
    for name in [n for group in uptrend.INDIA_GROUPS for n in group]:
        try:
            held = universe(ctx, name, day, uptrend.YEAR + 30)
        except (CannotDo, DataGap):
            try:
                held = universe(ctx, name, day, uptrend.YEAR + 30, of_the_day=True)
            except (CannotDo, DataGap) as gap:
                held_by.without.append(INDICES[name])
                if gap.reason_code in ("no_members", "members_old"):
                    held_by.unlisted.append(name)
                continue
            held_by.listed.append(INDICES[name])
        judged, up = uptrend.states(held.closes, held.member)
        needed = (held.member.sum(axis=1) * JUDGED).clip(lower=FEWEST_IN_SECTOR)
        good = judged.sum(axis=1) >= needed
        rows = uptrend.with_trend(uptrend.ratio(judged, up)[good].tail(30)).dropna()
        if rows.empty or rows.index[-1].date() != day:
            held_by.without.append(INDICES[name])
            continue
        held_by.found[name] = (float(rows["ratio"].iloc[-1]), float(rows["slope"].iloc[-1]))
    return held_by


@capability(
    id="market.breadth", service=SERVICE, title="Market breadth",
    does="Whether the whole market rises or only a few big names: how many shares of an index "
         "take part in its move, 0 to 100",
    items=("skill:market-breadth-analyzer", "skill:breadth-chart-analyst", "X-DIV-01"),
    example={"index": "NIFTY50", "history_days": 300}, slow=True,
)  # fmt: skip
def market_breadth(ctx: Context, given: BreadthInput) -> Answer:
    day = reading_day(ctx, given.on)
    held = universe(ctx, given.index, day, given.history_days + WARM_UP - 1)
    taking = breadth.above_average(held.closes, held.member)
    middle = breadth.above_average(held.closes, held.member, 50)
    judged = held.member & held.closes.notna() & _long_enough(held.closes)
    good = judged_days(held, judged, given.index)
    share = taking.share[good]
    price, notes = _price(ctx, given.index, day, len(held.closes))
    rows = breadth.lines(share, price.reindex(share.index))
    score, parts = breadth.health(rows, *breadth.averages(rows))
    zone = breadth.zone(score) if score is not None else "no score"
    now, half = 100 * share.iloc[-1], 100 * middle.share.iloc[-1]
    shown = rows.tail(SHOWN)
    return Answer(
        headline=f"{now:.0f}% of the {title(given.index)} shares are above their 200-day average "
                 f"on {say_day(day)}; breadth health {score} of 100, "
                 f"{zone.lower()}{from_parts(parts)}.",
        facts=[
            Fact(label="Breadth health", value=score, how="weighted average of the parts below"),
            Fact(label="Above the 200-day average", value=round(now, 1), unit="%",
                 how="members above their average / members that could be judged"),
            Fact(label="Above the 50-day average", value=round(half, 1), unit="%"),
            Fact(label="A week earlier", value=_ago(share, 5), unit="%"),
            Fact(label="A month earlier", value=_ago(share, 21), unit="%"),
            *coverage_facts(held, judged),
        ],
        tables=[score_table(parts, breadth.WEIGHTS), _turns(rows)],
        charts=[Picture(
            title="Shares above their 200-day average", unit="%", x=list(shown.index.date),
            series={"Each day": _percent(shown["raw"]), "Fast line": _percent(shown["fast"]),
                    "Slow line": _percent(shown["slow"])},
            marks=[{"x": d.date(), "y": round(100 * r["slow"], 1), "label": "peak" if r["peak"]
                    else "trough"} for d, r in shown.iterrows() if r["peak"] or r["trough"]],
        )],
        notes=[US_LIMITS, *behind(ctx, given.on, day),
               MEMBERS_NOTE, *left_out(parts), *holes(good), *notes],
        as_of=day,
        data={"day": day, "score": score, "zone": zone, "above_200": round(now, 2),
              "above_50": round(half, 2), "index": given.index},
    )  # fmt: skip


def _long_enough(closes: pd.DataFrame) -> pd.DataFrame:
    return breadth.own_days(closes, lambda c: c.rolling(WARM_UP).mean()).notna()


def _percent(values: pd.Series) -> list[float]:
    return (100 * values).round(1).tolist()


def _ago(share: pd.Series, days: int) -> float | None:
    return round(100 * share.iloc[-1 - days], 1) if len(share) > days else None


def _price(ctx: Context, index: str, day: date, days: int) -> tuple[pd.Series, list[str]]:
    try:
        return index_rows(ctx, index, day, days)["close"], []
    except DataGap as gap:
        said = f"The breadth is not compared with the index itself: {gap.reason}."
        return pd.Series(dtype=float, index=pd.DatetimeIndex([])), [said]


def _turns(rows: pd.DataFrame) -> Table:
    marked = rows[rows["peak"] | rows["trough"] | rows["deep"]].tail(8)
    kinds = [("peak", "Peak"), ("trough", "Trough"), ("deep", "Deep trough of the fast line")]
    return Table(
        title="Turning points", columns=["Day", "Kind", "Fast line", "Slow line"],
        units=["", "", "%", "%"],
        rows=[[d.date(), next(says for n, says in kinds if r[n]), round(100 * r["fast"], 1),
               round(100 * r["slow"], 1)] for d, r in marked.iloc[::-1].iterrows()],
    )  # fmt: skip


@capability(
    id="market.uptrends", service=SERVICE, title="Shares in an uptrend",
    does="Which part of an index is in an uptrend, by sector, with a score",
    items=("skill:uptrend-analyzer", "skill:breadth-chart-analyst"),
    example={"index": "NIFTY50", "history_days": 120}, slow=True,
)  # fmt: skip
def market_uptrends(ctx: Context, given: BreadthInput) -> Answer:
    day = reading_day(ctx, given.on)
    held = universe(ctx, given.index, day, given.history_days + WARM_UP - 1)
    judged, up = uptrend.states(held.closes, held.member)
    good = judged_days(held, judged, given.index)
    whole = uptrend.with_trend(uptrend.ratio(judged, up)[good]).dropna()
    sectors, missing = _sectors(ctx, held, judged, up, good)
    last = uptrend.summary(sectors)
    found = uptrend.health(whole, last, uptrend.INDIA_GROUPS)
    zone = breadth.zone(found.score, uptrend.ZONES) if found.score is not None else "no score"
    now, shown = 100 * whole["ratio"].iloc[-1], whole.tail(SHOWN)
    counts = {n: int((judged & held.member).loc[judged.index[-1], _in(held, sectors, n)].sum())
              for n in last.index}  # fmt: skip
    order = last.sort_values("ratio", ascending=False)
    of_sectors = sum(len(group) for group in uptrend.INDIA_GROUPS)
    seen = (f" Only {len(sectors)} of {of_sectors} sectors have enough members."
            if len(sectors) < of_sectors else "")  # fmt: skip
    return Answer(
        headline=f"{now:.0f}% of the {title(given.index)} shares are in an uptrend on "
                 f"{say_day(day)}; score {found.score} of 100, "
                 f"{zone.lower()}{from_parts(found.parts)}.{seen}",
        facts=[
            Fact(label="Uptrend score", value=found.score, how="weighted average of the parts, "
                                                              "less the warnings"),
            Fact(label="Shares in an uptrend", value=round(now, 1), unit="%",
                 how="above the 20 and 200-day average, the 50-day above the 200-day one, 30% "
                     "above the low of a year, higher than a month ago"),
            Fact(label="Too hot above", value=round(100 * uptrend.HIGH), unit="%"),
            Fact(label="Washed out below", value=round(100 * uptrend.LOW, 1), unit="%"),
            *coverage_facts(held, judged),
        ],
        tables=[
            score_table(found.parts, uptrend.WEIGHTS),
            Table(title="Sectors", columns=["Sector", "In an uptrend", "Direction", "Shares"],
                  units=["", "%", "", "shares"],
                  rows=[[INDICES.get(n, n), round(100 * r["ratio"], 1),
                         "rising" if r["up"] else "not rising", counts[n]]
                        for n, r in order.iterrows()]),
        ],
        charts=[Picture(title="Shares in an uptrend", unit="%", x=list(shown.index.date),
                        series={"Each day": _percent(shown["ratio"]),
                                "Average of 10 days": _percent(shown["average"])})],
        notes=[US_LIMITS, *behind(ctx, given.on, day),
               MEMBERS_NOTE, *(WARNINGS[w] for w in found.warnings),
               *left_out(found.parts), *holes(good), *missing,
               "A sector is the members of its Nifty sector index that are also in this index. "
               "Some shares are in two sectors, some in none."],
        as_of=day,
        data={"day": day, "score": found.score, "zone": zone, "in_uptrend": round(now, 2),
              "warnings": found.warnings,
              "sectors": {n: round(100 * r["ratio"], 2) for n, r in order.iterrows()},
              "rising": {n: bool(r["up"]) for n, r in order.iterrows()}},
    )  # fmt: skip


def _in(held: Universe, sectors: Mapping[str, pd.DataFrame], name: str) -> list[str]:
    return list(sectors[name].attrs["names"])


FEWEST_IN_SECTOR = 5


def _sectors(
    ctx: Context, held: Universe, judged: pd.DataFrame, up: pd.DataFrame, good: pd.Series
) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Each sector over the last 30 days. Its members now are used for those days."""
    found, small = {}, []
    last = [d.date() for d in judged.index[-1:]]
    for name in [n for group in uptrend.INDIA_GROUPS for n in group]:
        try:
            names = [s for s in roster(ctx, name, last).columns if s in judged.columns]
        except DataGap:
            small.append(INDICES[name])
            continue
        if judged[names].iloc[-1].sum() < FEWEST_IN_SECTOR:
            small.append(INDICES[name])
            continue
        share = uptrend.ratio(judged[names], up[names])[good].tail(30)
        found[name] = uptrend.with_trend(share).dropna()
        found[name].attrs["names"] = names
    said = f"Left out, fewer than {FEWEST_IN_SECTOR} judged members: {', '.join(small)}."
    return found, [said] if small else []

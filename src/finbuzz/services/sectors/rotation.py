"""Which sectors lead, and what that says about the business cycle."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import sectors, uptrend
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.market.breadth import sector_trends
from finbuzz.services.market.common import (
    INDICES,
    US_LIMITS,
    OnDay,
    behind,
    index_rows,
    no_price,
    reading_day,
    say_day,
    title,
)
from finbuzz.services.market.saves import MEMBERS
from finbuzz.services.theses.store import Symbol

SERVICE = "Sector & Institutional Flows"
SECTORS = tuple(n for group in uptrend.INDIA_GROUPS for n in group)
MAIN = "NIFTY50"
YEAR = 260
"""Trading days that are read, a little more than a year."""
TOO_NARROW = (
    "{index} has too few shares in the bold or in the safe sectors for a score of bold against "
    "safe. Type NIFTY500 as the index to get one"
)
MEANS = {"early": "a recovery", "mid": "the middle of a rise", "late": "late in a rise",
         "recession": "a shrinking economy"}  # fmt: skip
SPAN_NAMES = {"week": "1 week", "month": "1 month", "quarter": "3 months", "half": "6 months",
              "year": "1 year"}  # fmt: skip


def moves(close: pd.Series) -> dict[str, float | None]:
    """Change in per cent over each span of trading days."""
    now = close.iloc[-1]
    return {n: (now / close.iloc[-1 - d] - 1) * 100 if len(close) > d else None
            for n, d in sectors.SPANS.items()}  # fmt: skip


def closes_of(ctx: Context, names: tuple[str, ...], day: date) -> dict[str, pd.Series]:
    found = {}
    for name in names:
        try:
            rows = index_rows(ctx, name, day, YEAR)["close"]
        except DataGap:
            continue
        if len(rows) and rows.index[-1].date() == day:
            found[name] = rows
    return found


class RotationInput(OnDay):
    index: Symbol = Field(
        "NIFTY500", description="Index whose members show how broad each sector's rise is"
    )


@capability(
    id="sectors.rotation", service=SERVICE, title="Sector rotation",
    does="Ranks the Nifty sectors by their moves and breadth, and compares them with the cycle",
    items=("skill:sector-analyst", "X-AT-034"), example={"index": "NIFTY50"}, slow=True,
)  # fmt: skip
def rotation(ctx: Context, given: RotationInput) -> Answer:
    day = reading_day(ctx, given.on)
    held = closes_of(ctx, (MAIN, *SECTORS), day)
    main = held.pop(MAIN, None)
    changes = {n: m for n, c in held.items() if (m := moves(c))["quarter"] is not None}
    held = {n: held[n] for n in changes}
    if main is None:
        raise no_price(ctx, MAIN, day, YEAR)
    if len(held) < sectors.FEWEST_SECTORS:
        raise CannotDo(
            f"only {len(held)} sector indices have three months of prices up to {say_day(day)}: "
            "see on the page Sources which source gives such prices, or choose an earlier day",
            "too_few_sectors",
            "missing",
        )
    against = moves(main)
    wide, without = _breadth(ctx, given.index, day)
    part, warnings, cycle = _cycle(wide)
    health, no_health, listed = _health(ctx, day)
    if part is None and not without:
        without = TOO_NARROW.format(index=title(given.index)) + "."
    order = sorted(changes, key=lambda n: -changes[n]["quarter"])
    short = (f" Only {len(held)} of {len(SECTORS)} sector indices could be ranked."
             if len(held) < len(SECTORS) else "")  # fmt: skip
    looks = (f" The order looks most like {MEANS[cycle.name]}, {cycle.sureness} certainty."
             if cycle else " The phase of the cycle could not be read.")  # fmt: skip
    return Answer(
        headline=f"{INDICES[order[0]]} leads and {INDICES[order[-1]]} trails over three months to "
                 f"{say_day(day)}.{short}{looks}",
        facts=[f for f in [
            Fact(label="Strongest sector over 3 months", value=INDICES[order[0]]),
            Fact(label="Weakest sector over 3 months", value=INDICES[order[-1]]),
            Fact(label="Health of the sectors", value=health,
                 how="each sector's shares in an uptrend on the original's bands, 5 added or taken "
                     "off for the direction, all 11 counted equally"),
            Fact(label="Bold against safe sectors", value=part,
                 how="0 only safe sectors rise, 100 only bold ones, from shares in an uptrend"),
            Fact(label="Closest phase of the cycle", value=MEANS[cycle.name] if cycle else None),
            Fact(label="Certainty of the phase", value=cycle.sureness if cycle else None),
        ] if f.value is not None],
        tables=[_table(order, changes, against, wide), *([_phases(cycle)] if cycle else [])],
        charts=[_picture(order, held)],
        notes=[US_LIMITS, *behind(ctx, given.on, day),
               *([without] if without else []), *_missing(held),
               *([listed] if listed else []),
               *([f"No health of the sectors: {no_health.rstrip('.')}."] if no_health else []),
               *(["Energy and metal lead the others, which the method reads as late in a cycle."]
                 if "late_cycle" in warnings else []),
               "Which sectors lead in which phase is a rule of thumb, moved from US sectors to "
               "Nifty ones by Finbuzz. It has not been tested on Indian cycles."],
        as_of=day, status="partial" if without or no_health else "ok",
        reason_code="part_missing" if without or no_health else "",
        data={"day": day, "order": order, "score": part, "health": health, "without": no_health,
              "phase": cycle.name if cycle else None,
              "moves": changes, "ahead": {n: _ahead(changes[n], against) for n in order}},
    )  # fmt: skip


def _breadth(ctx: Context, index: str, day: date) -> tuple[pd.DataFrame | None, str]:
    try:
        found = ctx.call("market.uptrends", index=index, history_days=60, on=day).data
    except (CannotDo, DataGap) as gap:
        return None, f"The breadth of the sectors is missing: {gap.reason}."
    ratio = {n: v / 100 for n, v in found["sectors"].items()}
    return pd.DataFrame({"ratio": ratio, "up": found["rising"]}), ""


def _health(ctx: Context, day: date) -> tuple[int | None, str, str]:
    """The health of the sectors, or why there is none, and what to say about the members that
    were used. It does not hang on the index chosen."""
    held = sector_trends(ctx, day)
    listed = (
        f"Of {', '.join(held.listed)} only the members listed on {say_day(day)} are known, and "
        "they count for the weeks before it too: a share that left lately is not seen."
    ) if held.listed else ""  # fmt: skip
    if not held.without:
        return uptrend.sector_health(held.found), "", listed
    why = (f"it needs all {len(SECTORS)} sectors, and these have no reading from their own "
           f"members: {', '.join(held.without)}")  # fmt: skip
    if held.unlisted:
        why += f". No list of their members has come yet. {MEMBERS}"
    return None, why, listed


def _cycle(wide: pd.DataFrame | None):
    if wide is None:
        return None, [], None
    part, warnings = uptrend.rotation(wide, uptrend.INDIA_GROUPS)
    score = None if part.score is None else round(part.score, 1)
    return score, warnings, sectors.phase(wide, sectors.INDIA_PHASES)


def _ahead(one: Mapping[str, float | None], main: Mapping[str, float | None]) -> float | None:
    a, b = one["quarter"], main["quarter"]
    return None if a is None or b is None else round(a - b, 2)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _table(order: list[str], changes: Mapping, against: Mapping, wide: pd.DataFrame | None):
    def broad(name: str) -> float | None:
        return round(100 * wide.at[name, "ratio"], 1) if wide is not None and name in wide.index \
            else None  # fmt: skip

    rows = [[INDICES[n], *(_round(changes[n][s]) for s in SPAN_NAMES), _ahead(changes[n], against),
             broad(n)] for n in order]  # fmt: skip
    rows.append(["Nifty 50, to compare", *(_round(against[s]) for s in SPAN_NAMES), None, None])
    return Table(
        title="Sectors, strongest of three months first",
        columns=["Sector", *SPAN_NAMES.values(), "Ahead of the Nifty 50 over 3 months",
                 "Shares in an uptrend"],
        units=["", *["%"] * len(SPAN_NAMES), "%", "%"], rows=rows,
    )  # fmt: skip


def _phases(cycle: sectors.InCycle) -> Table:
    return Table(title="Likeness to each phase", columns=["Phase", "Likeness of 100"],
                 rows=[[MEANS[n], s] for n, s in sorted(cycle.scores.items(),
                                                        key=lambda x: -x[1])])  # fmt: skip


def _missing(held: Mapping[str, pd.Series]) -> list[str]:
    lost = [INDICES[n] for n in SECTORS if n not in held]
    return [f"Without three months of prices up to that day: {', '.join(lost)}."] if lost else []


def _picture(order: list[str], held: Mapping[str, pd.Series]) -> Picture:
    shown = [order[0], order[1], order[-1]]
    joined = pd.concat({n: held[n] for n in shown}, axis=1, join="inner").tail(126)
    joined = 100 * joined / joined.iloc[0]
    return Picture(title="The two strongest and the weakest sector, start is 100",
                   x=list(joined.index.date),
                   series={INDICES[n]: joined[n].round(1).tolist() for n in shown})  # fmt: skip

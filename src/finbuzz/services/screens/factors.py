"""Scores each share of a list on value, quality, momentum, low risk and size."""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable
from datetime import timedelta

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, Context, Table, capability
from finbuzz.services.screens.common import SERVICE, ListInput, World, load
from finbuzz.services.screens.measures import YEAR, Share, Unknown

LEAST_SHARES = 6
BACK_DAYS = 91


def _momentum(s: Share) -> float:
    """The rise from twelve months ago to one month ago. The last month often turns back."""
    return s.before(21) / s.before(YEAR) - 1


def _risk(s: Share) -> float:
    s.before(YEAR)
    rows = s.bars.rows[-YEAR - 1 :]
    return -statistics.stdev(
        math.log(b.close / a.close) for a, b in zip(rows, rows[1:], strict=False)
    )


def _quality(s: Share) -> float:
    if s.figure("equity") <= 0:
        raise Unknown("equity is not above zero")
    return s.figure("net_profit") / s.figure("equity")


FACTORS: dict[str, tuple[Callable[[Share], float], str]] = {
    "Value": (lambda s: s.figure("net_profit") / s.market_value(), "profit on market value"),
    "Quality": (_quality, "profit on equity"),
    "Momentum": (_momentum, "rise from twelve months ago to one month ago"),
    "Low risk": (_risk, "small daily moves in a year"),
    "Size": (lambda s: -s.market_value(), "small market value"),
}  # fmt: skip


class FactorInput(ListInput):
    top: int = Field(50, ge=1, le=300, description="How many shares to show")
    look_back: bool = Field(
        True, description="Also show which factor worked in the last three months"
    )


@capability(
    id="screens.factors", service=SERVICE, title="Factor scores",
    does="Ranks each share of a list on value, quality, momentum, low risk and size, and shows "
    "which of them worked in the last three months", items=("N-06",), slow=True,
    example={"index": "NIFTY50"},
)  # fmt: skip
def factors(ctx: Context, given: FactorInput) -> Answer:
    world = load(ctx, given, YEAR + 1, least=1)
    held, lost = score(ctx, world)
    rows = []
    for symbol, by in held.items():
        whole = sum(by.values()) / len(FACTORS) if len(by) == len(FACTORS) else None
        rows.append([symbol, whole and round(whole, 1),
                     *(round(by[f], 1) if f in by else None for f in FACTORS),
                     "; ".join(lost[symbol])])  # fmt: skip
    rows.sort(key=lambda r: (r[1] is None, -(r[1] or 0), r[0]))
    tables = [Table(title="Best score first, 100 is the best of the list",
                    columns=["Share", "All five", *FACTORS, "Missing"],
                    rows=rows[: given.top])]  # fmt: skip
    notes = [
        "Each score is a place within this list, from 0 to 100, and not a grade of its own. "
        "Measured are: " + "; ".join(f"{n.lower()}, {how}" for n, (_, how) in FACTORS.items())
        + ".",
        "A share with a missing figure gets no score for all five.",
    ]  # fmt: skip
    worked: dict = {}
    if given.look_back:
        try:
            table, worked, since = _worked(ctx, given, world)
            tables.insert(0, table)
            notes += [since, "Three months in one list are a single try. What worked then need not "
                      "work next."]  # fmt: skip
        except DataGap as gap:
            notes.append(f"What worked lately is not shown: {gap.reason}.")
    some = any(lost.values())
    limits = world.limits or ({"status": "partial", "reason_code": "missing_figures"}
                              if some else {})  # fmt: skip
    best = next((r for r in rows if r[1] is not None), None)
    bare = sum(r[1] is None for r in rows)
    short = f" {bare} have no full score, because a figure is missing." if bare else ""
    return Answer(
        headline=f"{best[0]} has the best score of all five factors in this list on "
        f"{world.day:%d %b %Y}.{short}{world.rest}" if best
        else f"No share has all figures for a full score.{world.rest}",
        facts=world.facts(), tables=[*tables, *world.tables()], notes=[*notes, *world.notes],
        output_class="security_opinion", as_of=world.day, market=given.market,
        data={"day": world.day, "scores": held, "missing": lost, "worked": worked,
              "left_out": world.left},
        **limits,
    )  # fmt: skip


def score(ctx: Context, world: World) -> tuple[dict[str, dict[str, float]], dict[str, list[str]]]:
    """For each share its place on each factor, 0 to 100, and what is missing."""
    raw: dict[str, dict[str, float]] = {f: {} for f in FACTORS}
    lost: dict[str, list[str]] = {}
    for n, (symbol, bars) in enumerate(world.bars.items(), 1):
        if n % 25 == 0:
            ctx.progress(f"{n} of {len(world.bars)} shares measured")
        share, lost[symbol] = Share(symbol, world.market, bars, ctx), []
        for name, (of, _) in FACTORS.items():
            try:
                raw[name][symbol] = of(share)
            except Unknown as missing:
                lost[symbol].append(f"{name.lower()}: {missing}")
    held: dict[str, dict[str, float]] = {s: {} for s in world.bars}
    for name, values in raw.items():
        for symbol, place in places(values).items():
            held[symbol][name] = place
    return held, lost


def places(values: dict[str, float]) -> dict[str, float]:
    """100 for the largest and 0 for the smallest. Equal values share one place."""
    if len(values) < 2:
        return {}
    ordered = sorted(values.values())
    return {
        s: 100 * (ordered.index(v) + (ordered.count(v) - 1) / 2) / (len(ordered) - 1)
        for s, v in values.items()
    }


def _worked(ctx: Context, given: FactorInput, world: World) -> tuple[Table, dict, str]:
    """Scores of three months ago, from what was public then, against the rise since."""
    ctx.progress("Looking at the scores of three months ago")
    then = load(ctx, given.model_copy(update={"on": world.day - timedelta(BACK_DAYS)}), YEAR + 1,
                least=1)  # fmt: skip
    held, _ = score(ctx, then)
    since = {}
    for symbol in then.bars:
        if symbol in world.bars:
            by_day = {r.day: r.close for r in world.bars[symbol].rows}
            if then.day in by_day:
                since[symbol] = 100 * (world.bars[symbol].last.close / by_day[then.day] - 1)
    gone = sorted(set(then.bars) - set(since))
    rows, found = [], {}
    for name in FACTORS:
        ranked = sorted((s for s in since if name in held[s]), key=lambda s: (-held[s][name], s))
        if len(ranked) < LEAST_SHARES:
            rows.append([name, len(ranked), None, None, None])
            continue
        third = len(ranked) // 3
        top, low = (statistics.fmean(since[s] for s in part)
                    for part in (ranked[:third], ranked[-third:]))  # fmt: skip
        found[name] = top - low
        rows.append([name, len(ranked), round(top, 2), round(low, 2), round(top - low, 2)])
    if not found:
        raise DataGap("too_few", f"fewer than {LEAST_SHARES} shares had the figures back then")
    said = f"What worked is counted from {then.day:%d %b %Y}, with what was public then."
    if gone:
        said += (f" {len(gone)} shares of that day have no price today and are not in it, which "
                 "makes it look better or worse than it was.")  # fmt: skip
    table = Table(
        title="What worked in the last three months",
        columns=["Factor", "Shares", "Rise of the best third %", "Rise of the worst third %",
                 "Difference"], rows=rows,
    )  # fmt: skip
    return table, found, said

"""Ranks a list by relative strength, with the original ranking script."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, Context, Table, capability
from finbuzz.services.priced import corrected
from finbuzz.services.screens import original
from finbuzz.services.screens.common import SERVICE, ListInput, World, load
from finbuzz.upstream import IN

BENCHMARK = {"IN": "NIFTY50", "US": "SPY"}
DAYS = {"weighted": 253, "3m": 64, "6m": 127, "12m": 253}


class StrengthInput(ListInput):
    method: Literal["weighted", "3m", "6m", "12m"] = Field(
        "weighted", description="weighted: 3, 6, 9 and 12 months at 40, 20, 20 and 20 percent"
    )
    top: int = Field(20, ge=1, le=100, description="How many shares to show")
    least_percentile: Annotated[float, Field(ge=0, le=100)] | None = Field(
        None, description="Only shares stronger than this percent of the list"
    )
    above_200_days: bool = Field(False, description="Only shares above their average of 200 days")


@capability(
    id="screens.relative_strength", service=SERVICE, title="Relative strength ranking",
    does="Ranks every share of a list by how much it rose over 3 to 12 months, beside the index",
    items=("skill:relative-strength-ranker",), slow=True, example={"index": "NIFTY50"},
)  # fmt: skip
def relative_strength(ctx: Context, given: StrengthInput) -> Answer:
    # A year in any case: the averages of 200 days and the best close need it.
    world = load(ctx, given, max(DAYS.values()), least=DAYS[given.method])
    ranked = rank(ctx, world, given)
    shown = [r for r in ranked if r["selected"]]
    periods = list(ranked[0]["periods"]) if ranked else []
    tables = [Table(
        title="Strongest first",
        columns=["Rank", "Share", "Stronger than % of the list", "Close", "Weighted rise %",
                 "Points above the index", *(f"Rise {p} %" for p in periods),
                 "Above its 200 days", "Below its best close of a year %"],
        rows=[_row(r, periods) for r in shown],
    )] if shown else []  # fmt: skip
    return Answer(
        headline=f"{shown[0]['symbol']} is the strongest of {len(ranked)} ranked shares that fit, "
        f"on {world.day:%d %b %Y}.{world.rest}" if shown
        else f"No ranked share fits your limits.{world.rest}",
        facts=world.facts(len(shown)), tables=[*tables, *world.tables()],
        notes=[
            "Rises leave dividends out. The rank compares with this list only, so another list "
            "gives another rank. A strong past is no promise.",
            *world.notes,
        ],
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "ranks": {r["symbol"]: r["rank"] for r in ranked},
              "percentiles": {r["symbol"]: r["rs_percentile"] for r in ranked},
              "fits": [r["symbol"] for r in shown], "looked_at": len(world.asked),
              "had_data": len(ranked), "left_out": world.left},
        **world.limits,
    )  # fmt: skip


def _row(r: dict, periods: list[str]) -> list:
    held = r["diagnostics"]
    return [r["rank"], r["symbol"], _short(r["rs_percentile"]), r["close"],
            _short(r["weighted_return_pct"]), _short(r["weighted_excess_pp"]),
            *(_short(r["periods"][p]["return_pct"]) for p in periods), held["above_sma200"],
            _short(held["pct_below_52w_high_close"])]  # fmt: skip


def _short(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def rank(ctx: Context, world: World, given: StrengthInput) -> list[dict]:
    """Every ranked share, best first. What the original leaves out goes to the world's list."""
    name = BENCHMARK[world.market]
    first = min(b.rows[0].day for b in world.bars.values())
    index = corrected(
        ctx.data.bars(name, first, world.day, market=world.market, known_on=world.day)
    )
    if index.last.day != world.day:
        raise DataGap("old_index", f"{name} has no price on {world.day:%d %b %Y}")
    args = ["--input", f"{IN}/snapshot.json", "--method", given.method, "--top", str(given.top)]
    if given.least_percentile is not None:
        args += ["--min-percentile", str(given.least_percentile)]
    if given.above_200_days:
        args.append("--above-sma200")
    ctx.progress("Ranking")
    day = world.day.isoformat()
    # The original stops at a symbol with an &, such as M&M, so each share gets a plain name.
    alias = {f"S{n:04}": s for n, s in enumerate(world.bars)}
    snapshot = {
        "schema_version": 1, "as_of": day, "benchmark": name, "price_basis": "split_adjusted",
        "data_source": "finbuzz",
        "universe": {"name": given.index or "your list", "symbols": list(alias),
                     "membership_as_of": day, "point_in_time": bool(given.index),
                     "complete": True, "selection_notes": []},
        "prices": {**{a: original.rows(world.bars[s]) for a, s in alias.items()},
                   name: original.rows(index)},
        "fetch_errors": [], "provenance": {},
    }  # fmt: skip
    report = original.report("relative-strength-ranker", "rank_rs.py", args,
                             {"snapshot.json": snapshot}, starts="rs_ranking")  # fmt: skip
    for lost in report["exclusions"]:
        why = str(lost.get("reason", "not ranked")).replace("_", " ")
        world.leave_out(alias[lost["symbol"]], f"not ranked: {why}")
    return [{**r, "symbol": alias[r["symbol"]]} for r in report["ranking"]]

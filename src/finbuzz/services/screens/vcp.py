"""Volatility contraction patterns after Minervini, found by the original script."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, Context, Table, capability
from finbuzz.services.priced import corrected
from finbuzz.services.screens import original
from finbuzz.services.screens.common import (
    SERVICE,
    US_TUNED,
    ListInput,
    World,
    load,
    may_be_locked,
)
from finbuzz.services.screens.strength import BENCHMARK

SESSIONS, LEAST, WHOLE = 260, 30, 252
"""It compares with the average of 200 days and with the high and low of a year."""
SECONDS = 600
"""The original waits a third of a second between its requests, two for each share."""


class VcpInput(ListInput):
    show: Literal["all", "ready", "strict"] = Field(
        "all", description="all graded shares, those ready near the pivot, or strict: a valid "
        "pattern just before or at its breakout",
    )  # fmt: skip
    top: int = Field(20, ge=1, le=100, description="How many shares to show")


@capability(
    id="screens.vcp", service=SERVICE, title="Volatility contraction screen",
    does="Shares in an uptrend whose swings get smaller below one price, graded by the original "
    "script", items=("skill:vcp-screener",), slow=True, example={"index": "NIFTY50"},
)  # fmt: skip
def vcp(ctx: Context, given: VcpInput) -> Answer:
    world = load(ctx, given, SESSIONS, least=LEAST, whole=WHOLE)
    report = judge(ctx, world, given.show)
    return _answer(world, report["results"], given.top, report["metadata"]["funnel"])


def judge(ctx: Context, world: World, show: str = "all") -> dict:
    """The original's own report with real symbols, best first."""
    index = _index(ctx, world)
    # The original changes some letters of a symbol, so each share gets a plain name.
    alias = {f"S{n:04}": s for n, s in enumerate(world.bars)}
    args = ["--universe", *alias, "--max-candidates", str(len(alias)), "--top", str(len(alias))]
    args += {"all": [], "ready": ["--mode", "prebreakout"], "strict": ["--strict"]}[show]
    ctx.progress("Running the original screen, about a second for each share")
    report = original.report(
        "vcp-screener", "screen_vcp.py", args, {}, starts="vcp_screener", seconds=SECONDS,
        replies=original.replies({"SPY": index, **{a: world.bars[s] for a, s in alias.items()}}),
    )  # fmt: skip
    if lost := report["evaluation_coverage"]["not_evaluated_reasons"]:
        # The original counts them and names only some, so a list without them would look whole.
        why = ", ".join(f"{_plain(k)} ({n})" for k, n in sorted(lost.items()))
        raise DataGap("not_all_judged", f"the original could not judge every share: {why}")
    held = [{**r, "symbol": alias[r["symbol"]]} for r in report["results"]]
    held.sort(key=lambda r: (-r["composite_score"], r["symbol"]))
    return {**report, "results": held}


def _index(ctx: Context, world: World):
    name = BENCHMARK[world.market]
    first = min(b.rows[0].day for b in world.bars.values())
    index = corrected(
        ctx.data.bars(name, first, world.day, market=world.market, known_on=world.day)
    )
    if index.last.day != world.day:
        raise DataGap("old_index", f"{name} has no price on {world.day:%d %b %Y}")
    return index


def _answer(world: World, held: list[dict], top: int, funnel: dict) -> Answer:
    shown = held[:top]
    tables = [Table(
        title="Graded shares, best first",
        columns=["Share", "Score", "Grade", "Valid pattern", "State", "Contractions", "Pivot",
                 "From the pivot %", "Close", "Daily limit"],
        rows=[_row(r, world) for r in shown],
    )] if shown else []  # fmt: skip
    tables.append(Table(
        title="How the list got smaller", columns=["Step", "Shares"],
        rows=[["With enough data", funnel["universe"]],
              ["Near the high of the year and traded enough", funnel["pre_filter_passed"]],
              ["In an uptrend by all averages", funnel["trend_template_passed"]],
              ["Graded and shown under your choice", funnel["vcp_candidates"]]],
    ))  # fmt: skip
    notes = [
        "Floors of the original, kept as numbers: a price above 10 and 200,000 shares a day. In "
        "rupees the price floor removes almost nothing.",
        "A share listed for less than 200 days is judged by the original's rule for young shares.",
        US_TUNED, *world.notes,
    ]  # fmt: skip
    if len(held) > top:
        notes.append(f"{len(held) - top} more graded shares are not shown.")
    valid = [r["symbol"] for r in held if r["valid_vcp"]]
    return Answer(
        headline=f"{len(valid)} of {len(world.bars)} shares show a valid pattern on "
        f"{world.day:%d %b %Y}.{world.rest}",
        facts=world.facts(len(held)), tables=[*tables, *world.tables()], notes=notes,
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "fits": [r["symbol"] for r in held], "valid": valid,
              "candidates": [{"symbol": r["symbol"], "score": r["composite_score"],
                              "rating": r["rating"], "state": r["execution_state"],
                              "pivot": r["vcp_pattern"].get("pivot_price")} for r in held],
              "looked_at": len(world.asked), "had_data": len(world.bars),
              "left_out": world.left},
        **world.limits,
    )  # fmt: skip


def _row(r: dict, world: World) -> list:
    found, bars = r["vcp_pattern"], world.bars[r["symbol"]]
    return [r["symbol"], r["composite_score"], r["rating"], r["valid_vcp"],
            _plain(r["execution_state"]), len(found.get("contractions") or []),
            found.get("pivot_price"), r["distance_from_pivot_pct"], bars.last.close,
            may_be_locked(bars) or "no sign of it"]  # fmt: skip


def _plain(text: str | None) -> str:
    return (text or "not known").replace("_", " ").lower()

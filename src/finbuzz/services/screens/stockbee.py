"""Momentum bursts and exhaustion hammers, by the original scripts on the shares of a list."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.services.kit import Answer, Context, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import (
    SERVICE,
    US_TUNED,
    ListInput,
    World,
    load,
    may_be_locked,
)
from finbuzz.services.words import show
from finbuzz.upstream import IN

Gate = Literal["allowed", "neutral", "restrictive"]
OUR_FLOORS = {
    "burst": {"IN": (50, 100_000, 75), "US": (5, 100_000, 0.9)},
    "hammer": {"IN": (100, 100_000, 100_000_000), "US": (20, 100_000, 20_000_000)},
}
"""Price, shares on the day, and the move in money (burst) or money traded a day (hammer). The
American ones are the original's. The Indian ones are our choice."""
FEW_DAYS = (["insufficient_history"], ["no_completed_price_data"])


class StockbeeInput(ListInput):
    market_gate: Gate | None = Field(
        None, description="What your check of the whole market says about new trades. Empty: you "
        "have none, and it counts as neutral",
    )  # fmt: skip
    min_price: Decimal | None = Field(
        None, gt=0, le=1_000_000, description="Lowest price of a share. Empty: our choice"
    )
    top: int = Field(25, ge=1, le=100, description="How many shares to show")


@capability(
    id="screens.momentum_burst", service=SERVICE, title="Momentum burst screen",
    does="Shares that jump out of a quiet stretch on high volume, graded by the original "
    "Stockbee script", items=("skill:stockbee-momentum-burst-screener",), slow=True,
    example={"index": "NIFTY50"},
)  # fmt: skip
def momentum_burst(ctx: Context, given: StockbeeInput) -> Answer:
    world = load(ctx, given, 80, least=25)
    report = bursts(ctx, world, given.market_gate or "neutral", given.min_price)
    price, volume, move = OUR_FLOORS["burst"][given.market]
    price = given.min_price or price
    notes = [f"Floors: price {show(price)}, {show(volume)} shares on the day. A move of "
             f"{show(move)} from the open counts as a trigger."]  # fmt: skip
    fell = sorted(r["symbol"] for r in report["candidates"]
                  if r["state"] != "REJECTED" and r["day_gain_pct"] < 0)  # fmt: skip
    if fell:
        notes.insert(0, f"No burst upwards: {', '.join(fell)} fell on that day. The original also "
                     "counts a day that is only wider than the days before it.")  # fmt: skip
    return _answer(world, report, given.top, [*_gate(given), *notes], [
        ("Trigger", "primary_trigger"), ("Rise %", "day_gain_pct"),
        ("Volume on 20 days x", "volume_ratio_20d"), ("Quiet days before", "prior_base_days"),
    ], f" {len(fell)} of them fell on that day." if fell else "")  # fmt: skip


def bursts(
    ctx: Context, world: World, gate: Gate = "neutral", least_price: Decimal | None = None
) -> dict:
    """The original's own report. Its days carry the names of New York sessions."""
    price, volume, move = OUR_FLOORS["burst"][world.market]
    names = original.Names(world)
    ctx.progress("Running the original screen")
    return original.report(
        "stockbee-momentum-burst-screener", "screen_momentum_burst.py",
        ["--prices-json", f"{IN}/prices.json", "--as-of", names.last, "--market-gate", gate,
         "--min-price", str(least_price or price), "--min-volume", str(volume),
         "--dollar-threshold", str(move), "--max-symbols", str(len(world.bars))],
        {"prices.json": {s: names.rows(b) for s, b in world.bars.items()}},
        starts="stockbee_momentum_burst",
    )  # fmt: skip


@capability(
    id="screens.exhaustion_hammer", service=SERVICE, title="Exhaustion hammer screen",
    does="Strong shares that fell back and closed far above the low of the day, graded by the "
    "original Stockbee script", items=("skill:stockbee-exhaustion-hammer-screener",), slow=True,
    example={"index": "NIFTY50"},
)  # fmt: skip
def exhaustion_hammer(ctx: Context, given: StockbeeInput) -> Answer:
    world = load(ctx, given, 120, least=42)
    price, volume, money = OUR_FLOORS["hammer"][given.market]
    price = given.min_price or price
    names = original.Names(world)
    ctx.progress("Running the original screen")
    report = original.report(
        "stockbee-exhaustion-hammer-screener", "screen_exhaustion_hammer.py",
        ["--prices-json", f"{IN}/prices.json", "--market-gate", given.market_gate or "neutral",
         "--min-price", str(price), "--min-volume", str(volume), "--min-avg-dollar-volume",
         str(money), "--max-symbols", str(len(world.bars))],
        {"prices.json": {s: names.rows(b) for s, b in world.bars.items()}},
        starts="stockbee_exhaustion_hammer",
    )  # fmt: skip
    notes = [
        f"Floors: price {show(price)}, {show(volume)} shares on the day, {show(money)} traded a "
        "day on average.",
        "The original also asks for a least market value and for institutional owners. Neither was "
        "checked, because they are not in the data for a whole list.",
    ]
    return _answer(world, report, given.top, [*_gate(given), *notes], [
        ("Below the high %", "pullback_pct_from_high"),
        ("Days since the high", "days_since_recent_high"),
        ("Lower wick % of the day", "lower_wick_pct_of_range"),
        ("Volume on 20 days x", "volume_ratio_20d"),
    ])  # fmt: skip


def _gate(given: StockbeeInput) -> list[str]:
    if given.market_gate:
        return []
    return ["You gave no view of the whole market, so it counts as neutral. In a falling market "
            "most of these fail."]  # fmt: skip


def _answer(
    world: World, report: dict, top: int, notes: list[str], more: list[tuple[str, str]],
    but: str = "",
) -> Answer:  # fmt: skip
    held = {r["symbol"]: r for r in report["candidates"]}
    for symbol in list(world.bars):
        if symbol not in held:
            world.leave_out(symbol, "the original gave no result for it")
        elif held[symbol]["reject_reasons"] in FEW_DAYS:
            world.leave_out(symbol, "the original found too few usable days")
    judged = [held[s] for s in world.bars]
    fitting = sorted((r for r in judged if r["state"] != "REJECTED"),
                     key=lambda r: (-r["setup_score"], r["symbol"]))  # fmt: skip
    if len(fitting) > top:
        notes.append(f"{len(fitting) - top} more shares fit and are not shown.")
    notes += [US_TUNED, "The stop is taken from the low of that day. Overnight a price can open "
              "below it.", *world.notes]  # fmt: skip
    tables = []
    if fitting:
        tables.append(Table(
            title="Shares that fit, best grade first",
            columns=["Share", "State", "Grade", "Score", "Close", *(n for n, _ in more), "Stop",
                     "Loss to the stop %", "Weak points", "Daily limit"],
            rows=[_row(r, more, may_be_locked(world.bars[r["symbol"]])) for r in fitting[:top]],
        ))  # fmt: skip
    if why := _reasons(judged):
        tables.append(Table(title="Why the others do not fit", columns=["Reason", "Shares"],
                            rows=why))  # fmt: skip
    return Answer(
        headline=f"{len(fitting)} of {len(world.bars)} shares fit on {world.day:%d %b %Y}."
        f"{but}{world.rest}",
        facts=world.facts(len(fitting)), tables=[*tables, *world.tables()], notes=notes,
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={
            "day": world.day, "fits": [r["symbol"] for r in fitting],
            "candidates": [
                {"symbol": r["symbol"], "state": r["state"], "rating": r["rating"],
                 "score": r["setup_score"], "entry": r["entry_reference"],
                 "stop": r["stop_reference"]} for r in fitting
            ],
            "looked_at": len(world.asked), "had_data": len(world.bars), "left_out": world.left,
        },
        **world.limits,
    )  # fmt: skip


def _row(r: dict, more: list[tuple[str, str]], locked: str) -> list:
    weak = ", ".join(_plain(t) for t in r["soft_failure_tags"])
    return [r["symbol"], _plain(r["state"]), r["rating"], r["setup_score"], r["close"],
            *(_plain(r[k]) for _, k in more), r["stop_reference"], r["risk_pct_to_stop"], weak,
            locked or "no sign of it"]  # fmt: skip


def _reasons(judged: list[dict]) -> list[list]:
    count: dict[str, int] = {}
    for reason in (x for r in judged for x in r["reject_reasons"]):
        count[reason] = count.get(reason, 0) + 1
    return [[_plain(k), n] for k, n in sorted(count.items(), key=lambda x: (-x[1], x[0]))]


def _plain(value: object) -> object:
    return value.replace("_", " ").lower() if isinstance(value, str) else value

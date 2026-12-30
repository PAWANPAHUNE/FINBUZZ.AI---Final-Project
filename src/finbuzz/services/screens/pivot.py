"""Shares revalued by an event: episodic pivots after Stockbee, graded by the original script."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.services.kit import Answer, Context, Given, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import (
    SERVICE,
    US_TUNED,
    ListInput,
    World,
    last_day,
    load,
    may_be_locked,
)
from finbuzz.services.theses.store import Symbol

SESSIONS, LEAST, BEFORE = 90, 5, 25
MOST = 60
RUPEES = 5
"""Our choice: one dollar traded in the original's scale counts as five rupees in India."""
KINDS = {
    "results": "earnings", "outlook": "guidance_raise", "takeover": "m_and_a",
    "approval": "regulatory_approval", "order": "major_contract",
    "partnership": "major_partnership", "product": "product_launch",
    "upgrade": "analyst_upgrade", "theme": "story_theme",
}  # fmt: skip
STATES = {
    "ACTIONABLE_DAY1": "strong on its first day", "DAY1_WATCH": "good, watch it",
    "DELAYED_EP_WATCH": "wait: the stop is too far or it closed weak",
    "CATALYST_WATCH": "the price has not moved yet", "REJECT": "does not fit",
}  # fmt: skip
REASONS = {
    "weak_close_location": "closed low in its range",
    "price_move_not_confirmed": "moved too little",
    "risk_too_wide_for_day1": "the low of the day is too far away",
    "volume_not_confirmed": "too few shares changed hands",
    "fade_deduction_applied": "gave back most of the move",
}  # fmt: skip
Kind = Literal["results", "outlook", "takeover", "approval", "order", "partnership", "product",
               "upgrade", "theme"]  # fmt: skip


class News(Given):
    symbol: Symbol = Field(description="Share")
    day: date = Field(description="The day it became public")
    kind: Kind = Field(description=", ".join(KINDS))
    what: str = Field("", max_length=400, description="What happened, in a few words")


class PivotInput(Given):
    events: list[News] = Field(
        min_length=1, max_length=MOST, description="One event on each line. Kinds: "
        f"{', '.join(KINDS)}",
    )  # fmt: skip
    on: date | None = Field(None, description="Judge with prices up to this day. Empty: the last "
                            "finished day")  # fmt: skip
    most_risk: float = Field(
        10, gt=0, le=30, description="Most distance from the close to the low of the day, in "
        "percent. Beyond it the share is only watched",
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")


@capability(
    id="screens.episodic_pivot", service=SERVICE, title="Episodic pivot check",
    does="Grades shares that jumped on an event you name, by the kind of event, the move, the "
    "volume and the risk, with the original Stockbee script", slow=True,
    items=("skill:stockbee-episodic-pivot-analyzer", "X-AT-007"), example={"events": [
        {"symbol": "INFY", "day": "2025-11-03", "kind": "results", "what": "profit beat"}]},
)  # fmt: skip
def episodic_pivot(ctx: Context, given: PivotInput) -> Answer:
    events = [{"symbol": e.symbol, "event_date": e.day, "catalyst_type": KINDS[e.kind],
               "headline": " ".join(e.what.split())} for e in given.events]  # fmt: skip
    ctx.own("the events you typed")
    day, _ = last_day(ctx, given.on, given.market)
    symbols = sorted({e["symbol"] for e in events})
    world = load(ctx, ListInput(symbols=symbols, on=day, market=given.market),
                 SESSIONS + BEFORE, least=LEAST)  # fmt: skip
    ready = [r for e in events if (r := _ready(e, world))]
    if not ready:
        return _none(world)
    prices = {s: original.rows(b) for s, b in world.bars.items()}
    report = original.report(
        "stockbee-episodic-pivot-analyzer", "analyze_ep.py",
        ["--events-json", f"{original.FILES}/events.json", "--prices-json",
         f"{original.FILES}/prices.json", "--max-risk-pct", str(given.most_risk)],
        {"events.json": ready, "prices.json": prices}, starts="stockbee_episodic_pivot",
        replies=[],
    )  # fmt: skip
    return _answer(world, report["results"], len(events))


def _ready(event: dict, world: World) -> dict | None:
    """The event with its trading day found by us. The original takes the newest price for an
    event it has no day for, and so would grade the wrong day."""
    symbol, said = event["symbol"], event["event_date"]
    bars = world.bars.get(symbol)
    if bars is None:
        return None
    name = f"{symbol}, {said:%d %b %Y}"
    at = next((n for n, r in enumerate(bars.rows) if r.day >= said), None)
    if at is None or bars.rows[at].day - said > timedelta(7):
        world.left[name] = "no trading day since the event yet"
        return None
    if at < BEFORE:
        world.left[name] = f"fewer than {BEFORE} days of prices before the event"
        return None
    row = bars.rows[at]
    money = row.close * row.volume / (RUPEES if world.market == "IN" else 1)
    return {**event, "event_date": row.day.isoformat(), "dollar_volume": money}


def _none(world: World) -> Answer:
    return Answer(
        headline="None of the events could be judged.", facts=world.facts(0),
        tables=world.tables(), notes=world.notes, status="partial", reason_code="shares_left_out",
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "fits": [], "left_out": world.left},
    )  # fmt: skip


def _answer(world: World, held: list[dict], asked: int) -> Answer:
    rows = []
    for r in held:
        bars = world.bars[r["symbol"]]
        then = [b for b in bars.rows if b.day.isoformat() <= r["event_date"]]
        locked = may_be_locked(bars.model_copy(update={"rows": then}))
        rows.append([
            r["symbol"], r["event_date"], STATES[r["state"]], r["rating"], r["composite_score"],
            r["gap_pct"], r["day_gain_pct"], r["volume_ratio_50"], r["close"], r["low"],
            r["risk_pct_to_low"], ", ".join(REASONS.get(x, x.replace("_", " "))
                                            for x in r["state_reasons"]),
            locked or "no sign of it",
        ])  # fmt: skip
    fits = [r["symbol"] for r in held if r["state"] in ("ACTIONABLE_DAY1", "DAY1_WATCH")]
    money = next(iter(world.bars.values())).currency
    notes = [
        "The day is the first trading day on or after the day you gave. News that came after the "
        "close moves the price a day later: then give the next day.",
        "The words you typed count for the grade. The original adds points for words like record "
        "or turnaround, and takes some for lawsuit or dilution.",
        US_TUNED, *world.notes,
    ]  # fmt: skip
    if world.market == "IN":
        notes.append("For the money traded in a day, five rupees count as one dollar of the "
                     "original's scale. That is our choice.")  # fmt: skip
    return Answer(
        headline=f"{len(fits)} of {asked} events fit an episodic pivot, seen from "
        f"{world.day:%d %b %Y}.{world.rest}",
        facts=world.facts(len(fits)),
        tables=[Table(
            title="Events, best first", rows=rows,
            columns=["Share", "Day", "Result", "Grade", "Score", "Gap", "Move", "Volume, times",
                     "Close", "Low, the stop", "Risk to it", "What speaks against", "Daily limit"],
            units=["", "", "", "", "", "%", "%", "", money, money, "%", "", ""],
        ), *world.tables()],
        notes=notes, output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "fits": fits, "left_out": world.left,
              "events": [{"symbol": r["symbol"], "day": r["event_date"], "state": r["state"],
                          "score": r["composite_score"], "stop": r["low"]} for r in held]},
        **world.limits,
    )  # fmt: skip

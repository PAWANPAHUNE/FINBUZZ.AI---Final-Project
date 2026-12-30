"""Three proofs, one after the other, before anybody trades against a crowd."""

from __future__ import annotations

from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance.crowds import Side, State, Sure, Turn, decide
from finbuzz.finance.reaction import LEAST, Reaction
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.positioning import news as reactions
from finbuzz.services.positioning import turn as weekly
from finbuzz.services.positioning.crowded import LAG, Edges, Reading, read_india, read_world
from finbuzz.services.positioning.markets import (
    CONTRACTS,
    SERVICE,
    WATCHED,
    Place,
    PriceOf,
    Prices,
    written,
)
from finbuzz.services.positioning.news import MOST_NEWS, NEWS, NEWS_HELP, WINDOW, Seen
from finbuzz.services.rows import lines
from finbuzz.services.words import show

STEPS = {
    "crowd": "1. Is the market crowded?",
    "news": "2. Did news stop helping the crowd?",
    "price": "3. Has the weekly chart turned?",
}
SAYS = {"yes": "proved", "no": "no", "unknown": "cannot be judged", "open": "not looked at yet"}


class GateInput(PriceOf, Edges):
    market: Place = Field(description="The market. nifty50 uses the exchange's daily files")
    news: NEWS = lines(NEWS_HELP + ". Empty: the second proof stays open", MOST_NEWS)
    window: int = Field(
        WINDOW, ge=5, le=180, description="Count news of this many days before today"
    )
    least: int = Field(LEAST, ge=3, le=20, description="Separate news needed for a judgement")


class Checked(NamedTuple):
    state: State
    says: str
    sure: Sure | None = None


@capability(
    id="positioning.gate", service=SERVICE, title="Against the crowd: the three proofs",
    does="Asks in this order whether a market is crowded, whether news stopped helping the crowd, "
    "and whether the weekly chart has turned. Only three times yes gives a plan",
    items=("skill:contrarian-setup-gate",),
    example={"market": "gold", "news": "2026-12-01; rise; Central banks bought more\n"
             "2026-12-08; rise; Rate cut in the US; 00:30\n2026-12-15; rise; War fears"},
)  # fmt: skip
def gate(ctx: Context, given: GateInput) -> Answer:
    title, on = WATCHED[given.market].title, given.day()
    crowd, read = _crowd(ctx, given)
    news, chart = Checked("open", ""), Checked("open", "")
    seen, found, held = [], None, None
    # A step that says no ends it: nothing after it can make it better.
    if read and read.side:
        news, seen = _news(ctx, given, read.side)
        if news.state in ("yes", "open"):
            chart, found, held = _chart(ctx, given, read.side)
    verdict, step = decide(crowd.state, news.state, chart.state)
    side: Side | None = read.side if read else None
    ready = verdict == "ready"
    says = {"crowd": crowd, "news": news, "price": chart}
    stop = found.stop if ready and held.kind in ("future", "spot") else None
    sure = "high" if ready and news.sure == chart.sure == "high" else "medium" if ready else None
    return Answer(
        headline=_headline(verdict, step, title, side, says, found, held),
        facts=[
            Fact(label="Result", value=RESULT[verdict]),
            *([Fact(label="Direction of a trade against it",
                    value="sell first" if side == "long" else "buy")] if side else []),
            *([Fact(label="How sure", value=sure, how="the weaker of the two later proofs"),
               Fact(label="Wrong beyond", value=written(found.stop),
                    how="turning point of the weekly chart")] if ready else []),
            *([Fact(label="Day of the positions", value=read.day)] if read else []),
        ],
        tables=[
            Table(title="The three proofs", columns=["Step", "Answer", "Why"],
                  rows=[[text, SAYS[says[k].state] if _reached(k, says) else "not needed any more",
                         says[k].says] for k, text in STEPS.items()]),
            *([reactions.table(seen)] if seen else []),
            *([weekly.table(found, side)] if found and found.stop else []),
        ],
        charts=[weekly.chart(held, found, on)] if held and found.stop else [],
        notes=_notes(given, verdict, news, chart, read, held),
        data=_data(given, title, verdict, side, stop, sure, read, says) | {
            "index_now": held.days[-1].close if held and held.kind == "spot" else 0},
        status="ok" if verdict != "not_enough" else "partial",
        reason_code="" if verdict != "not_enough" else f"{step}_unknown",
        as_of=read.day if read else None,
        market="IN" if given.market == "nifty50" else "GLOBAL",
    )  # fmt: skip


RESULT = {
    "ready": "ready for a plan", "wait_for_price": "wait for the weekly chart",
    "crowded": "crowded, not proved", "rejected": "no trade", "not_enough": "cannot be judged",
}  # fmt: skip


def _crowd(ctx: Context, given: GateInput) -> tuple[Checked, Reading | None]:
    try:
        read = (read_india(ctx, "fii", given.on, given) if given.market == "nifty50"
                else read_world(ctx, given.market, given.on, given))  # fmt: skip
    except DataGap as gap:
        return Checked("unknown", gap.reason), None
    said = f"place {show(round(read.index, 1))} of 100{read.among}"
    if read.side is None:
        return Checked("no", f"{said}: between {given.low:g} and {given.high:g}"), read
    return Checked("yes", f"{said}: crowded {read.side}"), read


def _news(ctx: Context, given: GateInput, side: Side) -> tuple[Checked, list[Seen]]:
    if not given.news:
        return Checked("open", "you listed no news"), []
    try:
        found, seen, _ = reactions.react(ctx, given, side, given.day())
    except (DataGap, CannotDo) as gap:
        return Checked("unknown", gap.reason), []
    return Checked(found.state, _said(found, given.least), found.sure), seen


def _said(found: Reaction, least: int) -> str:
    if found.state == "unknown":
        return f"{found.groups} separate news count, {least} are needed"
    return f"{reactions.WHY[found.why]} Sum of the moves: {found.drift:.2f}"


def _chart(
    ctx: Context, given: GateInput, side: Side
) -> tuple[Checked, Turn | None, Prices | None]:
    try:
        found, held = weekly.turned(ctx, given.market, given, side, given.day())
    except DataGap as gap:
        return Checked("unknown", gap.reason), None, None
    said = (weekly.sign(found.why, side, found.used) if found.state == "yes"
            else weekly.WHY[found.why])  # fmt: skip
    return Checked(found.state, said, found.sure), found, held


def _reached(step: str, says: dict[str, Checked]) -> bool:
    if step == "crowd":
        return True
    if says["crowd"].state != "yes":
        return False
    return step == "news" or says["news"].state in ("yes", "open")


def _headline(
    verdict: str, step: str, title: str, side: Side | None, says: dict[str, Checked],
    found: Turn | None, held: Prices | None,
) -> str:  # fmt: skip
    if verdict == "ready":
        way, where = ("sell", "above") if side == "long" else ("buy", "below")
        return (f"All three proofs are there: the crowd is {side} in {title}, news no longer helps "
                f"it, and the weekly chart has turned. A trade against it would {way} and be wrong "
                f"{where} {written(found.stop)}{_whose(held)}.")  # fmt: skip
    if verdict == "crowded":
        more = " The weekly chart has turned already, but" if says["price"].state == "yes" else ""
        return f"{title} is crowded {side}.{more or ' It is'} no plan yet: {says['news'].says}."
    text = says[step].says.rstrip(".")
    if verdict == "not_enough":
        return f"No plan for {title}: step {list(STEPS).index(step) + 1} cannot be judged, {text}."
    return f"No trade against the crowd in {title}: {text}."


def _whose(held: Prices) -> str:
    """A price that is not that of the market itself is named."""
    if held.kind in ("fund", "chosen"):
        return f" in the price of {held.symbol}, which is no stop for a contract"
    return " in the index or rate behind the future" if held.kind == "spot" else ""


def _notes(
    given: GateInput, verdict: str, news: Checked, chart: Checked, read: Reading | None,
    held: Prices | None,
) -> list[str]:  # fmt: skip
    return [
        "Three yes make a plan worth writing, not a sure win. Finbuzz has not measured how often "
        "this method won.",
        *([LAG] if given.market != "nifty50" else [
            "For the Nifty the crowd is foreign investors in all index futures together."]),
        *(["A new look next week can change this: positions come once a week."]
          if verdict in ("rejected", "crowded") else []),
        *(["The weekly chart turned before the news were checked, so it does not count yet."]
          if verdict == "crowded" and chart.state == "yes" else []),
        *(reactions.notes(given) if given.news and news.state != "open" and read else []),
        *(held.notes(given.day()) if held else []),
    ]  # fmt: skip


def _data(
    given: GateInput, title: str, verdict: str, side: Side | None, stop: float | None,
    sure: str | None, read: Reading | None, says: dict[str, Checked],
) -> dict:  # fmt: skip
    ready = verdict == "ready"
    listed = given.market in CONTRACTS or given.market == "nifty50"
    way = "falls" if side == "long" else "rises"
    return {
        "verdict": verdict, "ready": ready, "market": given.market, "crowd": side,
        "short": side == "long" if side else None, "stop": stop, "sure": sure,
        "contract": given.market if ready and listed else None, "day": read.day if read else None,
        "states": {k: c.state for k, c in says.items()},
        "statement": f"The crowd is {side} in {title} and starts to lose: it {way}."
        if ready else None,
        "reasons": [f"{STEPS[k][3:]} {c.says}" for k, c in says.items()] if ready else None,
        "wrong_if": [f"{title} goes {'above' if side == 'long' else 'below'} "
                     f"{written(stop)}"] if stop else None,
    }  # fmt: skip

"""Has the weekly chart turned against the crowd?"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.finance import crowds
from finbuzz.finance.crowds import FAR, LEAST, LOOK, RECENT, Side, Turn, Week
from finbuzz.services.kit import Answer, Chart, Context, Fact, Table, capability
from finbuzz.services.positioning.markets import (
    SERVICE,
    Place,
    PriceOf,
    Prices,
    prices,
    written,
)

SIGNS = {
    "key_reversal": "a new high of three months, and a close below the low of the week before",
    "failed_extreme": "above the high of the last year within the week, and closed below it",
    "failed_breakout": "a week closed above the high of the last year, and one of the next three "
    "closed below it again",
}
WHY = {
    "crowd_goes_on": "The price made a new best close for the crowd after that: it is still right.",
    "no_turn": "None of the three signs showed in the last four weeks.",
    "stop_passed": "It showed a sign, but the price has gone beyond the turning point since then, "
    "so that sign has failed.",
    "too_few_weeks": f"The chart needs {LEAST} full weeks.",
}
SHOWN = 26


class TurnInput(PriceOf):
    market: Place | None = Field(
        None, description="A market with position reports. Empty for another price"
    )
    crowd: Literal["long", "short"] = Field(
        description="Where the crowd stands. long: a turn down is looked for. short: a turn up"
    )


@capability(
    id="positioning.week_turn", service=SERVICE, title="Has the weekly chart turned?",
    does="Looks for three signs on the weekly chart that a crowd has started to lose, and names "
    "the price at which that would be wrong",
    example={"symbol": "NIFTY50", "crowd": "long"},
)  # fmt: skip
def week_turn(ctx: Context, given: TurnInput) -> Answer:
    found, held = turned(ctx, given.market, given, given.crowd, given.day())
    known = found.state != "unknown"
    return Answer(
        headline=headline(held.title, given.crowd, found), facts=facts(found),
        tables=[table(found, given.crowd)] if known else [],
        charts=[chart(held, found, given.day())] if known else [],
        notes=[
            "The signs come from weeks that are over. The days since then count only to see "
            "whether the price went beyond the turning point.",
            "Three signs, looked for in the last four full weeks. No sign means no.",
            *held.notes(given.day()),
        ],
        data={"state": found.state, "why": found.why, "sure": found.sure, "stop": found.stop},
        status="ok" if known else "partial", reason_code="" if known else found.why,
        as_of=held.days[-1].day, market=held.market,
    )  # fmt: skip


def turned(
    ctx: Context, market: str | None, given: PriceOf, side: Side, on: date
) -> tuple[Turn, Prices]:
    held = prices(ctx, market, given, on - timedelta((FAR * 2 + RECENT + 6) * 7), on)
    return crowds.still(crowds.turn(held.weeks(on), side), held.days, side), held


def sign(name: str, side: Side, used: int) -> str:
    """In words. A share that is not a year old has no high of a year."""
    text = mirrored(SIGNS[name], side)
    return text if used > FAR else text.replace("the last year", f"the {used} weeks known")


def mirrored(text: str, side: Side) -> str:
    if side == "long":
        return text
    swap = {"high": "low", "low": "high", "above": "below", "below": "above"}
    return " ".join(
        swap.get(w.rstrip(","), w.rstrip(",")) + ("," if w.endswith(",") else "")
        for w in text.split()
    )


def headline(title: str, side: Side, found: Turn) -> str:
    if found.state == "yes":
        way = "down" if side == "long" else "up"
        return f"{title} has turned {way} on the weekly chart: {sign(found.why, side, found.used)}."
    if found.state == "unknown":
        return f"Not enough to judge: {found.used} full weeks of prices. {WHY[found.why]}"
    return f"{title} has not turned against the crowd. {WHY[found.why]}"


def facts(found: Turn) -> list[Fact]:
    if found.stop is None:
        return [Fact(label="Full weeks", value=found.used)]
    return [
        *([Fact(label="How sure", value=found.sure, how="high with two different signs, or with a "
                "new high or low of a full year")] if found.state == "yes" else []),
        Fact(label="Wrong beyond", value=written(found.stop), how="the last turning point of the "
             "weekly chart" if found.pivot else f"the furthest price of the last {LOOK} weeks; "
             "there was no clear turning point"),
        Fact(label="Week of that price", value=found.stop_week),
        Fact(label="Full weeks", value=found.used),
    ]  # fmt: skip


def table(found: Turn, side: Side) -> Table:
    at = dict(found.signs)
    return Table(
        title="The three signs", columns=["Sign", "Seen in the week of"],
        rows=[[sign(name, side, found.used), at.get(name, "not seen")] for name in SIGNS],
    )  # fmt: skip


def chart(held: Prices, found: Turn, on: date) -> Chart:
    weeks: list[Week] = held.weeks(on)[-SHOWN:]
    return Chart(
        title="Weekly prices", kind="candles", x=[w.start.isoformat() for w in weeks],
        series={"open": [w.open for w in weeks], "high": [w.high for w in weeks],
                "low": [w.low for w in weeks], "close": [w.close for w in weeks]},
        marks=[{"y": found.stop, "label": f"wrong beyond {written(found.stop)}"}],
    )  # fmt: skip

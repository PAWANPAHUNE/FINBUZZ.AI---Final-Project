"""Danger signs: a market top, and a bubble."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Annotated

import pandas as pd
from pydantic import Field, StringConstraints

from finbuzz.data.contracts import DataGap
from finbuzz.finance import regimes, tops
from finbuzz.finance.breadth import Part
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market.breadth import from_parts, left_out, score_table
from finbuzz.services.market.common import (
    INDICES,
    SERVICE,
    US_LIMITS,
    OnDay,
    behind,
    index_rows,
    no_price,
    reading_day,
    say_day,
    title,
)
from finbuzz.services.market.index import Traded, short_sessions, traded
from finbuzz.services.theses.store import Symbol

YEAR = 252
LONG = 10 * YEAR
QUARTER = 63
MOST_OF = 0.95
FEWEST_PARTS = 0.5
"""Weight of the known parts below which there is no score."""
FEAR = "INDIAVIX"
LEADERS = ("NIFTYIT", "NIFTYAUTO", "NIFTYREALTY", "NIFTYMETAL", "NIFTYENERGY", "NIFTYPSUBANK",
           "NIFTYMEDIA", "NIFTYINFRA")  # fmt: skip
DEFENSIVE, OFFENSIVE = ("NIFTYFMCG", "NIFTYPHARMA"), ("NIFTYBANK", "NIFTYAUTO", "NIFTYREALTY",
                                                      "NIFTYMETAL", "NIFTYIT")  # fmt: skip
MAIN_TWO = ("NIFTY50", "NIFTYBANK")
INDEX_NAMES = tuple(dict.fromkeys(MAIN_TWO + LEADERS + DEFENSIVE + OFFENSIVE))
"""Every index that the score reads."""
MEANS = {
    "Green": "Few signs of a top.", "Yellow": "Early signs. Watch new positions more closely.",
    "Orange": "Several signs. The method takes some profit and tightens stops.",
    "Red": "Many signs. The method cuts risk clearly.",
    "Critical": "Nearly every sign. The method keeps mostly cash.",
}  # fmt: skip
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=600)]
Ratio = Annotated[float | None, Field(gt=0, le=10)]


class RiskInput(OnDay):
    index: Symbol = Field(
        "NIFTY500", description="Index whose members show the breadth: NIFTY500 or NIFTY50"
    )
    puts_to_calls: Ratio = Field(
        None, description="Open puts for each open call on the index, such as 0.9, if you know it"
    )
    borrowed_growth: float | None = Field(
        None, ge=-100, le=1000,
        description="Growth in a year of money borrowed to buy shares, in %. SEBI and NSE publish "
                    "the margin trading totals",
    )  # fmt: skip


def held_indices(
    ctx: Context, names: tuple[str, ...], day: date, days: int, least: int = 1
) -> dict[str, pd.DataFrame]:
    """Prices of each index that has one on that day, and at least so many days of them."""
    found = {}
    for name in names:
        try:
            rows = index_rows(ctx, name, day, days)
        except DataGap:
            continue
        if len(rows) >= least and rows.index[-1].date() == day:
            found[name] = rows
    return found


def breadth_of(ctx: Context, index: str, day: date) -> tuple[Answer | None, str]:
    try:
        return ctx.call("market.breadth", index=index, history_days=60, on=day), ""
    except (CannotDo, DataGap) as gap:
        return None, f"Breadth of {title(index)}: {gap.reason}."


def last_value(ctx: Context, name: str, day: date) -> float | None:
    held = held_indices(ctx, (name,), day, 5)
    return float(held[name]["close"].iloc[-1]) if held else None


def _pair(ctx: Context, day: date) -> list[Traded]:
    """Both main indices, without one that has no price on that day."""
    found = []
    for name in MAIN_TWO:
        try:
            one = traded(ctx, name, day, 300, tops.WINDOW + 1, "IN")
        except DataGap:
            continue
        if len(one.rows) and one.rows.index[-1].date() == day:
            found.append(one)
    return found


def _away(rows: pd.DataFrame) -> float:
    return (rows["close"].iloc[-1] / rows["high"].tail(YEAR).max() - 1) * 100


@capability(
    id="market.top_risk", service=SERVICE, title="Risk of a market top",
    does="Scores six signs that a rise is coming to its end, 0 calm to 100",
    items=("skill:market-top-detector", "X-AT-031"), example={"index": "NIFTY50"}, slow=True,
)  # fmt: skip
def top_risk(ctx: Context, given: RiskInput) -> Answer:
    day = reading_day(ctx, given.on)
    pair = _pair(ctx, day)
    if not pair:
        raise no_price(ctx, "NIFTY50", day, 300)
    leading = held_indices(ctx, LEADERS, day, 300, int(YEAR * MOST_OF))
    groups = held_indices(ctx, tuple(dict.fromkeys(DEFENSIVE + OFFENSIVE)), day, 60)
    wide, without = breadth_of(ctx, given.index, day)
    cut_short = short_sessions(ctx, pair, "IN")
    sold = [tops.selling(t.rows, cut_short) for t in pair]
    parts: dict[str, Part] = {
        "distribution": tops.distribution(*sold) if len(sold) == 2 else tops.distribution(None,
                                                                                         None),
        "leaders": tops.leaders(leading, len(LEADERS)),
        "rotation": tops.rotation(*({n: groups[n]["close"] for n in side if n in groups}
                                    for side in (DEFENSIVE, OFFENSIVE)),
                                  len(DEFENSIVE + OFFENSIVE)),
        "divergence": tops.divergence(wide and wide.data["above_200"],
                                      wide and wide.data["above_50"], _away(pair[0].rows)),
        "technical": tops.technical([t.rows for t in pair]),
        "mood": tops.mood(last_value(ctx, FEAR, day), given.puts_to_calls, None,
                          given.borrowed_growth),
    }  # fmt: skip
    known = sum(tops.WEIGHTS[n] for n, p in parts.items() if p.score is not None)
    if known < FEWEST_PARTS:
        said = f"only {known:.0%} of the score can be worked out for {say_day(day)}. {without}"
        raise CannotDo(said.strip(), "too_few_parts", "missing")
    found = tops.risk(parts)
    assert found is not None
    read = {t.index for t in pair} | set(leading) | set(groups)
    unread = [INDICES[n] for n in INDEX_NAMES if n not in read]
    short = [INDICES[n] for n in LEADERS if n not in leading]
    missing = found.parts_used < len(parts) or bool(unread or short)
    without_them = f" Without enough prices for {', '.join(unread)}." if unread else ""
    if only_short := [n for n in short if n not in unread]:
        without_them += (
            f" Without a whole year of prices, {', '.join(only_short)} "
            f"{'is' if len(only_short) == 1 else 'are'} not among the leading sectors."
        )
    return Answer(
        headline=f"Top risk {found.score} of 100 on {say_day(day)}, "
                 f"{found.zone.lower()}{from_parts(parts)}.{without_them} {MEANS[found.zone]}",
        facts=[
            Fact(label="Top risk", value=found.score, how="weighted average of the parts below"),
            Fact(label="Signs that could be read", value=found.parts_used, unit="of 6"),
            Fact(label="Main index from its high of a year", value=round(_away(pair[0].rows), 1),
                 unit="%", how=title(pair[0].index)),
        ],
        tables=[score_table(parts, tops.WEIGHTS),
                Table(title="Distance from the high of a year", columns=["Index", "Distance"],
                      units=["", "%"],
                      rows=sorted(([INDICES[n], round(_away(r), 1)] for n, r in leading.items()),
                                  key=lambda r: r[1]))],
        notes=[US_LIMITS, *behind(ctx, given.on, day),
               *(t.note for t in pair if t.note), *left_out(parts),
               *([without] if without else []),
               *([f"Without a whole year of prices, so left out: {', '.join(short)}."]
                 if short else []),
               "The original reads eight US growth funds as leaders. Here they are eight Nifty "
               "sector indices, so the scores of both markets cannot be compared.",
               *(["Selling days and rotation say much the same here, so rotation counts for 80%."]
                 if found.discounted else [])],
        as_of=day, status="partial" if missing else "ok",
        reason_code="part_missing" if missing else "",
        data={"day": day, "score": found.score, "safety": round(100 - found.score, 1),
              "zone": found.zone, "parts": {n: p.score for n, p in parts.items()}},
    )  # fmt: skip


SIGNS = {
    "options": "Puts for each call",
    "calm": "Calm of the fear index near a high",
    "borrowing": "Growth of borrowed money",
    "new_issues": "New issues against five years",
    "narrowness": "Few shares carry a high",
    "speed": "Rise of three months, ranked in ten years",
}
JUDGED = {
    "talk": "Shares are the talk of people who never bought any",
    "searches": "Searches and reports about easy money jump",
    "prices_ignored": "High prices are explained away with a story",
}


class BubbleInput(RiskInput):
    new_issues: float | None = Field(
        None, ge=0, le=100,
        description="Number of new issues this quarter divided by the average quarter of the last "
                    "five years",
    )  # fmt: skip
    first_day_gain: float | None = Field(
        None, ge=-100, le=1000, description="Average first-day gain of those new issues, in %"
    )
    talk: Evidence | None = Field(
        None, description=f"{JUDGED['talk']}: what you saw yourself, with a day. Counts one point"
    )
    searches: Evidence | None = Field(
        None, description=f"{JUDGED['searches']}: the figure you saw, with a day. Counts one point"
    )
    prices_ignored: Evidence | None = Field(
        None, description=f"{JUDGED['prices_ignored']}: an example, with a day. Counts one point"
    )


def _speed(close: pd.Series) -> float | None:
    """Rank of the last three-month return among those of ten years, in %."""
    moved = close.pct_change(QUARTER).dropna().tail(LONG)
    if len(moved) < MOST_OF * (LONG - QUARTER):
        return None
    return float((moved <= moved.iloc[-1]).mean() * 100)


@capability(
    id="market.bubble", service=SERVICE, title="Bubble risk",
    does="Counts measured signs of a bubble, and those you saw yourself, up to 15 points",
    items=("skill:us-market-bubble-detector", "X-AT-032"),
    example={"index": "NIFTY50", "puts_to_calls": 0.9}, slow=True,
)  # fmt: skip
def bubble(ctx: Context, given: BubbleInput) -> Answer:
    day = reading_day(ctx, given.on)
    rows = held_indices(ctx, ("NIFTY50",), day, LONG + QUARTER)
    if not rows:
        raise no_price(ctx, "NIFTY50", day, LONG + QUARTER)
    main = rows["NIFTY50"]
    near = _away(main) >= -5
    wide, without = breadth_of(ctx, given.index, day)
    values: dict[str, float | None] = {
        "options": given.puts_to_calls, "calm": last_value(ctx, FEAR, day),
        "borrowing": given.borrowed_growth, "new_issues": given.new_issues,
        "narrowness": wide.data["above_50"] if wide else None, "speed": _speed(main["close"]),
    }  # fmt: skip
    measured = {n: regimes.bubble_part(n, v, near, given.first_day_gain) for n, v in values.items()}
    seen = {n: getattr(given, n) for n in JUDGED if getattr(given, n)}
    found = regimes.bubble(measured, dict.fromkeys(seen, True))
    if found is None:
        step = ("type the number of new issues or the ratio of puts to calls into the form, or "
                "see on the page Sources which source gives such prices")  # fmt: skip
        raise CannotDo(f"none of the measured signs is known: {step}", "too_few_parts", "missing")
    missing = [n for n, p in measured.items() if p is None]
    span = f"{found.phase}" if found.phase == found.worst else f"{found.phase} to {found.worst}"
    if seen:
        ctx.own("what you saw yourself")
    read = (f", from {len(measured) - len(missing)} of {len(measured)} measured signs"
            if missing else "")  # fmt: skip
    return Answer(
        headline=f"{found.points} of {found.possible} points for a bubble on {say_day(day)}: "
                 f"{span.lower()}{read}.",
        facts=[
            Fact(label="Points", value=found.points, how="measured signs, plus one for each sign "
                                                         "you described"),
            Fact(label="Points that could be reached", value=found.possible,
                 how="15 less two for each sign that is not known"),
            Fact(label="Phase", value=found.phase),
            Fact(label="Worst case", value=found.worst, how="if every unknown sign were at its "
                                                            "highest"),
        ],
        tables=[_signs(values, measured), _yours(seen)],
        notes=[US_LIMITS, *behind(ctx, given.on, day), *([without] if without else []),
               *([f"Not known: {', '.join(SIGNS[n].lower() for n in missing)}."]
                 if missing else []),
               "A high count says that prices rest on mood. It does not say when they fall."],
        as_of=day, status="partial" if missing else "ok",
        reason_code="part_missing" if missing else "",
        data={"day": day, "points": found.points, "possible": found.possible,
              "phase": found.phase, "worst": found.worst, "parts": measured},
    )  # fmt: skip


def _signs(values: Mapping[str, float | None], measured: Mapping[str, int | None]) -> Table:
    return Table(title="Measured signs", columns=["Sign", "Value", "Points of 2"],
                 rows=[[SIGNS[n], None if v is None else round(v, 2), measured[n]]
                       for n, v in values.items()])  # fmt: skip


def _yours(seen: Mapping[str, str]) -> Table:
    return Table(title="What you saw yourself", columns=["Sign", "What you wrote"],
                 rows=[[JUDGED[n], seen.get(n, "nothing")] for n in JUDGED])  # fmt: skip

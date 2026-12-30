"""How shares took their results, and whether the move goes on."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import NamedTuple

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import results
from finbuzz.finance.results import Drift, Liquid, Reaction, When
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market.common import US_LIMITS, OnDay, frame, reading_day, say_day
from finbuzz.services.market.saves import EVENTS, exact
from finbuzz.services.news.calendar import shares
from finbuzz.services.news.common import SERVICE
from finbuzz.services.priced import corrected_only
from finbuzz.services.theses.store import Symbol

CRORE = 1e7
SAYS_WHEN = {
    "before": "before trading", "during": "in trading hours", "after": "after trading",
    "unknown": "not known",
}  # fmt: skip
TIMES = ("Most sources give a results day without a time. Then the day of the larger move counts, "
         "the results day or the next one. For results in trading hours the whole day's move is "
         "taken, because no free source has prices within the day.")  # fmt: skip


class ReactionInput(OnDay):
    symbols: list[Symbol] = Field(
        [], max_length=100,
        description="Shares, such as INFY, one on each line. Empty: those of your trade ideas",
    )  # fmt: skip
    index: str = Field("", max_length=40, description="Or all members of an index, such as NIFTY50")
    back: int = Field(14, ge=1, le=60, description="Days to look back for results")
    when: When = Field(
        "unknown",
        description="When the results came: before trading, during it or after it. If you do not "
        "know, leave unknown",
    )
    results_day: date | None = Field(
        None, description="Day of the results, if you want to give it yourself for one share"
    )


QUARTER = 100
"""Days in which every company gives results once."""
NOT_YET, NO_PRICES, TOO_FEW = (
    "No trading day has answered the results yet, or a price is missing: ",
    "Prices are missing for ", "Too few prices for a grade, 200 days are needed: ",
)  # fmt: skip
TYPE_IT = "If you know the day of one share, write it into the field Results day. For all of them: "


class Reported(NamedTuple):
    symbol: str
    day: date
    rows: pd.DataFrame
    answer: Reaction


def reported(ctx: Context, given: ReactionInput, day: date) -> tuple[list[Reported], list[str]]:
    """Shares with results in the time asked for whose prices answer them, and what is missing."""
    names, whose = shares(ctx, given.symbols, given.index, day)
    notes = [whose] if whose else []
    if given.results_day:
        if len(names) != 1:
            raise CannotDo("give one share together with a results day", "one_share")
        if given.results_day > day:
            raise CannotDo("that results day has not come yet", "future_day")
        ctx.own("a results day")
        when = {names[0]: given.results_day}
    else:
        ctx.progress("Looking up the results days")
        start = day - timedelta(given.back)
        try:
            found = ctx.data.events(start, day, symbols=names, known_on=day)
        except DataGap as gap:
            raise CannotDo(f"no results days are known: {exact(gap.reason)}", gap.reason_code,
                           "missing") from gap  # fmt: skip
        said = [exact(n) for n in found.notes]
        notes += said
        when = {e.symbol: e.day for e in found if e.kind == "results"}  # The latest one.
        if not when and any(EVENTS in n for n in said):
            # Without a list of dates, nothing found does not mean that nobody reported.
            raise CannotDo(
                f"no saved list says which of these shares had results from {say_day(start)} to "
                f"{say_day(day)}. {TYPE_IT}{EVENTS}", "no_results_days", "missing",
            )  # fmt: skip
    if not when:
        return [], notes
    ctx.progress("Reading the prices")
    first = day - timedelta(400)
    bars, gaps = corrected_only(*ctx.data.many_bars(list(when), first, day, known_on=day))
    made, waiting = [], []
    for name, told in when.items():
        if name not in bars:
            continue
        rows = frame(bars[name])
        answer = results.reaction(rows, told, given.when)
        if answer is None:
            waiting.append(name)
        else:
            made.append(Reported(name, told, rows, answer))
    if waiting:
        notes.append(f"{NOT_YET}{', '.join(sorted(waiting))}.")
    if gaps:
        notes.append(f"{NO_PRICES}{', '.join(sorted(gaps))}.")
    return made, notes


def _last_quarter(
    ctx: Context, given: ReactionInput, day: date
) -> tuple[ReactionInput, list[Reported], list[str]]:
    """One share alone gives results once a quarter. When there were none in the days asked for,
    the last ones before count, with their day."""
    alone = len(given.symbols) == 1 and not given.index and not given.results_day
    wider = given.model_copy(update={"back": QUARTER})
    try:
        found, notes = reported(ctx, given, day)
    except CannotDo as stop:
        if not alone or stop.reason_code != "no_results_days":
            raise
        found, notes = [], []
    if found or not alone:
        return given, found, notes
    found, notes = reported(ctx, wider, day)
    if found:
        notes.append(f"No saved list names results of it in the last {given.back} days, so these "
                     "are the last ones known before.")  # fmt: skip
    return wider, found, notes


def _nobody(given: ReactionInput, day: date, notes: Sequence[str]) -> str:
    """Why nothing can be graded, without what the price sources say about old years."""
    known = [n for n in notes if n.startswith((NOT_YET, NO_PRICES, TOO_FEW))]
    if known or given.results_day:
        return " ".join([f"no share can be graded {_span(given, day)}.", *known])
    who = f"{given.symbols[0]} gave" if len(given.symbols) == 1 else "any of these shares gave"
    return (f"no saved list says that {who} results in the {given.back} days up to "
            f"{say_day(day)}. If you know the day of one share, type it into the box Results day. "
            "The next results show under Company events ahead")  # fmt: skip


def _span(given: ReactionInput, day: date) -> str:
    if given.results_day:
        return f"on the results of {say_day(given.results_day)}"
    return f"on results in the {given.back} days up to {say_day(day)}"


@capability(
    id="news.reactions", service=SERVICE, title="How shares took their results",
    does="Grades shares that reported lately by the opening gap, the trend before, volume and the "
         "50 and 200-day average",
    items=("skill:earnings-trade-analyzer", "X-AT-005", "X-DIV-11"),
    example={"symbols": ["INFY"], "back": 30}, private=True, slow=True,
    feature="rating_or_target", explains=False,
)  # fmt: skip
def reactions(ctx: Context, given: ReactionInput) -> Answer:
    day = reading_day(ctx, given.on)
    given, found, notes = _last_quarter(ctx, given, day)
    graded = [(r, results.graded(r.rows, r.answer)) for r in found]
    short = sorted(r.symbol for r, g in graded if g is None)
    if short:
        notes.append(f"{TOO_FEW}{', '.join(short)}.")
    rows = sorted(((r, g) for r, g in graded if g), key=lambda x: -x[1].score)
    if not rows:
        raise CannotDo(_nobody(given, day, notes), "no_results", "not_evaluable")
    best = rows[0]
    return Answer(
        headline=f"Shares graded {_span(given, day)}: {len(rows)}. "
                 f"The highest grade is {best[1].grade}, for {best[0].symbol}.",
        facts=[Fact(label="Shares graded", value=len(rows)),
               Fact(label="Grade A or B", value=sum(g.grade in "AB" for _, g in rows)),
               Fact(label="Shares that rose on the results", value=sum(
                   r.answer.percent > 0 for r, _ in rows))],
        tables=[
            Table(title="Grades",
                  columns=["Share", "Results", "Time", "Answer on", "Move", "Score", "Grade"],
                  units=["", "", "", "", "%", "", ""],
                  rows=[[r.symbol, r.day, SAYS_WHEN[r.answer.when],
                         r.rows.index[r.answer.place].date(), round(r.answer.percent, 2), g.score,
                         g.grade] for r, g in rows]),
            Table(title="What the grades are made of",
                  columns=["Share", "20 days before", "Volume, 20 to 60 days",
                           "To the 200-day average", "To the 50-day average"],
                  units=["", "%", "x", "%", "%"],
                  rows=[[r.symbol, *(round(g.values[n], 2)
                                     for n in ("trend", "volume", "long", "short"))]
                        for r, g in rows]),
        ],
        notes=[US_LIMITS, TIMES, *notes,
               "The grade counts the size of the gap, not its direction, as in the original: look "
               "at the move. It says how the share behaved, not what it will do."],
        as_of=day, output_class="security_opinion",
        data={"shares": [{"symbol": r.symbol, "day": r.day, "move": r.answer.percent,
                          "score": g.score, "grade": g.grade, "parts": g.parts}
                         for r, g in rows]},
    )  # fmt: skip


class DriftInput(ReactionInput):
    back: int = Field(45, ge=7, le=90, description="Days to look back for results")
    least_gap: float = Field(3, ge=0, le=50, description="Least rise on the results, in percent")
    least_value: float = Field(
        10, gt=0, le=10_000, description="Least trade of a day, in crore rupees"
    )


STAGES = {"breakout": "above the pullback", "pullback": "pullback seen",
          "waiting": "no pullback yet", "too old": "too long ago"}  # fmt: skip
_ORDER = tuple(STAGES)


@capability(
    id="news.drift", service=SERVICE, title="Shares that keep rising after results",
    does="Finds shares that jumped on their results, fell back for a week and rise again",
    items=("skill:pead-screener", "X-AT-006"), example={"symbols": ["INFY"]}, private=True,
    slow=True, feature="rating_or_target", explains=False,
)  # fmt: skip
def drift(ctx: Context, given: DriftInput) -> Answer:
    day = reading_day(ctx, given.on)
    found, notes = reported(ctx, given, day)
    least = Liquid(given.least_value * CRORE, 100_000, 20)
    rows = []
    for r in found:
        if r.answer.percent < given.least_gap:
            continue
        week = results.weeks(r.rows, r.day)
        if week.tail(8).isna().any().any():
            notes.append(f"A price is missing for {r.symbol}, so it is left out.")
            continue
        held = results.drift(week, r.day, float(r.rows["close"].iloc[-1]))
        rows.append((r, held, results.scored(r.answer.percent, held, r.rows, least)))
    rows.sort(key=lambda x: (_ORDER.index(x[1].stage), -x[2][0]))
    counts = {s: sum(h.stage == s for _, h, _ in rows) for s in _ORDER}
    return Answer(
        headline=f"Shares that jumped {_span(given, day)}: {len(rows)}. "
                 f"{counts['breakout']} of them rise again after a pullback."
        if rows else f"No share here rose {given.least_gap:g}% or more {_span(given, day)}.",
        facts=[Fact(label="Shares with results", value=len(found)),
               Fact(label="Jumped on results", value=len(rows)),
               Fact(label="Rise again after a pullback", value=counts["breakout"]),
               Fact(label="Pullback seen", value=counts["pullback"])],
        tables=[_drifts(rows)],
        notes=[US_LIMITS, TIMES, *notes, _week_note(ctx, day),
               "The least trade of a day, 100,000 shares and a price of 20 rupees were chosen for "
               "India without a test; the original asks for 25 million dollars.",
               "The original's target is always twice the risk, so that part of the score says "
               "only whether the price is above the low of the pullback."],
        as_of=day, output_class="security_opinion",
        data={"shares": [{"symbol": r.symbol, "day": r.day, "gap": r.answer.percent,
                          "stage": h.stage, "level": h.level, "stop": h.stop, "score": s[0]}
                         for r, h, s in rows], "counts": counts},
    )  # fmt: skip


def _week_note(ctx: Context, day: date) -> str:
    """The original calls a week whole only on a Friday. Here the trading days decide."""
    sunday = day + timedelta(6 - day.weekday())
    try:
        left = [d for d in ctx.data.trading_days(day, sunday) if d > day]
    except DataGap:
        return "Whether the week is over is not known."
    if left:
        return "This week is not over yet, so its reading can still change."
    return "The last week is complete."


def _drifts(rows: Sequence[tuple[Reported, Drift, tuple[float, str, dict]]]) -> Table:
    return Table(
        title="Shares by stage",
        columns=["Share", "Results", "Rise on results", "Stage", "Weeks since", "High to pass",
                 "Low of the pullback", "Above the high", "Score", "Setup"],
        units=["", "", "%", "", "", "INR", "INR", "%", "", ""],
        rows=[[r.symbol, r.day, round(r.answer.percent, 2), STAGES[h.stage], h.weeks, h.level,
               h.stop, None if h.above is None else round(h.above, 2), s[0], s[1]]
              for r, h, s in rows],
    )  # fmt: skip

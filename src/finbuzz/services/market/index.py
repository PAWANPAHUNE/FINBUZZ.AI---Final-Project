"""State of the index itself: rally attempts, follow-through days and distribution days."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import market
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.market.common import (
    INDICES,
    ON,
    SERVICE,
    US_LIMITS,
    Market,
    behind,
    index_rows,
    reading_day,
    say_day,
    short_days,
    title,
)
from finbuzz.services.theses.store import Symbol

REPLAY, SEEN = 500, 80
"""Trading days that are replayed, and days in which distribution days are looked for."""
FUNDS = {"NIFTY50": "NIFTYBEES", "NIFTYNEXT50": "JUNIORBEES", "NIFTYBANK": "BANKBEES",
         "SP500": "SPY", "NASDAQ100": "QQQ"}  # fmt: skip
"""The oldest fund on each index, for the days on which the index has no volume."""
PAIRS = {"IN": ("NIFTY50", "NIFTYBANK"), "US": ("SP500", "NASDAQ100")}
NAMES = {**INDICES, "SP500": "S&P 500", "NASDAQ100": "Nasdaq 100"}
MEANS = {
    "no signal": "No fall of 3% or more is on record, so there is nothing to confirm.",
    "correction": "The index fell and no rally attempt has begun.",
    "rally attempt": "A rally attempt is one to three days old. It is too early to confirm it.",
    "window open": "The rally attempt has reached day 4 to 10. A strong day on more volume would "
                   "confirm it.",
    "follow-through": "A follow-through day confirmed the rally and still holds.",
    "uptrend resumed": "The index closed above the high it fell from, without a follow-through "
                       "day.",
    "rally failed": "The last rally attempt failed. The count starts again.",
    "follow-through failed": "The low of the rally was broken, so the follow-through day failed.",
    "no reading": "The volume of an index is missing, so there is no reading.",
}  # fmt: skip


@dataclass(frozen=True)
class Traded:
    """Daily prices with a volume that can be compared from day to day."""

    index: str
    rows: pd.DataFrame
    used: str
    note: str


def _whole(rows: pd.DataFrame, days: int) -> bool:
    return bool(len(rows) and (rows["volume"].tail(days) > 0).all())


def traded(ctx: Context, index: str, day: date, days: int, need: int, where: str) -> Traded:
    """The index with its own volume, or else the oldest fund on it with price and volume.

    A day without volume is a hole in the data, never a quiet day."""
    rows = index_rows(ctx, index, day, days, where)
    fund = FUNDS.get(index)
    if _whole(rows, need) or fund is None:
        return Traded(index, rows, index, "")
    try:
        other = index_rows(ctx, fund, day, days, where)
    except DataGap:
        return Traded(index, rows, index, "")
    if not _whole(other, need) or other.index[-1] < rows.index[-1]:
        return Traded(index, rows, index, "")
    note = (f"The volume of {NAMES.get(index, index)} has gaps, so price and volume are those of "
            f"the fund {fund}.")  # fmt: skip
    return Traded(index, other, fund, note)


class IndexPair(Given):
    market: Market = Field("IN", description="IN for India, US for the United States")
    first: Symbol | None = Field(None, description="Main index. Left out: NIFTY50, or SP500")
    second: Symbol | None = Field(
        None, description="Index that confirms. Left out: NIFTYBANK, or NASDAQ100"
    )
    on: date | None = ON

    def pair(self) -> tuple[str, str]:
        one, two = PAIRS[self.market]
        return self.first or one, self.second or two


def pair_rows(
    ctx: Context, given: IndexPair, day: date, days: int, need: int
) -> tuple[list[Traded], set[date]]:
    made = [traded(ctx, s, day, days, need, given.market) for s in given.pair()]
    for one in made:
        if one.rows.index[-1].date() != day:
            raise CannotDo(
                f"the last price of {title(one.used)} is from {say_day(one.rows.index[-1].date())},"
                f" not from {say_day(day)}", "old_prices", "missing",
            )  # fmt: skip
    return made, short_sessions(ctx, made, given.market)


def short_sessions(ctx: Context, held: list[Traded], where: str) -> set[date]:
    """The sessions cut short among the days read: their volume says nothing."""
    return short_days(ctx, sorted({d.date() for one in held for d in one.rows.index}), where)


def _no_volume(held: list[Traded], days: int) -> list[str]:
    return [NAMES.get(t.index, t.index) for t in held if not _whole(t.rows, days)]


@capability(
    id="market.follow_through", service=SERVICE, title="Follow-through day",
    does="Checks whether a rally after a fall is confirmed, on two indices",
    items=("skill:ftd-detector", "X-AT-033"), example={"market": "IN"},
)  # fmt: skip
def follow_through(ctx: Context, given: IndexPair) -> Answer:
    day = reading_day(ctx, given.on, given.market)
    held, short = pair_rows(ctx, given, day, REPLAY, market.FEWEST_AFTER_A_GAP)
    found = [market.rally(t.rows, short) for t in held]
    both = market.together(found[0], found[1])
    if both.state == "no reading":
        raise CannotDo(
            f"no reading: {' and '.join(_no_volume(held, 60)) or 'an index'} has days without "
            "volume in the last three months, and the method compares volumes", "no_volume",
            "missing",
        )  # fmt: skip
    good = [r for r in found if r is not None]
    source = both.source
    score = (market.quality(good[source], held[source].rows, dual=both.dual, short=short)
             if source is not None else None)  # fmt: skip
    follow = good[source].follow if source is not None else None
    since = _days_since(held[source].rows, follow) if source is not None and follow else None
    means = MEANS[both.state]
    if both.state == "follow-through" and score and score.name == "Under pressure":
        # The score remembers the fall; the status may be calm again, and must not be denied.
        now = ("the market status is a confirmed uptrend, though the fall holds the score down"
               if both.status == "confirmed uptrend" else "it is under pressure")  # fmt: skip
        means = (f"The rally was confirmed on {say_day(follow.on)}. A later close fell below the "
                 f"low of that day; {now}.")  # fmt: skip
    return Answer(
        headline=f"{both.state.capitalize()} on {say_day(day)}. {means}",
        # Every label every time: which of them there are would tell a model that sees no
        # figures whether there was a follow-through day.
        facts=[
            Fact(label="State", value=both.state),
            Fact(label="Market status", value=both.status or "not known"),
            Fact(label="Quality of the follow-through day",
                 value=score.score if score else "none",
                 how="0 to 100, from its day, rise, volume, the second index and the days after"),
            Fact(label="Grade of the follow-through day", value=score.name if score else "none"),
            Fact(label="Follow-through day", value=follow.on if follow else "none"),
            Fact(label="Trading days since", value="none" if since is None else since,
                 unit="" if since is None else "days"),
            Fact(label="Both indices confirm", value=both.dual),
        ],
        tables=[_states(held, good), *([_quality(score)] if score else []),
                _events(held, good)],
        charts=[_price_chart(held[0], good[0])],
        notes=[US_LIMITS, *behind(ctx, given.on, day, given.market),
               *(t.note for t in held if t.note),
               "Days 4 to 10 of a rally count, with a rise of at least 1.25% on more volume than "
               "the day before. The top risk check of the original uses a stricter rule.",
               *(["Without a follow-through day there is no quality score. That is not a zero."]
                 if score is None else [])],
        as_of=day,
        data={"day": day, "state": both.state, "status": both.status, "dual": both.dual,
              "quality": score.score if score else None, "days_since": since,
              "label": score.name if score else None,
              "floor": {t.index: r.floor for t, r in zip(held, good, strict=True)}},
    )  # fmt: skip


def _days_since(rows: pd.DataFrame, follow: market.Follow) -> int:
    return int((rows.index > pd.Timestamp(follow.on)).sum())


def _states(held: list[Traded], found: list[market.Rally]) -> Table:
    return Table(
        title="Each index",
        columns=["Index", "State", "Status", "Day of the rally", "Rally fails below",
                 "Distribution days since", "Under pressure because"],
        rows=[[NAMES.get(t.index, t.index), r.state, r.status or "not known", r.day or None,
               None if r.floor is None else round(r.floor, 2), r.heavy, "; ".join(r.pressure)]
              for t, r in zip(held, found, strict=True)],
    )  # fmt: skip


def _quality(score: market.Quality) -> Table:
    return Table(title="Quality of the follow-through day", columns=["Part", "Points", "Why"],
                 rows=[list(p) for p in score.parts])  # fmt: skip


def _events(held: list[Traded], found: list[market.Rally]) -> Table:
    seen = [[e.on, NAMES.get(t.index, t.index), e.what]
            for t, r in zip(held, found, strict=True) for e in r.events]  # fmt: skip
    return Table(title="What happened, newest first", columns=["Day", "Index", "Event"],
                 rows=sorted(seen, key=lambda e: e[0], reverse=True)[:12])  # fmt: skip


def _price_chart(held: Traded, found: market.Rally) -> Picture:
    rows = held.rows.tail(120)
    first = rows.index[0].date()
    marks = [{"x": e.on, "y": round(held.rows["close"].loc[pd.Timestamp(e.on)], 2),
              "label": e.what} for e in found.events if e.on >= first]  # fmt: skip
    return Picture(title="Main index", x=list(rows.index.date),
                   series={"Close": rows["close"].round(2).tolist()}, marks=marks)  # fmt: skip


LEVELS = ("normal", "caution", "high", "severe")
TELLS = {
    "normal": "Little selling by large holders shows.",
    "caution": "Selling days are adding up. The method stops adding to positions.",
    "high": "Many selling days. The method lowers what is in shares.",
    "severe": "Heavy selling. The method lowers what is in shares sharply.",
}


@capability(
    id="market.distribution_days", service=SERVICE, title="Distribution days",
    does="Counts days on which an index fell on more volume, and the risk they show",
    items=("skill:ibd-distribution-day-monitor",), example={"market": "IN"},
)  # fmt: skip
def distribution_days(ctx: Context, given: IndexPair) -> Answer:
    day = reading_day(ctx, given.on, given.market)
    held, short = pair_rows(ctx, given, day, SEEN, market.KEEPS + 1)
    if missing := _no_volume(held, market.KEEPS + 1):
        raise CannotDo(f"no reading: {' and '.join(missing)} has days without volume in the last "
                       "five weeks", "no_volume", "missing")  # fmt: skip
    found = [market.distribution(t.rows, short) for t in held]
    worst = max((f.level for f in found), key=LEVELS.index)
    names = [NAMES.get(t.index, t.index) for t in held]
    return Answer(
        headline=f"Distribution risk on {say_day(day)}: {worst}. {TELLS[worst]}",
        facts=[
            Fact(label="Risk", value=worst, how="the worse of the two indices"),
            *(Fact(label=f"Distribution days, {which} index", value=f.in_25, unit="days",
                   how="active ones in 25 trading days")
              for which, f in zip(("main", "second"), found, strict=True)),
        ],
        tables=[
            Table(title="Counts",
                  columns=["Index", "In 5 days", "In 15 days", "In 25 days",
                           "Below its 21 and 50-day averages", "Risk"],
                  rows=[[n, f.in_5, f.in_15, f.in_25, f.below_both, f.level]
                        for n, f in zip(names, found, strict=True)]),
            Table(title="The days, newest first", columns=["Day", "Index", "Fall", "Status"],
                  units=["", "", "%", ""],
                  rows=sorted(([d.on, n, round(100 * d.fall, 2), d.status]
                               for n, f in zip(names, found, strict=True) for d in f.days),
                              key=lambda r: r[0], reverse=True)[:25]),
        ],
        notes=[US_LIMITS, *behind(ctx, given.on, day, given.market),
               *(t.note for t in held if t.note),
               "A day counts when the index falls 0.2% or more on more volume than the day before. "
               "It stops counting after 25 trading days or once the index is 5% higher.",
               "The original lowers a fund with three times the daily move. India has no such "
               "fund, so only the direction of the advice is kept."],
        as_of=day, output_class="calculation",
        data={"day": day, "level": worst,
              "counts": {t.index: [f.in_5, f.in_15, f.in_25]
                         for t, f in zip(held, found, strict=True)}},
    )  # fmt: skip

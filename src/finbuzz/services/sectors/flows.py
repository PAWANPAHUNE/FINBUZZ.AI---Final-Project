"""What foreign funds and Indian institutions bought and sold, in shares and in futures."""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

import pandas as pd

from finbuzz.data.contracts import DataGap
from finbuzz.finance import sectors
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.macro.common import as_series, points
from finbuzz.services.market.common import OnDay, last_session, say_day
from finbuzz.services.market.saves import POSITIONS
from finbuzz.services.sectors.rotation import SERVICE

WHO = {"fii": "Foreign funds", "dii": "Indian institutions"}
OLD_DAYS = 5
LONGEST_BREAK = 5
"""Calendar days between two reports: a weekend with holidays around it."""
FINAL = "in.fpi_equity_net"
ELSEWHERE = {"in.fpi_equity_primary_net": "New shares and other sales outside the exchange",
             "in.fpi_debt_net": "Debt", "in.fpi_hybrid_net": "Hybrid papers",
             "in.fpi_funds_net": "Mutual funds and AIFs",
             "in.fpi_total_net": "Everything together"}  # fmt: skip
NSDL = ("The figures of foreign funds are the final ones of the depository NSDL, for shares on the "
        "exchange. A day is the day of the report: it holds mostly the trades of the trading day "
        "before.")  # fmt: skip
FIRST = "Amounts are what the exchange reports at first. They are corrected days later."
NO_INDIAN = ("Indian institutions are left out: no free source gives their figure to a program. "
             "The score is of foreign funds alone.")  # fmt: skip


class Foreign(NamedTuple):
    net: pd.Series
    final: bool
    """From the depository. False: the first figure of the exchange, from a file the user saved."""
    why: str = ""
    """Why it is missing, or which days of it may be."""


def _known(ctx: Context, name: str, day: date) -> pd.Series:
    """By the day of the trade, as it was known on `day`."""
    return as_series(points(ctx, name, day))


def _unbroken(net: pd.Series) -> pd.Series:
    """The newest stretch without a hole: a sum over days that did not come would be wrong."""
    apart = net.index.to_series().diff() > pd.Timedelta(days=LONGEST_BREAK)
    return net[apart.cumsum() == apart.sum()] if len(net) else net


def _foreign(ctx: Context, seen: date) -> Foreign:
    """The saved figure of the exchange counts when it is as new and long enough for a month."""
    saved, why = _known(ctx, "in.fii_cash_net", seen), ""
    try:
        found = ctx.data.series(FINAL, known_on=seen)
        rows = [f for f in found if f.known_on <= seen]
        why = " ".join(getattr(found, "notes", ()))
    except DataGap as gap:
        rows, why = [], gap.reason
    final = _unbroken(as_series(sorted(rows, key=lambda f: f.period_end)))
    if final.empty or (len(saved) >= sectors.MONTH and saved.index[-1] >= final.index[-1]):
        return Foreign(saved, False, why)
    return Foreign(final, True, why)


@capability(
    id="sectors.flows", service=SERVICE, title="Foreign and Indian fund flows",
    does="What foreign and Indian institutions bought and sold in shares, and their index futures",
    items=("N-07", "skill:institutional-flow-tracker", "X-AT-036"), example={},
)  # fmt: skip
def flows(ctx: Context, given: OnDay) -> Answer:
    day = last_session(ctx, given.on)
    seen = max(day, given.on or date.today())
    foreign = _foreign(ctx, seen)
    held = {"fii": foreign.net, "dii": _known(ctx, "in.dii_cash_net", seen)}
    held = {w: s for w, s in held.items() if len(s)}
    if not held:
        raise CannotDo("The net buying and selling of foreign funds is missing: "
                       f"{foreign.why or 'nothing was known by that day'}. Try again later.",
                       "no_series", "missing")  # fmt: skip
    found = {w: sectors.flow(s) for w, s in held.items()}
    days = {w: s.index[-1].date() for w, s in held.items()}
    last = min(days.values())
    late = (day - last).days
    # The two count different days when only one of them is the report of the depository.
    together = len(held) == 2 and not foreign.final
    alone = "fii" in held and not together
    both = pd.concat(held, axis=1, join="inner").sum(axis=1) if together else pd.Series()
    lean = found["fii"].lean if alone else sectors.flow(both).lean if len(both) else None
    score = None if lean is None else sectors.lean_score(lean)
    futures, note = _futures(ctx, seen)
    drawn = sorted(set().union(*(s.tail(60).index for s in held.values())))[-60:]
    facts = [f for w, one in found.items() for f in (
        Fact(label=f"{WHO[w]}, last day", value=round(one.last, 2), unit="crore INR"),
        Fact(label=f"{WHO[w]}, that day", value=days[w]),
        Fact(label=f"{WHO[w]}, 21 days", unit="crore INR",
             value=None if one.month is None else round(one.month, 2)),
        Fact(label=f"{WHO[w]}, days in a row", value=one.streak, unit="days",
             how="buying counts up, selling counts below zero"),
    )]  # fmt: skip
    holes = foreign.final and bool(foreign.why)
    partial = "fii" not in held or score is None or holes
    return Answer(
        headline=_headline(found, days, foreign.final),
        facts=[*facts, *([Fact(label=f"Buying by {'foreign funds' if alone else 'both'}, 0 to 100",
                               value=score, how="from net against all amounts of 21 days")]
                         if score is not None else [])],
        tables=[Table(
            title="Net amounts in shares",
            columns=["Who", "Day", "That day", "5 days", "21 days", "Days in a row"],
            units=["", "", "crore INR", "crore INR", "crore INR", "days"],
            rows=[[WHO[w], days[w], round(f.last, 2), _round(f.week), _round(f.month), f.streak]
                  for w, f in found.items()]),
            *(_elsewhere(ctx, seen) if foreign.final else []), *futures],
        charts=[Picture(title="Net amount of each day", kind="bar", unit="crore INR",
                        x=[at.date() for at in drawn],
                        series={WHO[w]: [None if pd.isna(v) else v
                                         for v in s.reindex(drawn).round(2)]
                                for w, s in held.items()})],
        notes=[*([NSDL] if foreign.final else []), *([foreign.why] if holes else []),
               *([FIRST] if "dii" in held or not foreign.final else []),
               *([NO_INDIAN] if "dii" not in held else []),
               *([f"Foreign funds are missing: {foreign.why or 'not known by that day'}."]
                 if "fii" not in held else []),
               "India has no list of who holds each share by quarter as in the US. These are "
               "totals of the whole market.", *note,
               *([f"The score of buying by both counts only the days on which both are known, "
                  f"up to {say_day(both.index[-1].date())}."]
                 if together and score is not None and len(set(days.values())) > 1 else []),
               *([f"Fewer than {sectors.MONTH} days are known, so there is no sum of the month "
                  "and no score."] if score is None else [])],
        as_of=last, output_class="calculation",
        status="stale" if late > OLD_DAYS else "partial" if partial else "ok",
        reason_code="old_file" if late > OLD_DAYS else "part_missing" if partial else "",
        data={"day": last, "days": days, "score": score, "final": foreign.final,
              "flows": {w: f._asdict() for w, f in found.items()}},
    )  # fmt: skip


def _elsewhere(ctx: Context, seen: date) -> list[Table]:
    """What foreign investors did outside the exchange's shares, from the same reports."""
    rows = []
    for name, title in ELSEWHERE.items():
        if len(net := _known(ctx, name, seen)):
            one = sectors.flow(net)
            rows.append([title, net.index[-1].date(), round(one.last, 2), _round(one.month)])
    return [Table(title="Foreign investors elsewhere", columns=["What", "Day", "That day",
                  "21 days"], units=["", "", "crore INR", "crore INR"],
                  rows=rows)] if rows else []  # fmt: skip


def _headline(found: dict[str, sectors.Flow], days: dict[str, date], final: bool) -> str:
    """One day is named once; two different days are named beside their own figure."""
    one_day = len(set(days.values())) == 1 and not (final and len(found) > 1)
    of = {w: "in NSDL's report of" if final and w == "fii" else "on" for w in found}
    said = [
        f"{WHO[w]} {'bought' if f.last > 0 else 'sold'} for {abs(f.last):,.0f} crore rupees "
        f"more than they {'sold' if f.last > 0 else 'bought'}"
        + ("" if one_day else f" {of[w]} {say_day(days[w])}")
        for w, f in found.items()
    ]
    return "; ".join(said) + (
        f" {of[next(iter(found))]} {say_day(min(days.values()))}." if one_day else "."
    )


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _futures(ctx: Context, day: date) -> tuple[list[Table], list[str]]:
    rows = []
    for who, name in (*WHO.items(), ("pro", "Brokers' own trades"), ("client", "Others")):
        long, short = (_known(ctx, f"in.{who}_future_index_{side}", day)
                       for side in ("long", "short"))  # fmt: skip
        if len(long) and len(short) and long.index[-1] == short.index[-1]:
            total = long.iloc[-1] + short.iloc[-1]
            rows.append([name, long.index[-1].date(), int(long.iloc[-1]), int(short.iloc[-1]),
                         round(100 * long.iloc[-1] / total, 1) if total else None])  # fmt: skip
    if not rows:
        return [], [f"Positions in index futures are not known. {POSITIONS}."]
    return [Table(title="Open index futures",
                  columns=["Who", "Day", "Bought", "Sold", "Part bought"],
                  units=["", "", "contracts", "contracts", "%"], rows=rows)], []  # fmt: skip

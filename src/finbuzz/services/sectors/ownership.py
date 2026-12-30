"""Who owns a company, quarter by quarter, with the day each list was published."""

from __future__ import annotations

from datetime import date

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.harness.runs import EXAMPLE
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.market.common import ON, last_session, say_day
from finbuzz.services.saving import local_day
from finbuzz.services.sectors.rotation import SERVICE
from finbuzz.services.theses.store import Symbol

KINDS = {"promoter": "Promoters", "foreign": "Foreign funds", "mutual": "Mutual funds",
         "insurance": "Insurance companies", "pledged": "Promoter shares pledged"}  # fmt: skip
NOTABLE = 1.0
"""Change in a quarter, in percentage points, that is named. Our own choice."""
OLD = 200
WHERE = (
    "What to do: open nseindia.com/companies-listing/corporate-filings-shareholding-pattern, "
    "choose {}, and type the percentages of the last two quarters into the box Quarters of this "
    "service. Once typed, they are used again on every page"
)


class Quarter(Given):
    period_end: date = Field(description="Last day of the quarter")
    published: date = Field(description="Day the company filed the list with the exchange")
    promoter: float | None = Field(None, ge=0, le=100, description="Promoters, in %")
    foreign: float | None = Field(None, ge=0, le=100, description="Foreign funds, in %")
    mutual: float | None = Field(None, ge=0, le=100, description="Mutual funds, in %")
    insurance: float | None = Field(None, ge=0, le=100, description="Insurance companies, in %")
    pledged: float | None = Field(
        None, ge=0, le=100, description="Part of the promoters' shares that is pledged, in %"
    )


class OwnersInput(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    quarters: list[Quarter] = Field(
        [], max_length=40,
        description="Shareholding of two or more quarters from the company's filings. Left out, "
                    "your own saved lists hold.<symbol>.promoter and so on are read",
    )  # fmt: skip
    on: date | None = ON


@capability(
    id="sectors.ownership", service=SERVICE, title="Promoter and ownership watch",
    does="Changes in what promoters, foreign funds and mutual funds hold, and in pledged shares",
    items=("N-03", "skill:institutional-flow-tracker"),
    example={"symbol": "INFY", "quarters": [
        {"period_end": "2026-06-30", "published": "2026-07-18", "promoter": 14.6, "foreign": 32.0,
         "mutual": 20.1},
        {"period_end": "2026-09-30", "published": "2026-10-19", "promoter": 14.5, "foreign": 30.5,
         "mutual": 21.4}]},
)  # fmt: skip
def ownership(ctx: Context, given: OwnersInput) -> Answer:
    day = last_session(ctx, given.on)
    typed_on = None
    held = _typed(ctx, given, day) if given.quarters else _saved(ctx, given.symbol, day)
    if not held and not given.quarters:
        held, typed_on = _typed_before(ctx, given, day)
    if not held:
        raise CannotDo(
            f"who owns {given.symbol} is not known here up to {say_day(day)}, because no free "
            f"source gives it to a program. {WHERE.format(given.symbol)}",
            "no_shareholding", "missing",
        )  # fmt: skip
    ends = sorted(held)
    now, before = held[ends[-1]], held[ends[-2]] if len(ends) > 1 else {}
    changes = {k: round(now[k][0] - before[k][0], 2) for k in KINDS if k in now and k in before}
    marked = {k: c for k, c in changes.items() if abs(c) >= NOTABLE}
    old = (day - ends[-1]).days > OLD
    said = "; ".join(f"{KINDS[k].lower()} {c:+.2f} points" for k, c in marked.items())
    return Answer(
        headline=f"{given.symbol}, quarter to {say_day(ends[-1])}: "
                 + (said or ("no change of a point or more" if changes
                             else "only one quarter is known, so no change")) + ".",
        facts=[Fact(label=KINDS[k], value=round(v, 2), unit="%") for k, (v, _) in now.items()]
        + [Fact(label=f"Change: {KINDS[k].lower()}", value=c, unit="points",
                how="last quarter less the one before") for k, c in changes.items()],
        tables=[Table(title="By quarter", columns=["Quarter to", "Published", *KINDS.values()],
                      units=["", "", *["%"] * len(KINDS)],
                      rows=[[e, max(known for _, known in held[e].values()),
                             *(held[e][k][0] if k in held[e] else None for k in KINDS)]
                            for e in reversed(ends)])],
        charts=[Picture(title="Who owns the company", unit="%", x=ends,
                        series={KINDS[k]: [held[e][k][0] if k in held[e] else None for e in ends]
                                for k in KINDS if k in now})],
        notes=[*([f"You typed these figures on {say_day(typed_on)}. Type newer quarters to renew "
                  "them."] if typed_on else []),
               "Companies have 21 days after the quarter to file. A list counts from the day it "
               "was filed, not from the end of the quarter.",
               *(["Promoters pledged more of their shares. When the price falls, lenders can sell "
                  "them."] if changes.get("pledged", 0) >= NOTABLE else []),
               *([f"The last list is from {say_day(ends[-1])}. A newer one should be out."]
                 if old else [])],
        as_of=ends[-1], status="stale" if old else "ok", reason_code="old_filing" if old else "",
        data={"quarter": ends[-1], "changes": changes, "marked": list(marked)},
    )  # fmt: skip


Held = dict[date, dict[str, tuple[float, date]]]


def _typed(ctx: Context, given: OwnersInput, day: date) -> Held:
    ctx.own("the shareholding you entered")
    held: Held = {}
    for one in given.quarters:
        if one.published <= one.period_end:
            raise CannotDo(f"the list for {say_day(one.period_end)} cannot be published before the "
                           "quarter ends", "bad_dates")  # fmt: skip
        if one.period_end in held:
            raise CannotDo(f"the quarter to {say_day(one.period_end)} is there twice", "twice")
        if one.published <= day:
            values = {k: getattr(one, k) for k in KINDS}
            held[one.period_end] = {k: (v, one.published) for k, v in values.items()
                                    if v is not None}  # fmt: skip
    return {e: v for e, v in held.items() if v}


def _typed_before(ctx: Context, given: OwnersInput, day: date) -> tuple[Held, date | None]:
    """What this person typed for the share the last time. The made-up figures of the example are
    nobody's."""
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT input #> '{given,quarters}' AS quarters, created_at FROM runs "
            "WHERE kind = 'service' AND ref = 'sectors.ownership' AND status = 'done' "
            "AND input #>> '{given,symbol}' = %s AND NOT starts_with(title, %s) "
            "AND jsonb_typeof(result -> 'payload') = 'object' "
            "AND jsonb_array_length(input #> '{given,quarters}') > 0 "
            "ORDER BY created_at DESC LIMIT 1", (given.symbol, EXAMPLE),
        ).fetchone()  # fmt: skip
    if row is None:
        return {}, None
    again = given.model_copy(update={"quarters": [Quarter(**q) for q in row["quarters"]]})
    return _typed(ctx, again, day), local_day("IN", row["created_at"])


def _saved(ctx: Context, symbol: str, day: date) -> Held:
    name = "".join(c if c.isalnum() else "_" for c in symbol.lower())
    held: Held = {}
    for kind in KINDS:
        try:
            found = ctx.data.series(f"hold.{name}.{kind}", known_on=day)
        except DataGap:
            continue
        for f in found:
            held.setdefault(f.period_end, {})[kind] = (f.value, f.known_on)
    return held

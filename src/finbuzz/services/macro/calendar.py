"""Days on which a figure of the economy or a decision on rates comes out."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Literal, NamedTuple
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from pydantic import Field, field_validator

from finbuzz.data.contracts import Figure
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.macro.board import LINES
from finbuzz.services.macro.common import SERVICE, points
from finbuzz.services.market.common import say_day
from finbuzz.services.saving import ZONES, local_day, save

ITEMS = ("skill:economic-calendar-fetcher", "skill:fxmacrodata-calendar")
COUNTRIES = {"IN": "India", "US": "United States"}
WEIGHTS = {1: "low", 2: "medium", 3: "high"}
MONTHS = {31: 1, 92: 3}
"""How many months lie between two values, by the longest gap of a series."""
USUAL = {"in.cpi_yoy": (1, 12), "in.food_cpi_yoy": (1, 12), "in.iip_yoy": (1, 28),
         "in.gdp_real_yoy": (2, 31)}  # fmt: skip
"""Months after the period and the day, as the ministry has done since 2025: general knowledge, not
read from its calendar. Its data do not say when a value came out."""
DELAYS = 12
"""So many of the last delays make the window."""
FEWEST_DELAYS = 4
OUT = "should be out, not in the data"
ODD_DELAY = 10
"""A delay this many days from the middle one, such as during a shutdown, is not counted."""
OLDEST = timedelta(366)
ABOUT = {"service": SERVICE, "items": ITEMS, "private": True}


class Release(Given):
    name: str = Field(max_length=120, description="What comes out, such as RBI rate decision")
    day: date = Field(description="The day it comes out")
    country: Literal["IN", "US"] = Field("IN", description="IN for India, US for United States")
    weight: Literal[1, 2, 3] = Field(
        2, description="How much it can move the market: 3 high, 2 medium, 1 low"
    )
    forecast: str = Field("", max_length=60, description="What is expected, in your words")
    link: str = Field("", max_length=500, description="Web address where the day is announced")

    @field_validator("name")
    @classmethod
    def _has_a_name(cls, value: str) -> str:
        if not (short := " ".join(value.split())):
            raise ValueError("give the release a name")
        return short

    @field_validator("link")
    @classmethod
    def _is_a_web_address(cls, value: str) -> str:
        if value and urlsplit(value).scheme not in ("http", "https"):
            raise ValueError("a link starts with https://")
        return value

    @field_validator("day")
    @classmethod
    def _is_not_long_ago(cls, value: date) -> date:
        if value < local_day("IN") - OLDEST:
            raise ValueError("this day is more than a year ago")
        return value


@capability(
    id="macro.add_release", title="Save a release day", writes=True,
    does="Saves the day of a figure or a rate decision, with what is expected, for the briefs",
    example={"name": "RBI rate decision", "day": "2027-02-05", "weight": 3}, **ABOUT,
)  # fmt: skip
def add_release(ctx: Context, given: Release) -> Answer:
    row = save(ctx, "release", lambda conn, key: _put(conn, key, given))
    ctx.own("your release days")
    said = "was there already and is replaced" if row["replaced"] else "is saved"
    return Answer(
        headline=f"{given.name} on {say_day(given.day)} {said}.",
        facts=[Fact(label="Day", value=given.day),
               Fact(label="Weight", value=WEIGHTS[given.weight])],
        notes=["The morning brief and the closing review name it when its day is near."],
        data={"id": row["id"], "day": given.day, "name": given.name},
    )  # fmt: skip


def _put(conn: psycopg.Connection, key: str, given: Release) -> dict:
    """A release with the same name on the same day takes the place of the older one."""
    if held := conn.execute("SELECT id FROM release_dates WHERE key = %s", (key,)).fetchone():
        return {"id": held["id"], "replaced": False}
    older = conn.execute(
        "UPDATE release_dates SET is_gone = true, gone_at = now() WHERE NOT is_gone "
        "AND country = %s AND day = %s AND lower(name) = lower(%s)",
        (given.country, given.day, given.name),
    ).rowcount
    made = conn.execute(
        "INSERT INTO release_dates (tenant_id, key, day, name, country, weight, forecast, link) "
        "VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (key, given.day, given.name, given.country, given.weight, given.forecast, given.link),
    ).fetchone()
    return {"id": made["id"], "replaced": older > 0}


class OneRelease(Given):
    release: UUID = Field(description="Id of the release, from the economic calendar")


@capability(
    id="macro.remove_release", title="Remove a release day", writes=True,
    does="Takes a saved release day off your list",
    example={"release": "00000000-0000-4000-8000-000000000000"}, **ABOUT,
)  # fmt: skip
def remove_release(ctx: Context, given: OneRelease) -> Answer:
    def do(conn: psycopg.Connection, key: str) -> dict:
        row = conn.execute(
            "UPDATE release_dates SET is_gone = true, gone_at = coalesce(gone_at, now()) "
            "WHERE id = %s RETURNING name, day, made_from",
            (given.release,),
        ).fetchone()
        return row or {}

    row = save(ctx, "gone", do)
    if not row:
        raise CannotDo("there is no such release on your list", "no_release", "missing")
    ctx.own("your release days")
    return Answer(headline=f"{row['name']} is off your list.", data={"id": given.release})


class Expected(NamedTuple):
    period_end: date
    first: date
    last: date
    late: bool


def next_period(end: date, months: int) -> date:
    """The last day of the month that lies so many months later."""
    at = end.year * 12 + end.month - 1 + months
    year, month = at // 12, at % 12 + 1
    return date(year, month, monthrange(year, month)[1])


def usual_day(series: str, found: Sequence[Figure], every: int) -> tuple[date, date] | None:
    """The end of the next period and the day on which its value usually comes out."""
    if series not in USUAL or not found:
        return None
    end = next_period(found[-1].period_end, MONTHS[every])
    months, day = USUAL[series]
    last = next_period(end, months)
    return end, last.replace(day=min(day, last.day))


def expected(found: Sequence[Figure], every: int, day: date) -> Expected | None:
    """When the next value should come out, from the delays of the last ones. A publication day
    that was only guessed says nothing about the next."""
    known = [f for f in found if not f.known_on_guessed][-DELAYS:]
    if every not in MONTHS or len(known) < FEWEST_DELAYS:
        return None
    delays = [(f.known_on - f.period_end).days for f in known]
    middle = median(delays)
    usual = [d for d in delays if abs(d - middle) <= ODD_DELAY] or [round(middle)]
    end = next_period(found[-1].period_end, MONTHS[every])
    first, last = (end + timedelta(d) for d in (min(usual), max(usual)))
    return Expected(end, first, last, last < day)


class CalendarInput(Given):
    country: Literal["both", "IN", "US"] = Field(
        "both", description="IN for India, US for United States, or both"
    )
    days: int = Field(30, ge=1, le=120, description="How many days ahead to look")
    least_weight: Literal[1, 2, 3] = Field(
        1, description="Leave out what weighs less: 3 shows only the heavy ones"
    )
    on: date | None = Field(
        None, description="Read the list as it was on this day. Left out, it is today"
    )


@capability(
    id="macro.release_dates", title="Economic calendar",
    does="Release days you saved, and when the next official figures should come out",
    example={"country": "IN", "days": 30}, **ABOUT,
)  # fmt: skip
def release_dates(ctx: Context, given: CalendarInput) -> Answer:
    today = local_day("IN")
    day = given.on or today
    if day > today:
        raise CannotDo(f"{say_day(day)} has not come yet", "future_day")
    end = day + timedelta(given.days)
    asked = ["IN", "US"] if given.country == "both" else [given.country]
    rows = _saved(ctx, day, end, asked, given.least_weight)
    ctx.own("your release days")
    windows, unknown = _windows(ctx, asked, day, end)
    heavy = next((r for r in rows if r["weight"] == 3), None)
    first = f"Next heavy release: {heavy['name']} on {say_day(heavy['day'])}. " if heavy else ""
    is_whole = bool(rows) and not unknown
    return Answer(
        headline=f"{first}{len(rows)} saved and {len(windows)} expected up to {say_day(end)}.",
        facts=[Fact(label="Saved by you", value=len(rows)),
               Fact(label="Expected from the pattern", value=len(windows))],
        tables=[
            Table(title="Days you saved",
                  columns=["Day", "Release", "Country", "Weight", "Expected", "Link", "Id"],
                  rows=[[r["day"], r["name"], COUNTRIES[r["country"]], WEIGHTS[r["weight"]],
                         r["forecast"], r["link"], str(r["id"])] for r in rows]),
            *([Table(title="Expected, from the past",
                     columns=["Figure", "Country", "For the time up to", "From", "To", "State"],
                     rows=windows)] if windows else []),
        ],
        notes=[
            "An empty list does not mean that nothing is due. Finbuzz has no free source with the "
            "official release days, so rate decisions, budgets and other days are only here when "
            'you save them: open the page Services, choose "Save a release day" and copy the days '
            "from the calendar of the source, such as the RBI's press release with the dates of "
            "its rate meetings.",
            "An expected window comes from the delays of the last values, or for India from the "
            "days on which the ministry usually publishes. It is not an announced day, and a "
            "weekend or a holiday moves it.",
            *([f"No window can be worked out for {', '.join(unknown)}."] if unknown else []),
        ],
        status="ok" if is_whole else "partial",
        reason_code="" if is_whole else "days_not_complete", as_of=day,
        data={"day": day, "saved": [{**r, "id": str(r["id"])} for r in rows],
              "expected": [dict(zip(("name", "country", "period", "from", "to", "state"), w,
                                    strict=True)) for w in windows]},
    )  # fmt: skip


def _windows(
    ctx: Context, countries: Sequence[str], day: date, end: date
) -> tuple[list[list], list[str]]:
    """The rows of the expected figures by their first day, and the figures without a window."""
    rows, unknown = [], []
    for country in countries:
        for line in (x for x in LINES[country] if x.every in MONTHS):
            ctx.progress(f"Reading {line.name.lower()}")
            found = points(ctx, line.series, day)
            due = expected(found, line.every, day)
            if due is None and (usual := usual_day(line.series, found, line.every)):
                if usual[1] <= end:
                    state = "usual day, not announced" if usual[1] >= day else OUT
                    rows.append([line.name, COUNTRIES[country], usual[0], usual[1], usual[1],
                                 state])  # fmt: skip
            elif due is None:
                unknown.append(f"{line.name.lower()} ({COUNTRIES[country]})")
            elif due.first <= end:
                state = OUT if due.late else "expected"
                rows.append([line.name, COUNTRIES[country], *due[:3], state])
    return sorted(rows, key=lambda r: r[3]), unknown


def _saved(ctx: Context, day: date, end: date, countries: list[str], least: int) -> list[dict]:
    """What was on the list at the end of `day`: a day typed in later was not known then."""
    until = datetime.combine(day + timedelta(1), time(), ZONES["IN"])
    with ctx.space() as conn:
        return conn.execute(
            "SELECT id, day, name, country, weight, forecast, link, made_from FROM release_dates "
            "WHERE day BETWEEN %s AND %s AND country = ANY(%s) AND weight >= %s "
            "AND at < %s AND (NOT is_gone OR gone_at >= %s) ORDER BY day, weight DESC, name",
            (day, end, countries, least, until, until),
        ).fetchall()

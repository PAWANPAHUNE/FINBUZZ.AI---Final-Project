"""Jobs that run by themselves on trading days of the Indian market.

    switch(db, user, "morning_brief", on=True)      only a person can, in the web app
    tick(db, now)                                   the worker, every half minute

Rules that hold here and in the database (migration 0012):

- Everything is off until a person switches it on, and only jobs in `JOBS` can be switched on. None
  of them changes records or asks a model.
- A job belongs to a market day, never to "24 hours later". One day has one run: a unique index
  decides, and the mark and the run are saved together, so two workers or a crash cannot double it.
- A job that speaks about its day's prices is not due before they are final, whatever time is set:
  earlier it would read the day before and use up the day.
- After the computer slept, only the newest missed day runs, once, and says that it is late. Older
  ones are marked as missed.
- A clock that ran ahead must not use up a day that has not come. A mark carries whether prices
  proved the day. When the clock goes back, unproved marks from "the future" stop counting.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import Data, DataGap
from finbuzz.data.order import CLOSES, INDIA
from finbuzz.harness import runs
from finbuzz.services.kit import Capability
from finbuzz.services.registry import get

log = logging.getLogger("finbuzz")
LOOK_SECONDS, AGAIN = 30.0, timedelta(minutes=5)
LATE = timedelta(minutes=60)
SLACK = timedelta(minutes=5)
"""A clock is set right by some seconds all the time. That is no clock that ran ahead."""
LOOK_BACK = timedelta(days=30)
WAIT_FOR_PRICES = timedelta(hours=4)
"""So long a job that speaks about its own day waits for that day's prices. Then it runs without
them, and says what is missing."""
SHOWS_THE_DAY = "NIFTY50"


@dataclass(frozen=True)
class Job:
    name: str
    title: str
    capability: str
    at: time
    needs_close: bool
    """It speaks about the prices of its own day, not of the day before."""


JOBS = {
    j.name: j
    for j in (
        Job("morning_brief", "Morning brief", "market.morning_brief", time(8, 30), False),
        Job("regime", "Daily market regime", "market.regime_daily", time(17, 30), True),
        Job("closing_review", "Closing review", "market.closing_review", time(18, 30), True),
        Job("drift", "Drift watch", "market.drift_watch", time(21, 0), True),
        Job("news", "New on your shares", "news.new", time(20, 0), False),
    )
}


class Plan(NamedTuple):
    day: date | None
    due_at: datetime | None
    is_late: bool
    missed: tuple[date, ...]


def due(day: date, at: time) -> datetime:
    return datetime.combine(day, at, INDIA)


FINAL_AT = CLOSES["IN"][0]
"""The time of day from which the prices of an Indian trading day are final."""


def _no_earlier(job: Job, at: time) -> time:
    return max(at, FINAL_AT) if job.needs_close else at


def plan(
    days: Iterable[date], at: time, now: datetime, since: datetime, taken: set[date]
) -> Plan:  # fmt: skip
    """The newest trading day whose time has come, unless it has its mark. The ones before it that
    have none were missed."""
    ready = sorted(d for d in days if since < due(d, at) <= now)
    if not ready:
        return Plan(None, None, False, ())
    last = ready[-1]
    missed = tuple(d for d in ready[:-1] if d not in taken)
    if last in taken:
        return Plan(None, None, False, missed)
    when = due(last, at)
    return Plan(last, when, now - when > LATE, missed)


# The user's side


def switch(
    db: Database, user: User, name: str, *, on: bool, at: time | None = None,
    now: datetime | None = None,
) -> None:  # fmt: skip
    """Raises KeyError for a job that does not exist. The database refuses a program."""
    job = JOBS[name]
    with db.space(user.tenant_id) as conn:
        conn.execute(
            "INSERT INTO schedules (tenant_id, name, user_id, at, is_on, since) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, name) DO UPDATE SET "
            "user_id = excluded.user_id, at = coalesce(%s, schedules.at), is_on = excluded.is_on, "
            "since = CASE WHEN schedules.is_on AND excluded.is_on THEN schedules.since "
            "ELSE excluded.since END",
            (user.tenant_id, name, user.id, at or job.at, on, now or datetime.now(UTC), at),
        )
        audit.record(conn, user, f"schedule.{'on' if on else 'off'}", name)


def listing(db: Database, user: User) -> list[dict]:
    """Every job with its switch and what happened on the last days."""
    with db.space(user.tenant_id) as conn:
        held = {r["name"]: r for r in conn.execute("SELECT name, at, is_on, since FROM schedules")}
        done = conn.execute(
            "SELECT d.name, d.day, d.status, d.is_late, d.run_id, r.status AS run_status "
            "FROM schedule_days d LEFT JOIN runs r ON r.id = d.run_id "
            "WHERE NOT d.is_void ORDER BY d.day DESC LIMIT 60"
        ).fetchall()
    return [
        {
            "name": j.name, "title": j.title, "capability": j.capability,
            "at": held[j.name]["at"] if j.name in held else j.at,
            "earliest": f"{FINAL_AT:%H:%M}" if j.needs_close else "",
            "is_on": j.name in held and held[j.name]["is_on"],
            "days": [d for d in done if d["name"] == j.name][:10],
        }
        for j in JOBS.values()
    ]  # fmt: skip


# The worker's side


@dataclass
class Seen:
    """What this program has settled already, so that it does not ask for prices all the time."""

    until: dict[tuple[UUID, str], datetime] = field(default_factory=dict)


def tick(
    db: Database, now: datetime, open_data: Callable[[Database, UUID], Data] | None = None,
    seen: Seen | None = None,
) -> list[UUID]:  # fmt: skip
    """Starts what is due. Returns the new runs. A job that fails does not stop the others."""
    if open_data is None:
        from finbuzz.data.engine import open_data
    with db.shared() as conn:
        wanted = conn.execute("SELECT * FROM auth.schedules_on()").fetchall()
    started = []
    for one in wanted:
        key = (one["tenant_id"], one["name"])
        if one["name"] not in JOBS or (seen and _settled(seen, key, now)):
            continue
        try:
            made = _one(db, one, now, open_data(db, one["tenant_id"]))
            wait = _next(one["at"], now)
        except DataGap as gap:
            log.warning("the job %s waits: %s", one["name"], gap.reason_code)
            made, wait = None, now + AGAIN
        except psycopg.OperationalError:
            raise
        except Exception:
            log.exception("the job %s could not be started", one["name"])
            made, wait = None, now + AGAIN
        if seen:
            seen.until[key] = wait
        started += [made] if made else []
    return started


def _settled(seen: Seen, key: tuple[UUID, str], now: datetime) -> bool:
    until = seen.until.get(key)
    # A clock that went back is looked at at once.
    return until is not None and until - AGAIN <= now < until


def _next(at: time, now: datetime) -> datetime:
    """The next time of day at which anything can change. Never far away: switches change too."""
    today = due(now.astimezone(INDIA).date(), at)
    return min(today if now < today else today + timedelta(1), now + AGAIN)


def _one(db: Database, one: dict, now: datetime, data: Data) -> UUID | None:
    job, today = JOBS[one["name"]], now.astimezone(INDIA).date()
    one = {**one, "at": _no_earlier(job, one["at"])}
    with db.space(one["tenant_id"]) as conn:
        _forget_the_future(conn, job.name, now)
        taken = _taken(conn, job.name, today)
    start = max(one["since"].astimezone(INDIA).date(), today - LOOK_BACK)
    if start > today:
        return None
    days = data.trading_days(start - timedelta(10), today)
    found = plan([d for d in days if d >= start], one["at"], now, one["since"], taken)
    if found.day is None and not found.missed:
        return None
    before = [d for d in days if d < (found.day or today)]
    needed = found.day if job.needs_close else (before[-1] if before else None)
    proved = needed is not None and _has_price(data, needed)
    if job.needs_close and found.day and not proved and now - found.due_at < WAIT_FOR_PRICES:
        raise DataGap("no_price_yet", f"the prices of {found.day} are not there yet")
    with db.space(one["tenant_id"]) as conn:
        if not _still_on(conn, one):
            return None
        for day in found.missed:
            _mark(conn, one, day, "missed", None, False, now, proved)
        return _start(conn, one, job, found, now, proved) if found.day else None


def _still_on(conn: psycopg.Connection, one: dict) -> bool:
    """Reading prices takes a while, and the person may have switched the job off meanwhile. The
    row stays locked until the run is saved, so that a switch comes before it or after it."""
    row = conn.execute(
        "SELECT is_on, since FROM schedules WHERE name = %s FOR SHARE", (one["name"],)
    ).fetchone()
    return bool(row) and row["is_on"] and row["since"] == one["since"]


def _taken(conn: psycopg.Connection, name: str, today: date) -> set[date]:
    rows = conn.execute(
        "SELECT day FROM schedule_days WHERE name = %s AND NOT is_void AND day >= %s",
        (name, today - LOOK_BACK - timedelta(1)),
    )
    return {r["day"] for r in rows}


def _forget_the_future(conn: psycopg.Connection, name: str, now: datetime) -> None:
    gone = conn.execute(
        "UPDATE schedule_days SET is_void = true WHERE name = %s AND NOT is_void "
        "AND NOT is_proved AND claimed_at > %s RETURNING day",
        (name, now + SLACK),
    ).fetchall()
    if gone:
        log.warning("the clock ran ahead: %s days of %s count again", len(gone), name)


def _has_price(data: Data, day: date) -> bool:
    """Did this day really happen? A clock can be wrong, a price of that day cannot exist early."""
    try:
        rows = data.bars(SHOWS_THE_DAY, day - timedelta(10), day).rows
    except DataGap:
        return False
    return bool(rows) and rows[-1].day >= day


def _mark(
    conn: psycopg.Connection, one: dict, day: date, status: str, run_id: UUID | None,
    is_late: bool, now: datetime, proved: bool,
) -> bool:  # fmt: skip
    """False when the day has a mark already, for example from another worker."""
    return conn.execute(
        "INSERT INTO schedule_days (tenant_id, name, day, status, run_id, is_late, due_at, "
        "claimed_at, is_proved) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, name, day) WHERE NOT is_void DO NOTHING RETURNING id",
        (one["tenant_id"], one["name"], day, status, run_id, is_late, due(day, one["at"]), now,
         proved),
    ).fetchone() is not None  # fmt: skip


def _start(
    conn: psycopg.Connection, one: dict, job: Job, found: Plan, now: datetime, proved: bool
) -> UUID | None:
    """The run and its mark in the caller's transaction: both are saved, or neither."""
    held = get(job.capability)
    if held is None or held.writes:
        raise RuntimeError(f"{job.capability} cannot run by itself")
    given = held.takes.model_validate({"on": found.day, "late": found.is_late})
    user = User(one["user_id"], one["tenant_id"], "", one["user_class"])
    # A savepoint, so that a run without its mark is taken back.
    with conn.transaction() as inner:
        run_id = _new_run(conn, user, held, given.model_dump(mode="json"))
        if not _mark(conn, one, found.day, "ran", run_id, found.is_late, now, proved):
            raise psycopg.Rollback(inner)
        conn.execute(f"NOTIFY {runs.CHANNEL}")
        return run_id
    return None


def _new_run(conn: psycopg.Connection, user: User, held: Capability, given: dict) -> UUID:
    """As `services.run.start`, but inside a transaction that is already open."""
    asked = {"given": given, "explain": False, "asked": "", "user_class": user.user_class,
             "slow": held.slow, "scheduled": True}  # fmt: skip
    run_id = conn.execute(
        "INSERT INTO runs (tenant_id, user_id, kind, title, privacy, input, ref) "
        "VALUES (%s, %s, 'service', %s, 'personal', %s, %s) RETURNING id",
        (user.tenant_id, user.id, held.title, Jsonb(asked), held.id),
    ).fetchone()["id"]
    audit.record(conn, user, "run.service", f"schedule:{held.id}")
    return run_id


def watch(db: Database, stop: threading.Event) -> threading.Thread:
    """Looks for due jobs beside the worker's own loop, which must not wait for prices."""

    def loop() -> None:
        seen = Seen()
        while not stop.wait(LOOK_SECONDS):
            try:
                tick(db, datetime.now(UTC), seen=seen)
            except psycopg.OperationalError:
                log.warning("the database was away; the jobs are looked at again soon")
            except Exception:
                log.exception("looking for due jobs failed")

    thread = threading.Thread(target=loop, name="schedules", daemon=True)
    thread.start()
    return thread

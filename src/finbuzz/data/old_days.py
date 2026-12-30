"""Fetches every Indian share on every day since 2016 from the old files of the exchange, once.

It is off until a person starts it, and it goes on after a stop. One file at a time, only while
nobody waits for an answer. What came of each file stays in `market.old_files`, so a day that is
here is never asked for again. A refusal ends the pass until a person starts it again.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Literal, NamedTuple
from weakref import WeakKeyDictionary

import psycopg

from finbuzz.data import power
from finbuzz.data.found import Found, Problem
from finbuzz.data.keep import FEWEST, keep
from finbuzz.data.nse_formats import refuse
from finbuzz.data.nse_packet import read
from finbuzz.data.order import over
from finbuzz.data.outside import Outside
from finbuzz.data.reading import PACKET
from finbuzz.data.registry import neighbours

SOURCE, FILE, KEPT_AS = "nse_old_days", "file", "nse_files"
"""The rows are the exchange's, as those of its daily files are. Only the switch is its own."""
What = Literal["prices", "actions"]
FIRST = date(2016, 1, 1)
"""Two years before the usual start of a test, for the averages it looks back on."""
_NSE = "https://nsearchives.nseindia.com"
OLD_FORM = f"{_NSE}/content/historical/EQUITIES/{{0:%Y}}/{{1}}/cm{{0:%d}}{{1}}{{0:%Y}}bhav.csv.zip"
NEW_FORM = f"{_NSE}/content/cm/BhavCopy_NSE_CM_0_0_0_{{0:%Y%m%d}}_F_0000.csv.zip"
LIST = f"{_NSE}/archives/equities/bhavcopy/pr/PR{{0:%d%m%y}}.zip"
NEW_FORM_SINCE = date(2024, 7, 6)
"""5 July 2024 was the last day in the old form."""
WEEKLY_UNTIL = date(2021, 12, 31)
WEEKLY, OFTEN = timedelta(7), timedelta(3)
"""How far apart two lists of corporate actions may be. In whole weeks of 2018, 2020 and 2021 one
list a week missed none of 276 ex-days. From 2022 on a list drops past days sooner and names new
ones later: one a week missed 1 of 85 in 2022 and 10 of 34 in June 2025, three a week none."""
MOST_BYTES = 80 * 1024 * 1024
TRIES, AGAIN = 3, timedelta(1)
"""For a file that cannot be read, or is not there although the index has a price that day."""
IN_A_ROW = 6
"""So many files in a row without one that can be read: no holiday is so long, so the exchange has
changed something."""
REFUSALS = ("refused", "too_many")
SECONDS = 7
"""For one file, the rest between two included. Measured on this Mac."""
LOOK_AGAIN = timedelta(minutes=5)
_LIST_NAME = re.compile(r"^bc(\d{6}|\d{8})\.csv$", re.IGNORECASE)
_quiet: WeakKeyDictionary[psycopg.Connection, datetime] = WeakKeyDictionary()


class Tried(NamedTuple):
    status: str
    tries: int
    at: datetime


# Which file is next


def run_if_due(conn: psycopg.Connection, now: datetime) -> bool:
    """Puts the next file in the queue, one at a time. Called every two seconds."""
    if stands(conn).state != "runs" or now < _quiet.get(conn, now):
        return False
    waits = conn.execute(
        "SELECT 1 FROM market.requests WHERE status IN ('queued', 'working') LIMIT 1"
    ).fetchone()
    if waits:
        return False
    wanted = _next(conn, now) if power.enough() and not _rests(conn) else None
    if wanted is None:
        _quiet[conn] = now + LOOK_AGAIN
        return False
    conn.execute(
        "INSERT INTO market.requests (source, dataset, key, start_day, daily, asked_at) "
        "VALUES (%s, %s, %s, %s, true, %s) ON CONFLICT DO NOTHING",
        (SOURCE, FILE, *wanted, now),
    )
    return True


def _rests(conn: psycopg.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM market.source_state WHERE source = ANY(%s) AND rests_until > now()",
        (neighbours(SOURCE),),
    ).fetchone()
    return row is not None


def _next(conn: psycopg.Connection, now: datetime) -> tuple[What, date] | None:
    held, traded, failed = _tried(conn), _traded(conn), _failed(conn, now)
    return next((w for w in _left(held, traded, over("IN", now))
                 if w not in failed and _due(w, held, traded, now)), None)  # fmt: skip


def _failed(conn: psycopg.Connection, now: datetime) -> set[tuple[str, date]]:
    """What went wrong lately for whatever reason. The older files do not wait for it."""
    rows = conn.execute(
        "SELECT key, start_day FROM market.requests WHERE (source, dataset, status) = "
        "(%s, %s, 'failed') AND done_at > %s", (SOURCE, FILE, now - AGAIN),
    )  # fmt: skip
    return {(r["key"], r["start_day"]) for r in rows}


def _tried(conn: psycopg.Connection) -> dict[tuple[str, date], Tried]:
    rows = conn.execute("SELECT * FROM market.old_files")
    held = {(r["what"], r["day"]): Tried(r["status"], r["tries"], r["at"]) for r in rows}
    for r in conn.execute(
        "SELECT to_date(substring(name FROM '^bc([0-9]{8})'), 'DDMMYYYY') AS day, at "
        "FROM market.files WHERE kind = %s AND status = 'read' AND name ~ '^bc[0-9]{8}'",
        (PACKET,),
    ):
        held["actions", r["day"]] = Tried("read", 1, r["at"])
    return held


def _traded(conn: psycopg.Connection) -> set[date]:
    """Days on which the index has a price, so there is a file. Also a Saturday or Diwali."""
    rows = conn.execute(
        "SELECT DISTINCT day FROM market.prices WHERE market = 'IN' AND symbol = 'NIFTY50' "
        "AND day >= %s AND replaced_at IS NULL", (FIRST,),
    )  # fmt: skip
    special = conn.execute("SELECT day FROM market.special_days WHERE market = 'IN' AND open")
    return {r["day"] for r in rows} | {r["day"] for r in special if r["day"] >= FIRST}


def _left(
    held: dict[tuple[str, date], Tried], traded: set[date], last: date
) -> Iterator[tuple[What, date]]:
    """Every file that did not come yet, the newest year first: its prices, then its lists."""
    for year in range(last.year, FIRST.year - 1, -1):
        first, end = date(year, 1, 1), min(date(year, 12, 31), last)
        days = [d for n in range((end - first).days + 1)
                if (d := end - timedelta(n)).weekday() < 5 or d in traded]  # fmt: skip
        for day in days:
            if not _here(held, "prices", day):
                yield "prices", day
        for day in _lists(held, sorted(days)):
            if not _here(held, "actions", day):
                yield "actions", day


def _here(held: dict[tuple[str, date], Tried], what: What, day: date) -> bool:
    return (tried := held.get((what, day))) is not None and tried.status == "read"


def _lists(held: dict[tuple[str, date], Tried], days: list[date]) -> list[date]:
    """The days whose list is wanted, so that no two are further apart than they may be. Newest
    first. A day without a file, or without trading, is passed over."""
    good = [d for d in days if ("prices", d) not in held or _here(held, "prices", d)]
    good = [d for d in good if (t := held.get(("actions", d))) is None or t.status == "read"]
    chosen: list[date] = []
    for n, day in enumerate(good):
        apart = WEEKLY if day <= WEEKLY_UNTIL else OFTEN
        after = good[n + 1] if n + 1 < len(good) else None
        if not chosen or after is None or after - chosen[-1] > apart:
            chosen.append(day)
    return chosen[::-1]


def _due(
    what: tuple[What, date], held: dict[tuple[str, date], Tried], traded: set[date], now: datetime
) -> bool:
    tried = held.get(what)
    if tried is None:
        return True
    if tried.status == "absent" and what[1] not in traded:
        return False
    return tried.tries < TRIES and tried.at <= now - AGAIN


# In the fetch program


def address(what: What, day: date) -> str:
    if what == "actions":
        return LIST.format(day)
    return (NEW_FORM if day >= NEW_FORM_SINCE else OLD_FORM).format(day, f"{day:%b}".upper())


def answer(conn: psycopg.Connection, web: Outside, what: str, day: date) -> int:
    """Fetches, checks and keeps one file, and writes down what came of it."""
    if what not in ("prices", "actions"):
        raise Problem("no_source", "there is no such file")
    try:
        found, reason = _read(web.get(address(what, day)).body, what, day), ""
        if what == "actions":
            found, reason = _undisputed(found)
            found = _still_true(conn, found, day)
        with conn.transaction():
            rows = keep(conn, KEPT_AS, found)
            if what == "actions":
                _note(conn, what, day, "read", rows, reason)
    except Problem as said:
        if said.code in REFUSALS:
            _stop(conn, f"The exchange refused: {said.reason}")
        elif said.code == "not_found":
            _note(conn, what, day, "absent", reason=said.reason)
        elif said.code in ("file_refused", "contradiction"):
            _note(conn, what, day, "refused", reason=said.reason)
        _look_at_the_last(conn)
        raise
    return rows


def _read(body: bytes, what: What, day: date) -> Found:
    if body.lstrip()[:1] == b"<":
        raise refuse("a page came instead of the file")
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as packed:
            name, text = _part(packed, what)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError, RuntimeError):
        raise refuse("it is no packed file, or a damaged one") from None
    _, found = read(text, name, day)
    if what == "prices":
        if (days := {p.bar.day for p in found.papers}) != {day}:
            told = ", ".join(f"{d:%d %b %Y}" for d in sorted(days)[:3]) or "no share with an ISIN"
            raise refuse(f"it should hold {day:%d %b %Y} and holds {told}")
        if len(found.papers) < FEWEST:
            raise refuse(f"it holds only {len(found.papers)} shares, so it was cut off")
        return Found(papers=found.papers)
    return Found(actions=found.actions, events=found.events)


def _part(packed: zipfile.ZipFile, what: What) -> tuple[str, str]:
    """The one table that is read. Of the packet that is the list of corporate actions."""
    parts = [i for i in packed.infolist() if i.filename.lower().endswith(".csv")
             and (what == "prices" or _LIST_NAME.match(i.filename.rsplit("/", 1)[-1]))]  # fmt: skip
    if len(parts) != 1:
        raise refuse("the table that is read from it is not in it")
    with packed.open(parts[0]) as inner:
        body = inner.read(MOST_BYTES + 1)
    if len(body) > MOST_BYTES:
        raise refuse("it is far larger than such a file is")
    return parts[0].filename.rsplit("/", 1)[-1], body.decode("utf-8-sig", errors="replace")


def _undisputed(found: Found) -> tuple[Found, str]:
    """A share that has two different splits or bonuses on one day is left out by name. The rest
    of the list is as good as before."""
    named: dict[tuple, set[float]] = {}
    for a in found.actions:
        if a.kind != "dividend":
            named.setdefault((a.symbol, a.kind, a.ex_day), set()).add(a.value)
    wrong = {key for key, values in named.items() if len(values) > 1}
    kept = [a for a in found.actions if (a.symbol, a.kind, a.ex_day) not in wrong]
    said = ", ".join(f"{s} has two different {kind} on {day:%d %b %Y}"
                     for s, kind, day in sorted(wrong))  # fmt: skip
    return found.model_copy(update={"actions": kept}), said


def _still_true(conn: psycopg.Connection, found: Found, day: date) -> Found:
    """The newest list before an ex-day counts. Here lists come newest first, so what a newer one
    says stays, and an ex-day that a newer one should name and does not was called off."""
    newer = min(
        (
            d
            for (what, d), t in _tried(conn).items()
            if what == "actions" and t.status == "read" and d > day
        ),
        default=date.max,
    )
    held = {(r["symbol"], r["kind"], r["ex_day"]) for r in conn.execute(
        "SELECT symbol, kind, ex_day FROM market.actions WHERE (source, market) = (%s, 'IN') "
        "AND replaced_at IS NULL AND ex_day >= %s", (KEPT_AS, day - timedelta(60)))}  # fmt: skip
    told = {(r["symbol"], r["day"]) for r in conn.execute(
        "SELECT symbol, day FROM market.events WHERE (source, market) = (%s, 'IN') "
        "AND day >= %s", (KEPT_AS, day - timedelta(60)))}  # fmt: skip
    actions = [a for a in found.actions if a.ex_day < newer
               and (a.symbol, a.kind, a.ex_day) not in held]  # fmt: skip
    events = [e for e in found.events if e.day < newer or (e.symbol, e.day) in told]
    return Found(actions=actions, events=[e for e in events if e.kind != "corporate_action"])


def _note(
    conn: psycopg.Connection, what: str, day: date, status: str, rows: int = 0, reason: str = ""
) -> None:
    conn.execute(
        "INSERT INTO market.old_files AS f (what, day, status, rows, reason) "
        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (what, day) DO UPDATE SET at = now(), "
        "status = excluded.status, tries = f.tries + 1, rows = excluded.rows, "
        "reason = excluded.reason WHERE f.status <> 'read' OR excluded.status = 'read'",
        (what, day, status, rows, reason[:500]),
    )


def _stop(conn: psycopg.Connection, why: str) -> None:
    conn.execute(
        "INSERT INTO market.old_stop (why) VALUES (%s) ON CONFLICT (one) DO UPDATE SET "
        "at = now(), why = excluded.why", (why[:500],),
    )  # fmt: skip


def _look_at_the_last(conn: psycopg.Connection) -> None:
    last = conn.execute(
        "SELECT status, reason FROM market.old_files WHERE tries = 1 "
        "AND at >= market.switched_since(%s) ORDER BY at DESC LIMIT %s",
        (SOURCE, IN_A_ROW),
    ).fetchall()
    if len(last) == IN_A_ROW and all(r["status"] != "read" for r in last):
        _stop(conn, f"The last {IN_A_ROW} files could not be read: {last[0]['reason']}")


# For a person


class Stands(NamedTuple):
    state: Literal["off", "runs", "stopped"]
    why: str = ""


def stands(conn: psycopg.Connection) -> Stands:
    """Started by a person, and not stopped by itself since."""
    since = conn.execute("SELECT market.switched_since(%s) AS at", (SOURCE,)).fetchone()["at"]
    if since is None:
        return Stands("off")
    stop = conn.execute("SELECT at, why FROM market.old_stop WHERE at >= %s", (since,)).fetchone()
    return Stands("stopped", stop["why"]) if stop else Stands("runs")


class Progress(NamedTuple):
    state: Literal["off", "runs", "stopped", "done"]
    why: str
    days: int
    """Days of trading that are here."""
    lists: int
    left: int
    """Files that are still to come."""
    since: date | None
    """The oldest day from which on nothing is missing."""
    missing: tuple[date, ...]
    """Days with trading whose file could not be had."""

    @property
    def hours(self) -> float:
        return self.left * SECONDS / 3600


def progress(conn: psycopg.Connection, now: datetime) -> Progress:
    held, traded, last = _tried(conn), _traded(conn), over("IN", now)
    left, missing = [], []
    for what in _left(held, traded, last):
        tried = held.get(what)
        if tried is None or (tried.tries < TRIES and (tried.status == "refused"
                                                      or what[1] in traded)):  # fmt: skip
            left.append(what)
        elif what[0] == "prices" and (tried.status == "refused" or what[1] in traded):
            missing.append(what[1])
    days = [d for (what, d), t in held.items() if what == "prices" and t.status == "read"]
    # Between two days with a price of the index, a day without one had no trading.
    known = (min(traded), max(traded)) if traded else (date.max, date.min)
    gaps = [d for what, d in left if what == "prices"
            and (d in traded or not known[0] < d < known[1])] + missing  # fmt: skip
    whole = [d for d in days if d > max(gaps, default=date.min)]
    state, why = stands(conn)
    return Progress(
        "done" if not left and days else state, why, len(days),
        sum(what == "actions" and t.status == "read" for (what, _), t in held.items()),
        len(left), min(whole, default=None), tuple(sorted(missing)),
    )  # fmt: skip


def told(held: Progress) -> str:
    """How far it is, in a few sentences for the page of the sources."""
    here = (f"{_many(held.days, 'day')} of trading and {_many(held.lists, 'list')} of corporate "
            "actions are here")  # fmt: skip
    if held.since:
        here += f"; from {held.since:%d %b %Y} on no day is missing"
    left = f"About {held.left:,} files are left"
    if held.missing:
        few = ", ".join(f"{d:%d %b %Y}" for d in held.missing[:5])
        more = f" and {len(held.missing) - 5} more" if len(held.missing) > 5 else ""
        here += f". Could not be had: {few}{more}"
    if held.state == "done":
        return f"All files are here. {here}"
    if held.state == "runs":
        return (f"It is being fetched. {here}. {left}, {_hours(held.hours)} while this computer is "
                "awake, plugged in or charged, and nobody waits for an answer")  # fmt: skip
    if held.state == "stopped":
        return f"Off until you switch it on again, because it stopped. {held.why}. {here}. {left}"
    if held.days or held.lists:
        return f"Off until you switch it on again. {here}. {left}"
    return f"Off until you switch it on. {left}, {_hours(held.hours)}"


def _many(count: int, what: str) -> str:
    return f"{count:,} {what}{'s' * (count != 1)}"


def _hours(hours: float) -> str:
    return "less than an hour" if hours < 1 else f"about {hours:.0f} hour{'s' * (hours >= 1.5)}"

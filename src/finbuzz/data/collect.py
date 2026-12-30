"""Fetches the files NSE publishes for each trading day, a few seconds apart and newest first.

Each file is saved under its own name in `var/import/nse/auto` and read like one the user saved.
What was fetched and what was not there yet is in `market.requests`, so a stopped run goes on.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from weakref import WeakKeyDictionary

import psycopg

from finbuzz.data import lists, power
from finbuzz.data.daily import day_of
from finbuzz.data.found import Problem
from finbuzz.data.order import INDIA, over
from finbuzz.data.outside import Outside
from finbuzz.data.saved_files import take_one

SOURCE, FILE = "nse_files", "file"
TODAY = "today"
"""The key of a person's question for all files of the newest day at once."""
DAYS, QUARTER, CONTRACT_DAYS = 60, 66, 10
"""Trading days that are fetched back. A move over three months needs 64 of them. A day of futures
and options is by far the largest file."""
LISTS_EVERY = timedelta(7)
AGAIN = (timedelta(hours=2), timedelta(hours=12))
"""A file that is not there is not out yet, or there was no trading. After the third time it stays
missing."""
AFTER_TROUBLE = timedelta(hours=1)
LOOK_AGAIN = timedelta(minutes=5)
KEPT = timedelta(7)
"""A fetched file is read at once; the copy stays this long, to look something up."""
ABSENT = ("not_found", "file_refused")
UNDATED = {"bulk": 0, "block": 0, "ban": 1}
"""Files under one address every day, and by how many days at least the day inside is later."""
_INSIDE = re.compile(rb"\b\d{1,2}-[A-Za-z]{3}-\d{4}\b")
_quiet: WeakKeyDictionary[psycopg.Connection, datetime] = WeakKeyDictionary()


class File(NamedTuple):
    address: str
    """With the day of trading, where the name holds one."""
    title: str
    days: int = 1


_NSE, _INDICES = "https://nsearchives.nseindia.com", "https://niftyindices.com/IndexConstituent"
FILES = {
    "cash": File(f"{_NSE}/content/cm/BhavCopy_NSE_CM_0_0_0_{{0:%Y%m%d}}_F_0000.csv.zip",
                 "Prices of every share", DAYS),
    "indices": File(f"{_NSE}/content/indices/ind_close_all_{{0:%d%m%Y}}.csv",
                    "Prices of every index", QUARTER),
    "contracts": File(f"{_NSE}/content/fo/BhavCopy_NSE_FO_0_0_0_{{0:%Y%m%d}}_F_0000.csv.zip",
                      "Futures and options", CONTRACT_DAYS),
    "packet": File(f"{_NSE}/archives/equities/bhavcopy/pr/PR{{0:%d%m%y}}.zip",
                   "Notices, board meetings, corporate actions and market values", DAYS),
    "delivery": File(f"{_NSE}/products/content/sec_bhavdata_full_{{0:%d%m%Y}}.csv",
                     "Delivery", DAYS),
    "participants": File(f"{_NSE}/content/nsccl/fao_participant_oi_{{0:%d%m%Y}}.csv",
                         "Who holds futures and options", QUARTER),
    "ban": File(f"{_NSE}/content/fo/fo_secban.csv", "Shares barred from new positions"),
    "bulk": File(f"{_NSE}/content/equities/bulk.csv", "Bulk deals"),
    "block": File(f"{_NSE}/content/equities/block.csv", "Block deals"),
    "warnings": File(f"{_NSE}/content/cm/REG1_IND{{0:%d%m%y}}.csv", "Warnings of the exchange"),
}  # fmt: skip
"""In the order of their use to a person."""
LISTS = {
    "listed": File(f"{_NSE}/content/equities/EQUITY_L.csv", "Listed shares"),
    "etfs": File(f"{_NSE}/content/equities/eq_etfseclist.csv", "Listed ETFs"),
    "changed": File(f"{_NSE}/content/equities/symbolchange.csv", "Changed symbols"),
    "nifty50": File(f"{_INDICES}/ind_nifty50list.csv", "Members of the Nifty 50"),
    "nifty500": File(f"{_INDICES}/ind_nifty500list.csv", "Members of the Nifty 500"),
    "niftyenergy": File(f"{_INDICES}/ind_niftyenergylist.csv", "Members of Nifty Energy"),
    "niftyinfra": File(f"{_INDICES}/ind_niftyinfralist.csv", "Members of Nifty Infrastructure"),
}  # fmt: skip
ALL = FILES | LISTS


def run_if_due(conn: psycopg.Connection, now: datetime) -> bool:
    """Puts the next file in the queue, one at a time. Called every two seconds."""
    if now < _quiet.get(conn, now):
        return False
    waiting = conn.execute(
        "SELECT 1 FROM market.requests WHERE status IN ('queued', 'working') "
        "AND ((source, dataset) = (%s, %s) OR NOT daily) LIMIT 1",
        (SOURCE, FILE),
    ).fetchone()
    if waiting:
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
        "SELECT 1 FROM market.source_state WHERE source = %s AND rests_until > now()", (SOURCE,)
    ).fetchone()
    return row is not None


def _next(conn: psycopg.Connection, now: datetime) -> tuple[str, date] | None:
    held = _tried(conn)
    days = _open_days(conn, day_of(now), QUARTER)
    for key, day in _wanted(days, held, now):
        if _due(held.get((key, day)), now):
            return key, day
    return None


def _wanted(days: list[date], held: dict, now: datetime) -> list[tuple[str, date]]:
    fresh = {key for (key, _), t in held.items()
             if key in LISTS and t.done and t.at > now - LISTS_EVERY}  # fmt: skip
    first = [(key, days[0]) for key in FILES]
    weekly = [(key, days[0]) for key in LISTS if key not in fresh]
    older = [(key, day) for n, day in enumerate(days[1:], 1)
             for key, file in FILES.items() if n < file.days]  # fmt: skip
    return [*first, *weekly, *older]


class _Tried(NamedTuple):
    done: bool
    absent: int
    at: datetime


def _tried(conn: psycopg.Connection) -> dict[tuple[str, date], _Tried]:
    rows = conn.execute(
        "SELECT key, start_day, bool_or(status = 'done') AS done, max(done_at) AS at, "
        "count(*) FILTER (WHERE daily AND status = 'failed' AND reason_code = ANY(%s)) AS absent "
        "FROM market.requests WHERE (source, dataset) = (%s, %s) AND done_at IS NOT NULL "
        "GROUP BY key, start_day",
        (list(ABSENT), SOURCE, FILE),
    )
    return {(r["key"], r["start_day"]): _Tried(r["done"], r["absent"], r["at"]) for r in rows}


def _due(tried: _Tried | None, now: datetime) -> bool:
    if tried is None:
        return True
    if tried.done or tried.absent > len(AGAIN):
        return False
    wait = AGAIN[tried.absent - 1] if tried.absent else AFTER_TROUBLE
    return tried.at <= now - wait


def _open_days(conn: psycopg.Connection, day: date, count: int) -> list[date]:
    """Trading days, newest first."""
    found = [lists.last_open(conn, "IN", day)]
    while len(found) < count:
        found.append(lists.last_open(conn, "IN", found[-1] - timedelta(1)))
    return found


# For a person who does not want to wait for the evening


def day_wanted(conn: psycopg.Connection, now: datetime) -> date:
    """The newest day whose trading is over, although some of its files may not be out yet."""
    return lists.last_open(conn, "IN", over("IN", now))


class Told(NamedTuple):
    title: str
    ok: bool
    reason: str
    rows: int
    at: datetime | None


def told(conn: psycopg.Connection, day: date) -> list[Told]:
    """What came of each file of a day."""
    rows = {r["key"]: r for r in conn.execute("SELECT * FROM market.files_of(%s)", (day,))}
    found = []
    for key, file in FILES.items():
        r = rows.get(key)
        ok = bool(r) and r["status"] == "done"
        why = "" if ok else r["reason"] if r else "not asked for"
        found.append(Told(file.title, ok, why, r["rows"] if r else 0, r["done_at"] if r else None))
    return found


# In the fetch program


def answer(conn: psycopg.Connection, web: Outside, folder: Path, key: str, day: date) -> int:
    """Fetches and reads one file, or all of a day. Returns how many rows were new to us."""
    return _all(conn, web, folder, day) if key == TODAY else _fetch(conn, web, folder, key, day)


def _all(conn: psycopg.Connection, web: Outside, folder: Path, day: date) -> int:
    """One question for all, so that a person who wants them keeps one helper busy and not all.
    What was too early for a person (not `daily`) does not count as a try of the evening."""
    held, rows = _tried(conn), 0
    for key in FILES:
        if (known := held.get((key, day))) and known.done:
            continue
        try:
            got, problem = _fetch(conn, web, folder, key, day), None
        except Problem as said:
            got, problem = 0, said
        rows += got
        conn.execute(
            "INSERT INTO market.requests (source, dataset, key, start_day, daily, status, rows, "
            "reason_code, reason, done_at) VALUES (%s, %s, %s, %s, false, %s, %s, %s, %s, now())",
            (SOURCE, FILE, key, day, "failed" if problem else "done", got,
             problem.code if problem else "", problem.reason[:500] if problem else ""),
        )  # fmt: skip
        if problem and problem.counts:
            raise problem
    return rows


def _fetch(conn: psycopg.Connection, web: Outside, folder: Path, key: str, day: date) -> int:
    if key not in ALL:
        raise Problem("no_source", "there is no such file")
    address = ALL[key].address.format(day)
    body = web.get(address).body
    # The exchange answers a missing file with a page now and then.
    if body.lstrip()[:1] == b"<":
        raise Problem("not_found", "a page came instead of the file")
    if key in UNDATED and _of_before(body, day + timedelta(UNDATED[key])):
        raise Problem("not_found", "the exchange still shows the file of the day before")
    path = folder / "nse" / "auto" / address.rsplit("/", 1)[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_name(f".{path.name}.part")
    half.write_bytes(body)
    half.replace(path)
    return take_one(conn, path, _holds_for(conn, day) if key in LISTS else None)


def _of_before(body: bytes, day: date) -> bool:
    """Also when it names no day at all: then nobody knows of which day it is."""
    days = [datetime.strptime(d.decode().title(), "%d-%b-%Y").date()
            for d in _INSIDE.findall(body[:100_000])]  # fmt: skip
    return max(days, default=date.min) < day


def _holds_for(conn: psycopg.Connection, day: date) -> date:
    """A list names no day. Until the next trading day begins it is that of the last one."""
    today = datetime.now(INDIA).date()
    return day if lists.last_open(conn, "IN", today) <= day else today


_OURS = re.compile(
    "|".join(re.sub(r"\\\{0:[^}]*\\\}", r"\\d{6,8}", re.escape(f.address.rsplit("/", 1)[1]))
             for f in ALL.values())
)  # fmt: skip


def clear(conn: psycopg.Connection, folder: Path, now: datetime, contract_days: int) -> int:
    """Removes copies Finbuzz fetched more than a week ago, never a file of another name or in
    another folder, and old contracts when the table is large. Returns how many files went."""
    gone = 0
    for path in (folder / "nse" / "auto").glob("*"):
        if not _OURS.fullmatch(path.name) or path.is_symlink() or not path.is_file():
            continue
        if path.stat().st_mtime < (now - KEPT).timestamp():
            path.unlink()
            gone += 1
    conn.execute("SELECT market.clear_contracts(%s)", (contract_days,))
    return gone

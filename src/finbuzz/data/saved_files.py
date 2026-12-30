"""Takes in the files the user saved by hand, and those `collect` fetched. Here they are read and
never moved, changed or deleted."""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import re
import threading
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

import psycopg

from finbuzz.core.db import storable
from finbuzz.data.found import FigureRow, Found, Problem
from finbuzz.data.keep import keep
from finbuzz.data.nse_formats import day_of, number, refuse
from finbuzz.data.nse_packet import read
from finbuzz.data.order import INDIA

MOST_BYTES = 80 * 1024 * 1024
MOST_IN_ZIP = 60
MOST_FILES = 5000
OWN_SERIES = "your own series"
TOO_LARGE = "it is far larger than such a file is"
READABLE = (".csv", ".txt", ".zip")
log = logging.getLogger("finbuzz")
_SERIES = re.compile(r"^[a-z]{2,10}\.[a-z0-9_.]{2,60}$")
_IN_NAME = re.compile(r"(\d{2})(\d{2})(20\d{2})(?!\d)")
_SHORT_NAME = re.compile(r"^(?:REG1_IND|PR)(\d{2})(\d{2})(\d{2})(?!\d)", re.IGNORECASE)
_PACKET = re.compile(r"^PR\d{6}\.zip$", re.IGNORECASE)
_USED = re.compile(r"^(an|bm|bc|mcap)\d", re.IGNORECASE)
"""Parts of the packet that say something the other files do not."""
_ONE_AT_A_TIME = threading.Lock()
"""Two readers of one file would each keep its rows."""


def take_in(conn: psycopg.Connection, folder: Path) -> int:
    """Reads each new file whole or not at all. Says of each what it was or why not. Returns how
    many rows were read."""
    return sum(rows for path in _files(folder) for rows, _ in _tables(conn, path))


def take_one(conn: psycopg.Connection, path: Path, on: date | None = None) -> int:
    """The same for one file. Raises when nothing in it can be read. `on`: the day a list without
    a date holds for; it is then read again although it has not changed since the last one."""
    told = _tables(conn, path, on)
    if told and all(problem for _, problem in told):
        raise refuse(told[0][1])
    return sum(rows for rows, _ in told)


def _tables(conn: psycopg.Connection, path: Path, on: date | None = None) -> list[tuple[int, str]]:
    """The rows that were new of each table, and why it was refused."""
    series, told = path.parent.name == "series", []
    with _ONE_AT_A_TIME:
        for name, body, problem in _open(path):
            what = name.encode(errors="replace") if body is None else body
            digest = hashlib.sha256(what).hexdigest()
            done = conn.execute(
                "SELECT 1 FROM market.files WHERE hash = %s AND status = 'read'", (digest,)
            ).fetchone()
            if done and on is None:
                told.append((0, ""))
                continue
            saved_on = on or (_written(path) if series else _saved_on(path, name))
            told.append(_one(conn, name, body, digest, problem, saved_on, series))
    return told


def _files(folder: Path) -> Iterator[Path]:
    """No link is followed: it could lead out of the folder."""
    inside = [
        p for part in ("nse", "series") for p in sorted((folder / part).rglob("*"))
        if p.suffix.lower() in READABLE and p.is_file() and not p.is_symlink()
        and p.resolve().is_relative_to(folder.resolve())
    ]  # fmt: skip
    return iter(inside[:MOST_FILES])


def _open(path: Path) -> Iterator[tuple[str, bytes | None, str]]:
    """Each table in the file, or why it cannot be read. One bad part stops no other."""
    try:
        if path.stat().st_size > MOST_BYTES:
            yield path.name, None, TOO_LARGE
            return
        if path.suffix.lower() != ".zip":
            yield path.name, path.read_bytes(), ""
            return
        packed = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        yield path.name, None, "it is damaged or may not be read"
        return
    with packed:
        parts = [
            i
            for i in packed.infolist()
            if i.filename.lower().endswith((".csv", ".txt"))
            and (not _PACKET.match(path.name) or _USED.match(Path(i.filename).name))
        ]
        if not parts:
            yield path.name, None, "there is no table in it"
        for part in parts[:MOST_IN_ZIP]:
            yield _unpacked(packed, part)


def _unpacked(packed: zipfile.ZipFile, part: zipfile.ZipInfo) -> tuple[str, bytes | None, str]:
    name = Path(part.filename).name
    try:
        with packed.open(part) as inner:
            body = inner.read(MOST_BYTES + 1)
    except Exception:  # The unpackers behind it each have their own errors.
        return name, None, "this part of the packed file is damaged or has a password"
    return (name, None, TOO_LARGE) if len(body) > MOST_BYTES else (name, body, "")


def _saved_on(path: Path, name: str) -> date:
    """The day in the file's name, or the day it was saved."""
    if match := _IN_NAME.search(name) or _SHORT_NAME.match(name):
        day, month, year = map(int, match.groups())
        try:
            return date(year if year > 99 else 2000 + year, month, day)
        except ValueError:
            pass
    return _written(path)


def _written(path: Path) -> date:
    return min(datetime.fromtimestamp(path.stat().st_mtime, INDIA).date(), date.today())


def _one(
    conn: psycopg.Connection, name: str, body: bytes | None, digest: str, problem: str,
    saved_on: date, series: bool,
) -> tuple[int, str]:  # fmt: skip
    """Whatever is wrong with a file is written down, and the next one is read."""
    kind, found, rows = "", Found(), 0
    try:
        if body is None:
            raise refuse(problem)
        text = body.decode("utf-8-sig", errors="replace")
        if "\0" in text:
            raise refuse("it holds characters that no such file has")
        if series:
            kind, found = OWN_SERIES, read_series(text, name, saved_on)
        else:
            kind, found = read(text, name, saved_on)
        with conn.transaction():
            rows = keep(conn, "you" if series else "nse_files", found)
    except Problem as said:
        problem = said.reason
    except Exception as error:
        if conn.broken or conn.closed:
            raise
        # Only the kind of error: its text may hold a row of the file.
        log.warning("a saved file could not be read (%s)", type(error).__name__)
        problem = f"a row does not have the expected form ({type(error).__name__})"
    days = _days(found)
    conn.execute(
        "INSERT INTO market.files (hash, name, kind, status, reason, first_day, last_day, "
        "rows) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (hash) DO UPDATE SET "
        "kind = excluded.kind, status = excluded.status, reason = excluded.reason, "
        "first_day = excluded.first_day, last_day = excluded.last_day, rows = excluded.rows, "
        "at = now()",
        storable((digest, name[:200], kind, "refused" if problem else "read", problem[:500],
                  min(days, default=None), max(days, default=None), rows)),
    )  # fmt: skip
    return rows, problem


def _days(found: Found) -> list[date]:
    return [
        *(r.bar.day for r in found.prices), *(r.day for r in found.contracts),
        *(r.period_end for r in found.figures), *(r.day for r in found.events),
        *(r.day for r in found.days), *(r.since for r in found.members),
        *(r.published_at.date() for r in found.news),
    ]  # fmt: skip


def read_series(text: str, name: str, saved_on: date) -> Found:
    """`in.repo_auctions.csv` with the columns date and value, and if wanted known_on and unit.
    Without known_on, all we can prove is that the values were known when the file was written."""
    series = Path(name).stem.lower()
    if not _SERIES.match(series):
        raise refuse("name it like the series, for example in.bank_credit.csv")
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k}
            for r in csv.DictReader(io.StringIO(text))]  # fmt: skip
    if not rows or not {"date", "value"} <= rows[0].keys():
        raise refuse("it needs the columns date and value")
    found = []
    for row in rows:
        day, value = day_of(row["date"]), number(row["value"])
        if value is None:
            raise refuse(f"the value of {day} is not a number")
        told = day_of(row["known_on"]) if row.get("known_on") else None
        if told and told < day:
            raise refuse(f"the value of {day} cannot be known on {told}, before that day")
        found.append(
            FigureRow(
                market="", subject=series, name=series, period="point", period_end=day,
                value=value, unit=row.get("unit", ""), known_on=told or max(day, saved_on),
                guessed=not told,
            )
        )  # fmt: skip
    return Found(figures=found)

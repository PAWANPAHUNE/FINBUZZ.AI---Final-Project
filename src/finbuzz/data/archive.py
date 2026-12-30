"""Reads the archive of old days: every Indian share on every day, as the exchange's file had it."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

import psycopg

from finbuzz.data.contracts import Bar
from finbuzz.data.papers import Changed, Line, Paper, Papers
from finbuzz.data.reading import DayFile

PAISE = 100


def days(conn: psycopg.Connection) -> list[date]:
    """Every day we hold a file of, oldest first."""
    rows = conn.execute(
        "SELECT day FROM market.old_files WHERE (what, status) = ('prices', 'read') ORDER BY day"
    )
    return [r["day"] for r in rows]


def newest(conn: psycopg.Connection) -> datetime | None:
    """When the newest file came."""
    return conn.execute(
        "SELECT max(at) AS at FROM market.old_files WHERE status = 'read'"
    ).fetchone()["at"]


def files(conn: psycopg.Connection, start: date, end: date) -> list[DayFile]:
    rows = conn.execute(
        "SELECT day, rows AS names FROM market.old_files WHERE (what, status) = ('prices', "
        "'read') AND day BETWEEN %s AND %s ORDER BY day", (start, end),
    )  # fmt: skip
    return [DayFile(**r) for r in rows]


def lines(
    conn: psycopg.Connection, symbols: Iterable[str], held: list[date]
) -> dict[str, Line]:  # fmt: skip
    """The papers of each share. One that never was in a file is left out."""
    papers = [
        Paper(r["id"], r["symbol"], r["isin"], r["kind"], r["first_day"], r["last_day"])
        for r in conn.execute("SELECT * FROM market.papers")
    ]
    changed = [Changed(**r) for r in conn.execute("SELECT old, new, day FROM market.renames")]
    known = Papers(papers, changed, held)
    made = {s: known.line(s) for s in symbols}
    return {s: line for s, line in made.items() if line.papers}


def prices(
    conn: psycopg.Connection, found: dict[str, Line], start: date, end: date
) -> dict[str, list[Bar]]:  # fmt: skip
    """The real prices of each share under all its names, oldest first."""
    whose = {p.id: s for s, line in found.items() for p in line.papers}
    rows = conn.execute(
        "SELECT paper, day, open, high, low, close, volume FROM market.old_prices "
        "WHERE paper = ANY(%s) AND day BETWEEN %s AND %s ORDER BY day",
        (list(whose), start, end),
    )
    made: dict[str, list[Bar]] = {}
    for r in rows:
        made.setdefault(whose[r["paper"]], []).append(Bar(
            day=r["day"], open=r["open"] / PAISE, high=r["high"] / PAISE, low=r["low"] / PAISE,
            close=r["close"] / PAISE, volume=r["volume"],
        ))  # fmt: skip
    return made

"""Asks the fetch program for data and waits. This side never opens a connection to a source."""

from __future__ import annotations

import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

import psycopg

from finbuzz.core.db import Database
from finbuzz.data.contracts import DataGap
from finbuzz.data.fetcher import EVER, LOOK_SECONDS, READY, WANTED
from finbuzz.data.found import Found
from finbuzz.data.registry import sources

FIRST_WAIT = 45.0
"""Seconds for one question. Each further one to the same source adds its pace."""
SLOWEST_BEAT = timedelta(seconds=30)
# The same question is not repeated right after it failed.
AFTER_FAILURE = timedelta(minutes=5)


class Want(NamedTuple):
    source: str
    dataset: str
    market: str = ""
    key: str = ""
    start: date = EVER[0]


class Reply(NamedTuple):
    ok: bool
    code: str = ""
    reason: str = ""
    at: datetime = datetime.min.replace(tzinfo=UTC)
    digest: str = ""
    found: Found | None = None
    """Only from a source whose replies may not be kept."""
    names: tuple[str, ...] = ()


class Desk:
    def __init__(self, db: Database, chosen: Iterable[str] = (), wait: float = FIRST_WAIT) -> None:
        """`chosen`: sources that are off until the user switches them on, and were."""
        self._db, self.chosen, self._wait = db, frozenset(chosen), wait

    def get(self, asked: dict[Want, datetime]) -> dict[Want, Reply]:
        """For each question, the moment since when an answer still counts. A stored answer that
        is new enough is not asked for again."""
        with self._db.shared() as conn:
            replies = {w: r for w, since in asked.items() if (r := _held(conn, w, since))}
            open_ones = [w for w in asked if w not in replies]
            states = _states(conn, {w.source for w in open_ones})
            replies |= {w: r for w in open_ones if (r := _refused(states.get(w.source)))}
            waiting = [w for w in open_ones if w not in replies]
            if waiting and not fetch_runs(conn):
                off = Reply(False, "fetch_off", "the fetch program is not running")
                return replies | dict.fromkeys(waiting, off)
        return replies | self._fetch(waiting)

    def one(self, want: Want, since: datetime) -> Reply:
        return self.get({want: since})[want]

    def _fetch(self, waiting: list[Want]) -> dict[Want, Reply]:
        if not waiting:
            return {}
        paces = [sources()[w.source].pace for w in waiting]
        until = time.monotonic() + self._wait + sum(paces) * 1.5
        replies: dict[Want, Reply] = {}
        with self._listening() as conn:
            ids = {_ask(conn, w): w for w in waiting}
            conn.execute(f"NOTIFY {WANTED}")
            while len(replies) < len(ids):
                left = {i: w.key for i, w in ids.items() if w not in replies}
                rows = conn.execute(
                    "SELECT * FROM market.answers(%s, %s)", (list(left), list(left.values()))
                ).fetchall()
                replies |= {ids[r["id"]]: _reply(r) for r in rows}
                if len(replies) == len(ids) or time.monotonic() > until:
                    break
                for _ in conn.notifies(timeout=LOOK_SECONDS, stop_after=1):
                    pass
        slow = Reply(False, "too_slow", "it did not answer in time")
        return {w: replies.get(w, slow) for w in waiting}

    @contextmanager
    def _listening(self) -> Iterator[psycopg.Connection]:
        with self._db.shared() as conn:
            conn.commit()
            conn.autocommit = True
            try:
                conn.execute(f"LISTEN {READY}")
                yield conn
            finally:
                if not conn.broken:
                    conn.execute("UNLISTEN *")
                    conn.autocommit = False


def _ask(conn: psycopg.Connection, w: Want) -> int:
    """The same question of two runs is one request."""
    return conn.execute("SELECT market.ask(%s, %s, %s, %s, %s) AS id", w).fetchone()["id"]


def _held(conn: psycopg.Connection, w: Want, since: datetime) -> Reply | None:
    row = conn.execute("SELECT * FROM market.last_answer(%s, %s, %s, %s, %s)", w).fetchone()
    if row is None:
        return None
    if row["status"] == "failed":
        # "Off" and "no key" end the moment the user changes them.
        fixed = row["reason_code"] in ("switched_off", "no_key", "resting", "error")
        new = not fixed and row["done_at"] > datetime.now(UTC) - AFTER_FAILURE
        return _reply(row) if new else None
    # A reply that may not be kept is gone after some minutes.
    gone = not sources()[w.source].stored and row["reply"] is None
    return _reply(row) if row["done_at"] >= since and not gone else None


def _reply(row: dict) -> Reply:
    found = Found.model_validate(row["reply"]) if row["reply"] else None
    return Reply(
        row["status"] == "done", row["reason_code"], row["reason"], row["done_at"], row["hash"],
        found, tuple(row["names"]),
    )  # fmt: skip


def _states(conn: psycopg.Connection, names: set[str]) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT *, coalesce(rests_until > now(), false) AS rests FROM market.source_state "
        "WHERE source = ANY(%s)",
        (sorted(names),),
    )
    return {r["source"]: r for r in rows}


def _refused(state: dict | None) -> Reply | None:
    """What is known before asking."""
    if state and state["missing"]:
        return Reply(False, "no_key", f"it needs {state['missing']} in .env")
    if state and state["rests"]:
        return Reply(False, "resting", f"it rests after a problem: {state['problem']}")
    return None


def fetch_runs(conn: psycopg.Connection) -> bool:
    beat = conn.execute("SELECT at FROM market.fetch_beat").fetchone()
    return beat is not None and beat["at"] > datetime.now(UTC) - SLOWEST_BEAT


def as_gap(what: str, failed: dict[str, Reply | str], code: str = "") -> DataGap:
    """One gap for a question that no source could answer, with what each one said."""
    said = {s: r if isinstance(r, str) else r.reason for s, r in failed.items()}
    codes = [r.code for r in failed.values() if isinstance(r, Reply)]
    text = "; ".join(f"{sources()[s].title}: {why}" for s, why in said.items())
    absent = not codes or all(c in ("not_found", "no_key", "switched_off") for c in codes)
    status = "missing" if absent else "provider_error"
    # A question that no source knows is different from sources that do not work.
    main = code or (codes[0] if codes else "missing")
    return DataGap(main, f"{what}: {text}" if text else what, status)

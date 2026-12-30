"""What a person deletes for good: a run with everything below it, and a file with what was read
from it. What was saved elsewhere stays, as the pages say."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.files import store
from finbuzz.harness.runs import ANSWERS, OPEN


class StillOpen(Exception):
    """The run, or one that it belongs to, is still at work or waiting."""

    def __init__(self) -> None:
        super().__init__("it is still at work or waiting. Stop it first")


@dataclass(frozen=True)
class Left:
    """What still holds something of a file."""

    runs: tuple[dict, ...]
    holdings: int
    """Taken into the journal, with nothing added to them since."""
    changed: int
    portfolios: tuple[str, ...] = ()
    """Saved ones whose versions hold something of it. No version is ever removed."""


def run(db: Database, user: User, run_id: UUID) -> bool:
    """False when there is no such run, or it is one that may not go, such as an exam."""
    with db.space(user.tenant_id) as conn:
        done = _runs(conn, [run_id])
        if done:
            audit.record(conn, user, "run.delete", str(run_id))
    return done > 0


def _runs(conn: psycopg.Connection, ids: list[UUID]) -> int:
    try:
        return conn.execute("SELECT auth.forget_runs(%s) AS n", (ids,)).fetchone()["n"]
    except psycopg.errors.ObjectInUse:
        raise StillOpen from None


def left_of(db: Database, user: User, file_id: UUID) -> Left:
    with db.space(user.tenant_id) as conn:
        return _left(conn, file_id)


def _left(conn: psycopg.Connection, file_id: UUID) -> Left:
    # A run names a file by its id, and what rests on it by the first part of the id.
    marks = [f"%{file_id}%", f"%file {str(file_id)[:8]}%"]
    runs = conn.execute(
        "SELECT id, title, created_at, status FROM runs r WHERE kind = ANY(%s) AND ("
        "input::text LIKE ANY(%s) OR result::text LIKE ANY(%s) OR EXISTS (SELECT FROM run_steps s "
        "WHERE s.run_id = r.id AND s.response::text LIKE ANY(%s))) ORDER BY created_at DESC",
        (list(ANSWERS), marks, marks, marks),
    ).fetchall()
    held = conn.execute(
        "SELECT count(*) AS n, count(*) FILTER (WHERE id IN (SELECT untouched_holdings(%s))) "
        "AS fresh FROM theses WHERE about ->> 'source' = %s",
        (file_id, f"file {file_id}"),
    ).fetchone()
    saved = conn.execute(
        "SELECT DISTINCT v.name FROM portfolio_versions v, files f WHERE f.id = %s "
        "AND v.made_from @> jsonb_build_array(jsonb_build_object('provider', 'you', 'dataset', "
        "'your ' || f.kind || ' file ' || left(f.id::text, 8))) ORDER BY v.name",
        (file_id,),
    ).fetchall()
    names = tuple(r["name"] for r in saved)
    return Left(tuple(runs), held["fresh"], held["n"] - held["fresh"], names)


def file(
    db: Database, user: User, file_id: UUID, *, runs: bool = False, holdings: bool = False
) -> bool:
    """All of it or nothing. False when there is no such file."""
    with db.space(user.tenant_id) as conn:
        found = _left(conn, file_id) if runs else None
        if not store.delete_in(conn, user, file_id):
            return False
        if holdings:
            gone = conn.execute("SELECT auth.forget_holdings(%s) AS n", (file_id,)).fetchone()["n"]
            audit.record(conn, user, "holdings.delete", f"{gone} from file {file_id}")
        if found and found.runs:
            if any(r["status"] in OPEN for r in found.runs):
                raise StillOpen
            _runs(conn, [r["id"] for r in found.runs])
            audit.record(conn, user, "run.delete", f"{len(found.runs)} of file {file_id}")
    return True

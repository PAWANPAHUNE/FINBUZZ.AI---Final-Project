"""Versions of your own skills. A new one waits in quarantine until you release it.

The worker can add a skill and note a test. Only the web app, for a person who is signed in, can
release, refuse or go back: the database itself refuses a program that tries.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.skills.check import warnings
from finbuzz.skills.library import fingerprint
from finbuzz.skills.package import NAME
from finbuzz.upstream import source

Origin = Literal["made", "imported", "overlay"]
MOST_BODY = 60_000


class BadSkill(ValueError):
    """This cannot be kept as a skill."""


def add(
    db: Database, tenant_id: UUID, name: str, line: str, body: str, origin: Origin,
    files: Mapping[str, str] | None = None, run_id: UUID | None = None,
) -> dict:  # fmt: skip
    """A new version, in quarantine. The same content again gives the version that is there."""
    files, line = dict(files or {}), " ".join(line.split())
    if not NAME.fullmatch(name):
        raise BadSkill("a name has small letters, digits and hyphens only")
    if (origin == "overlay") != (name in source.names()):
        raise BadSkill(
            "there is no original with this name" if origin == "overlay"
            else "an original skill has this name. Change its part for India instead"
        )  # fmt: skip
    if not line or len(line) > 300 or not body.strip() or len(body) > MOST_BODY:
        raise BadSkill(f"it needs one line and a text of at most {MOST_BODY:,} characters")
    mark = fingerprint(line, body, files)
    with db.space(tenant_id) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"skill:{tenant_id}:{name}",))
        rows = versions(conn, name)
        if old := next((r for r in rows if r["hash"] == mark and r["origin"] == origin), None):
            return old
        return conn.execute(
            "INSERT INTO skills (tenant_id, name, version, origin, line, body, files, hash, "
            "run_id, warnings) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
            (
                tenant_id, name, len(rows) + 1, origin, line, body, Jsonb(files), mark, run_id,
                Jsonb(warnings(line, body, files)),
            ),
        ).fetchone()  # fmt: skip


def versions(conn: psycopg.Connection, name: str) -> list[dict]:
    """Newest first."""
    return conn.execute(
        "SELECT s.*, u.version IS NOT NULL AS in_use FROM skills s "
        "LEFT JOIN skills_in_use u USING (tenant_id, name, version) "
        "WHERE name = %s ORDER BY version DESC",
        (name,),
    ).fetchall()


def newest(conn: psycopg.Connection) -> list[dict]:
    """Every version, without the long texts."""
    return conn.execute(
        "SELECT name, version, origin, line, state, warnings, test, s.at, hash, "
        "u.version IS NOT NULL AS in_use FROM skills s "
        "LEFT JOIN skills_in_use u USING (tenant_id, name, version) ORDER BY name, version DESC"
    ).fetchall()


def note_test(conn: psycopg.Connection, name: str, version: int, test: dict) -> None:
    conn.execute(
        "UPDATE skills SET test = %s WHERE name = %s AND version = %s",
        (Jsonb(test), name, version),
    )


# Only for a person, through the web app


def decide(
    db: Database, user: User, name: str, version: int, mark: str, release: bool
) -> bool:  # fmt: skip
    """Your yes or no to exactly the text you saw: `mark` is its fingerprint. A skill that a model
    drafted has to have been better than no skill first."""
    with db.space(user.tenant_id) as conn:
        held = next((r for r in versions(conn, name) if r["version"] == version), None)
        if release and held and held["origin"] == "made" and not _helps(held):
            raise BadSkill("a drafted skill needs a test in which it was better than no skill")
        row = conn.execute(
            "UPDATE skills SET state = %s, decided_at = now() WHERE name = %s AND version = %s "
            "AND hash = %s AND state = 'quarantine' RETURNING version",
            ("released" if release else "refused", name, version, mark),
        ).fetchone()
        if row is None:
            return False
        if release:
            _use(conn, user, name, version)
        what = "skill.release" if release else "skill.refuse"
        audit.record(conn, user, what, f"{name} {version}")
    return True


def _helps(row: dict) -> bool:
    return bool(row["test"]) and row["test"]["kept"] and row["test"]["hash"] == row["hash"]


def go_back(db: Database, user: User, name: str) -> int | None:
    """Undo: the released version before this one, or none at all. An original always stays."""
    with db.space(user.tenant_id) as conn:
        rows = versions(conn, name)
        now = next((r["version"] for r in rows if r["in_use"]), None)
        if now is None:
            return None
        older = [r["version"] for r in rows if r["state"] == "released" and r["version"] < now]
        if older:
            _use(conn, user, name, older[0])
        else:
            conn.execute("DELETE FROM skills_in_use WHERE name = %s", (name,))
        audit.record(conn, user, "skill.undo", f"{name} {now} to {older[0] if older else 'none'}")
    return older[0] if older else 0


def _use(conn: psycopg.Connection, user: User, name: str, version: int) -> None:
    conn.execute(
        "INSERT INTO skills_in_use (tenant_id, name, version) VALUES (%s, %s, %s) "
        "ON CONFLICT (tenant_id, name) DO UPDATE SET version = EXCLUDED.version, at = now()",
        (user.tenant_id, name, version),
    )

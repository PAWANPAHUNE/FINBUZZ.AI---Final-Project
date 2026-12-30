"""A person's yes to one exact action. It covers these values only, ends in time and works once."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.files import store
from finbuzz.harness.runs import CHANNEL

if TYPE_CHECKING:
    from finbuzz.core.identity import User

LIFE = timedelta(days=2)


class NotApproved(Exception):
    """There is no yes for exactly this."""


def _hash(action: str, given: dict) -> str:
    text = json.dumps([action, given], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def request(
    conn: psycopg.Connection, tenant_id: UUID, action: str, says: str, given: dict,
    run_id: UUID | None = None, life: timedelta = LIFE,
) -> UUID:  # fmt: skip
    """`says` is what the person reads before deciding, so it must name what will happen."""
    return conn.execute(
        "INSERT INTO approvals (tenant_id, run_id, action, says, given, given_hash, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, now() + %s) RETURNING id",
        (tenant_id, run_id, action, says, Jsonb(given), _hash(action, given), life),
    ).fetchone()["id"]


def decide(db: Database, user: User, approval_id: UUID, yes: bool) -> bool:
    """Called by the web app on a click. The run that waits goes on by itself."""

    with db.space(user.tenant_id) as conn:
        row = conn.execute(
            "UPDATE approvals SET status = %s, decided_at = now(), decided_by = %s "
            "WHERE id = %s AND status = 'waiting' AND expires_at > now() RETURNING run_id, action",
            ("approved" if yes else "refused", user.id, approval_id),
        ).fetchone()
        if row is None:
            return False
        audit.record(conn, user, "approve" if yes else "refuse", row["action"])
        if row["run_id"]:
            conn.execute(
                # A run that still works on other steps finds the answer when it pauses.
                "UPDATE runs SET wanted = 'answered' WHERE id = %s "
                "AND status IN ('paused', 'running') AND wanted IS DISTINCT FROM 'cancel'",
                (row["run_id"],),
            )
            conn.execute(f"NOTIFY {CHANNEL}")
    return True


def use(conn: psycopg.Connection, approval_id: UUID, action: str, given: dict) -> None:
    """Uses up the yes, in the same transaction as the action itself."""
    used = conn.execute(
        "UPDATE approvals SET status = 'used' WHERE id = %s AND status = 'approved' "
        "AND given_hash = %s AND expires_at > now() RETURNING id",
        (approval_id, _hash(action, given)),
    ).fetchone()
    if used is None:
        raise NotApproved("this exact action was not approved, or the approval is used or too old")


def state(conn: psycopg.Connection, approval_id: UUID) -> str:
    row = conn.execute(
        "SELECT CASE WHEN status IN ('waiting', 'approved') AND expires_at <= now() THEN 'expired' "
        "ELSE status END AS now FROM approvals WHERE id = %s",
        (approval_id,),
    ).fetchone()
    return row["now"] if row else "missing"


def waiting(conn: psycopg.Connection) -> list[dict]:
    """The open questions. What is sealed in one is opened: a person sees what the yes covers."""
    rows = conn.execute(
        "SELECT id, tenant_id, run_id, action, says, given, asked_at, expires_at FROM approvals "
        "WHERE status = 'waiting' AND expires_at > now() ORDER BY asked_at DESC"
    ).fetchall()
    return [r | {"given": _opened(r.pop("tenant_id"), r["given"])} for r in rows]


def _opened(tenant_id: UUID, given: dict) -> dict:
    try:
        return store.opened(tenant_id, given)
    except store.Locked as shut:
        return {"not_readable": f"Say no: {shut}"}

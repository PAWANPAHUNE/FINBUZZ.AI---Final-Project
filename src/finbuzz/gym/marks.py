"""Your mark on an answer, right or wrong. A wrong one with the right answer joins the exam."""

from __future__ import annotations

from uuid import UUID

import psycopg

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User

LISTED = 50


def unmarked(conn: psycopg.Connection) -> list[dict]:
    """Finished answers without a mark, newest first."""
    return conn.execute(
        "SELECT r.id, r.kind, r.title, r.created_at, r.result->'payload'->>'text' AS text "
        "FROM runs r LEFT JOIN answer_marks m ON (m.tenant_id, m.run_id) = (r.tenant_id, r.id) "
        "WHERE r.kind IN ('ask', 'gym') AND r.status = 'done' AND m.run_id IS NULL "
        "AND r.result->'payload'->>'text' IS NOT NULL ORDER BY r.created_at DESC LIMIT %s",
        (LISTED,),
    ).fetchall()


def of(conn: psycopg.Connection, run_id: UUID) -> dict | None:
    return conn.execute(
        "SELECT good, right_answer, at FROM answer_marks WHERE run_id = %s", (run_id,)
    ).fetchone()


def mark(db: Database, user: User, run_id: UUID, good: bool, right_answer: str = "") -> bool:
    """Only from the web app: the database refuses a mark by a program."""
    with db.space(user.tenant_id) as conn:
        done = conn.execute(
            "SELECT 1 FROM runs WHERE id = %s AND kind IN ('ask', 'gym') AND status = 'done'",
            (run_id,),
        ).fetchone()
        if done is None:
            return False
        conn.execute(
            "INSERT INTO answer_marks (tenant_id, run_id, good, right_answer) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (tenant_id, run_id) DO UPDATE "
            "SET good = EXCLUDED.good, right_answer = EXCLUDED.right_answer, at = now()",
            (user.tenant_id, run_id, good, "" if good else right_answer.strip()),
        )
        audit.record(conn, user, "answer.mark", str(run_id))
    return True

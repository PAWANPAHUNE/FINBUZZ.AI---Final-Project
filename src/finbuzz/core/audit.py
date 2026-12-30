"""Who did what. The app can add and read entries, never change or remove them."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg

if TYPE_CHECKING:
    from finbuzz.core.identity import User

RECENT = 200


def record(conn: psycopg.Connection, user: User, action: str, subject: str = "") -> None:
    """Written in the same transaction as the change it describes."""
    conn.execute(
        "INSERT INTO audit_log (tenant_id, user_id, action, subject) VALUES (%s, %s, %s, %s)",
        (user.tenant_id, user.id, action, subject),
    )


def recent(conn: psycopg.Connection) -> list[dict]:
    return conn.execute(
        "SELECT action, subject, at FROM audit_log ORDER BY id DESC LIMIT %s", (RECENT,)
    ).fetchall()

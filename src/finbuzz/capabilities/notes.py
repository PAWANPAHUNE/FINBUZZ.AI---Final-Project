"""A user's own star and note on an item."""

from __future__ import annotations

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User

MAX_NOTE = 5000
MOST_SHOWN = 20
EMPTY = {"note": "", "starred": False}


def mine(db: Database, user: User) -> dict[str, dict]:
    with db.space(user.tenant_id) as conn:
        rows = conn.execute("SELECT item_key, note, starred FROM item_notes").fetchall()
    return {r["item_key"]: {"note": r["note"], "starred": r["starred"]} for r in rows}


def before(db: Database, user: User, item_key: str) -> list[dict]:
    """Earlier texts of a note that were written over, newest first. The database keeps them."""
    with db.space(user.tenant_id) as conn:
        return conn.execute(
            "SELECT note, until FROM item_notes_before WHERE item_key = %s ORDER BY id DESC "
            "LIMIT %s",
            (item_key, MOST_SHOWN),
        ).fetchall()


def forget_before(db: Database, user: User, item_key: str) -> None:
    with db.space(user.tenant_id) as conn:
        conn.execute("DELETE FROM item_notes_before WHERE item_key = %s", (item_key,))
        audit.record(conn, user, "note.forget", item_key)


def save(db: Database, user: User, item_key: str, note: str, starred: bool) -> None:
    with db.space(user.tenant_id) as conn:
        conn.execute(
            "INSERT INTO item_notes (tenant_id, item_key, note, starred) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, item_key) DO UPDATE "
            "SET note = excluded.note, starred = excluded.starred, updated_at = now()",
            (user.tenant_id, item_key, note, starred),
        )
        audit.record(conn, user, "note.save", item_key)

"""The record of every change and lesson, and the one-step undo."""

from __future__ import annotations

from uuid import UUID

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.models import prompts

DOMAIN = "indian-company-notices"
RECENT = 30
_CHANGES = (
    "SELECT c.*, o.text AS old_text, n.text AS new_text FROM changes c "
    "JOIN prompts o ON o.name = c.prompt_name AND o.digest = c.old_digest "
    "JOIN prompts n ON n.name = c.prompt_name AND n.digest = c.new_digest "
)


def recent(db: Database, user: User) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return conn.execute(_CHANGES + "ORDER BY c.at DESC LIMIT %s", (RECENT,)).fetchall()


def lessons(db: Database, user: User) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return conn.execute("SELECT * FROM lessons ORDER BY at DESC LIMIT %s", (RECENT,)).fetchall()


def undo(db: Database, user: User, change_id: UUID) -> bool:
    """Goes back to the text from before. Only for the change that is in use now."""
    with db.space(user.tenant_id) as conn:
        row = conn.execute(
            "UPDATE changes c SET status = 'undone' FROM active_prompts a "
            "WHERE c.id = %s AND c.status = 'adopted' AND a.name = c.prompt_name "
            "AND a.digest = c.new_digest RETURNING c.prompt_name, c.old_digest",
            (change_id,),
        ).fetchone()
        if row is None:
            return False
        prompts.use(conn, user.tenant_id, row["prompt_name"], row["old_digest"])
        audit.record(conn, user, "change.undo", str(change_id))
    return True

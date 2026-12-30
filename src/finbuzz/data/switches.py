"""The founder's switches for each source, and how each source is doing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, NamedTuple, get_args

import psycopg

from finbuzz.core import audit
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data import old_days
from finbuzz.data.registry import Source, sources

Switch = Literal["ai_process", "use"]
"""ai_process: its data may go to a hosted model, against its terms and at the founder's own risk.
use: a source that is off until a person wants it."""


def fits(source: Source, switch: Switch) -> bool:
    """Is there anything to switch?"""
    if source.unused:
        return False
    if switch == "use":
        return source.ask_first
    return not source.rights.ai_process and not source.part_of


def turned_on(conn: psycopg.Connection, switch: Switch) -> set[str]:
    """Inside a user's space."""
    rows = conn.execute(
        "SELECT substr(name, length(%s) + 2) AS source FROM settings "
        "WHERE name LIKE %s AND value = 'true'::jsonb",
        (switch, f"{switch}:%"),
    )
    return {r["source"] for r in rows if r["source"] in sources()}


def turn(db: Database, user: User, name: str, switch: Switch, on: bool) -> bool:
    """False when this source has no such switch. The database refuses it to every program."""
    source = sources().get(name)
    if source is None or not fits(source, switch):
        return False
    with db.space(user.tenant_id) as conn:
        conn.execute(
            "INSERT INTO settings (tenant_id, name, value) VALUES (%s, %s, to_jsonb(%s)) "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET value = excluded.value, at = now()",
            (user.tenant_id, f"{switch}:{name}", on),
        )
        audit.record(conn, user, f"source.{switch}.{'on' if on else 'off'}", name)
    return True


class Doing(NamedTuple):
    source: Source
    state: Literal["works", "resting", "off", "not asked", "not used", "your files"]
    says: str
    last_ok: datetime | None
    checked_at: datetime | None
    check_result: str
    ai: bool
    """May its data go to a hosted model now?"""
    used: bool
    """The switch of a source that waits for one."""


def overview(db: Database, user_space: object) -> list[Doing]:
    with db.space(user_space) as conn:
        on = {switch: turned_on(conn, switch) for switch in get_args(Switch)}
        states = {r["source"]: r for r in conn.execute("SELECT * FROM market.source_state")}
        old = old_days.progress(conn, datetime.now(UTC))
    doing = {s.name: _doing(s, states.get(s.name, {}), on) for s in sources().values()}
    doing[old_days.SOURCE] = _old(doing[old_days.SOURCE], old)
    return list(doing.values())


def _old(doing: Doing, held: old_days.Progress) -> Doing:
    """The one source that is fetched once and is then done, so how far it is says more."""
    says = old_days.told(held)
    if held.state in ("off", "stopped"):
        return doing._replace(state="off", says=says, used=False)
    if doing.state == "resting":
        says = f"{doing.says}. {says}"
    return doing._replace(says=says, state="works" if held.state == "done" else doing.state)


def _doing(source: Source, row: dict, on: dict[str, set[str]]) -> Doing:
    state, says = _state(source, row, source.name in on["use"])
    return Doing(
        source, state, says, row.get("last_ok"), row.get("checked_at"), row.get("check_result", ""),
        source.rights.ai_process or source.name in on["ai_process"], source.name in on["use"],
    )  # fmt: skip


def _state(source: Source, row: dict, on: bool) -> tuple:
    rests = row.get("rests_until")
    if source.unused:
        return "not used", source.says
    if not source.open:
        return "your files", "It is read from files that you save on this computer"
    if source.ask_first and not on:
        return "off", "Off until you switch it on"
    if row.get("missing"):
        return "off", f"It needs {row['missing']} in .env"
    if rests and rests > datetime.now(UTC):
        return "resting", row["problem"]
    if row.get("last_ok"):
        return "works", row["problem"] and f"Its last problem: {row['problem']}"
    return "not asked", row.get("problem") or "Nobody asked it yet"

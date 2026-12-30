"""The versions of the saved portfolios. Rows are added, never changed.

What a version holds is encrypted with the key of the files before it reaches the database. Every
row that comes back from here has it opened in `content`, and as it stands in the table in `held`.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.files import store as files
from finbuzz.files.private import name_key
from finbuzz.services.kit import CannotDo
from finbuzz.services.saving import local_day


def _place(name: str) -> str:
    return f"portfolio:{name}"


def seal(tenant_id: UUID, name: str, content: object) -> dict:
    """For a version, a draft or a question. It opens only under this name and for this owner."""
    return files.seal(tenant_id, _place(name), content)


def unseal(tenant_id: UUID, name: str, held: dict) -> dict:
    if not held:
        return {}
    try:
        return files.unseal(tenant_id, held, _place(name))
    except files.Locked as shut:
        raise CannotDo(f"{name}: {shut}", "locked") from None


def _open(row: dict | None) -> dict | None:
    if row is None:
        return None
    content = unseal(row["tenant_id"], row["name"], row["content"])
    return row | {"held": row["content"], "content": with_rules(content, row["made_from"])}


def with_rules(content: dict, made_from: list[dict]) -> dict:
    """The sources in it with the rule that each file has now, and those that only the row knows.
    The person may have closed or opened a file since (migration 0019)."""
    # When two disagree, the one that is closed counts.
    ordered = sorted(made_from, key=lambda s: not s["rights"]["ai_process"])
    known = {(s["provider"], s["dataset"]): s for s in ordered}
    if not known:
        return content
    held = content.get("sources") or []
    told = {(s["provider"], s["dataset"]) for s in held}
    return content | {"sources": [
        *(s | {"rights": known.get((s["provider"], s["dataset"]), s)["rights"]} for s in held),
        *(s for name, s in known.items() if name not in told),
    ]}  # fmt: skip


def newest(conn: psycopg.Connection, name: str) -> dict | None:
    """The last row of this name, also when it says "deleted"."""
    return _open(conn.execute(
        "SELECT * FROM portfolio_versions WHERE name = %s ORDER BY version DESC LIMIT 1", (name,)
    ).fetchone())  # fmt: skip


def one(conn: psycopg.Connection, name: str, version: int) -> dict | None:
    return _open(conn.execute(
        "SELECT * FROM portfolio_versions WHERE name = %s AND version = %s AND kind = 'saved'",
        (name, version),
    ).fetchone())  # fmt: skip


def counted_on(row: dict) -> date:
    """The day that the holdings of a version are of. A statement without a day counts from the day
    it was saved."""
    stated = row["content"].get("as_of")
    return date.fromisoformat(stated) if stated else local_day("IN", row["at"])


def on_day(conn: psycopg.Connection, name: str, day: date) -> dict | None:
    """What was held on that day: the version with the latest count up to it. A statement that was
    added later and is older does not hide a newer one, and a correction of the same day counts."""
    rows = conn.execute(
        "SELECT * FROM portfolio_versions WHERE name = %s ORDER BY version", (name,)
    ).fetchall()
    # What was deleted up to that day was no longer held then.
    gone = [r["version"] for r in rows if _deleted_by(r, day)]
    left: list[dict] = []
    for row in map(_open, rows):
        if row["kind"] == "deleted" or row["version"] <= max(gone, default=0):
            continue
        # An old version that was brought back says that the ones after it were wrong.
        same = [n for n, old in enumerate(left) if _same(old, row)]
        left = [*(left[: same[0]] if same else left), row]
    fit = [r for r in left if counted_on(r) <= day]
    return max(fit, key=lambda r: (counted_on(r), r["version"]), default=None)


def _deleted_by(row: dict, day: date) -> bool:
    return row["kind"] == "deleted" and local_day("IN", row["at"]) <= day


def deleted_by(conn: psycopg.Connection, name: str, day: date) -> bool:
    """Whether it was deleted up to that day, so that nothing of it was held then."""
    rows = conn.execute(
        "SELECT kind, at, made_from FROM portfolio_versions WHERE name = %s AND kind = 'deleted'",
        (name,),
    ).fetchall()
    return any(_deleted_by(r, day) for r in rows)


def _same(one: dict, other: dict) -> bool:
    """The same holdings of the same day."""
    return counted_on(one) == counted_on(other) and all(
        one["content"].get(k) == other["content"].get(k) for k in ("rows", "cash")
    )


def names(conn: psycopg.Connection) -> list[str]:
    """Every name that a version was ever saved under."""
    rows = conn.execute(
        "SELECT DISTINCT ON (name) name, made_from FROM portfolio_versions ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def current(conn: psycopg.Connection) -> list[dict]:
    """The newest version of every portfolio that was not deleted."""
    rows = conn.execute(
        "SELECT * FROM (SELECT DISTINCT ON (name) * FROM portfolio_versions "
        "ORDER BY name, version DESC) newest WHERE kind = 'saved' ORDER BY name"
    ).fetchall()
    return [_open(r) for r in rows]


def listed(conn: psycopg.Connection) -> list[dict]:
    """To choose from in a form: name, version, day and accounts of each. One that cannot be opened
    is listed by its name, so that it does not seem to be gone."""
    rows = conn.execute(
        "SELECT * FROM (SELECT DISTINCT ON (name) * FROM portfolio_versions "
        "ORDER BY name, version DESC) newest WHERE kind = 'saved' ORDER BY name"
    ).fetchall()
    made = []
    for row in rows:
        try:
            held = _open(row)
        except CannotDo:
            made.append({"name": row["name"], "version": row["version"], "of": None,
                         "plan": False, "accounts": []})  # fmt: skip
            continue
        named = sorted(r["account"] for r in held["content"]["rows"] if r.get("account"))
        accounts = list({name_key(a): a for a in named}.values())
        made.append({"name": row["name"], "version": row["version"], "of": counted_on(held),
                     "plan": bool(held["content"].get("plan")), "accounts": accounts})  # fmt: skip
    return made


def history(conn: psycopg.Connection, name: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM portfolio_versions WHERE name = %s ORDER BY version DESC", (name,)
    ).fetchall()
    held = [_open(r) for r in rows]
    return [{"version": r["version"], "kind": r["kind"], "at": r["at"],
             "of": counted_on(r) if r["kind"] == "saved" else None,
             "stated": bool(r["content"].get("as_of")),
             "rows": len(r["content"].get("rows", []))} for r in held]  # fmt: skip


def by_key(conn: psycopg.Connection, key: str) -> dict | None:
    return _open(conn.execute("SELECT * FROM portfolio_versions WHERE key = %s", (key,)).fetchone())


def by_run(conn: psycopg.Connection, run_id: UUID) -> dict | None:
    """What this run saved before it stopped."""
    return _open(conn.execute(
        "SELECT * FROM portfolio_versions WHERE key LIKE %s", (f"{run_id}:%",)
    ).fetchone())  # fmt: skip


def add(
    conn: psycopg.Connection, key: str, name: str, kind: str, held: dict, approval: UUID
) -> dict:
    """`held` is what `seal` gave. The trigger sets the version and checks the yes against it."""
    return conn.execute(
        "INSERT INTO portfolio_versions (tenant_id, key, name, version, kind, content, approval_id)"
        " VALUES (current_tenant(), %s, %s, 0, %s, %s, %s) RETURNING *",
        (key, name, kind, Jsonb(held), approval),
    ).fetchone()

"""Runs: a piece of work that is saved step by step, can pause, and can be repeated."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import StringConstraints

from finbuzz.core import audit, policy
from finbuzz.core.db import Database, storable
from finbuzz.core.identity import User
from finbuzz.core.secrets import redact

MAX_QUESTION = 4000
QuestionText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION)
]
RECENT = 50
DELETED = "[deleted note]"
"""What the database puts in the place of a deleted note in old records."""
CHANNEL = "finbuzz_runs"
OPEN = ("queued", "running", "paused")
NOT_KEPT = "not_kept"
"""The code of a run whose figures were removed after a day, because of a source's terms."""
STATES = {
    "queued": "Waiting to start", "running": "Working", "paused": "Waiting", "done": "Done",
    "failed": "Failed", "cancelled": "Stopped",
}  # fmt: skip
NO_ANSWER = "No answer"
REMOVED = "No longer kept"
ANSWERS = ("ask", "service", "gym", "workflow")
"""Runs that owe an answer. One that ended without it is not "Done"."""
EXAMPLE = "Example: "
"""So begins the title of a run that Try it started. Its values are the example's, nobody's own."""
WITHHELD = "[kept back: an opinion on an investment is open to the founder only]"


class KeyUsed(Exception):
    """A program sent other values with a key that it had used already."""


@dataclass
class Once:
    """The key of one form or one request. The same key with the same values, sent again `within`
    that time, gives the first run, and `again` says so. A first run without an answer does not
    count. With other values a form starts a run of its own; `strict` refuses that."""

    key: str
    within: timedelta = timedelta(minutes=1)
    strict: bool = False
    again: bool = False

    @property
    def mark(self) -> str:
        return hashlib.sha256(self.key.encode(errors="replace")).hexdigest()


def state(run: dict) -> str:
    """How a run stands, in words. A refusal is not "Done"."""
    if run["status"] != "done" or run["kind"] not in ANSWERS or run["has_answer"]:
        return STATES[run["status"]]
    return REMOVED if run["reason_code"] == NOT_KEPT else NO_ANSWER


def _create(
    db: Database, user: User, kind: str, title: str, privacy: str, given: dict | None = None,
    ref: str = "", parent_id: UUID | None = None, once: Once | None = None,
) -> UUID:  # fmt: skip
    values = Jsonb(storable(given or {}))
    with db.space(user.tenant_id) as conn:
        title = redact(storable(title))[:MAX_QUESTION]
        if once and (first := _sent_before(conn, user, once, kind, ref, title, values)):
            once.again = True
            return first
        run_id = conn.execute(
            "INSERT INTO runs (tenant_id, user_id, kind, title, privacy, input, ref, parent_id, "
            "once) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (user.tenant_id, user.id, kind, title, privacy, values, ref, parent_id,
             once.mark if once else None),
        ).fetchone()["id"]  # fmt: skip
        audit.record(conn, user, f"run.{kind}", ref or str(run_id))
        conn.execute(f"NOTIFY {CHANNEL}")
    return run_id


def _sent_before(
    conn, user: User, once: Once, kind: str, ref: str, title: str, values: Jsonb
) -> UUID | None:
    """The question of a person stands in the title."""
    # Two presses at the same moment take turns.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 11))", (once.mark,))
    first = conn.execute(
        "SELECT id, (kind, ref, title, input) = (%s, %s, %s, %s) AS same FROM runs "
        "WHERE once = %s AND user_id = %s AND created_at > now() - %s "
        "AND status <> ALL(%s) AND (status <> 'done' OR jsonb_typeof(result -> 'payload') = "
        "'object') ORDER BY created_at DESC LIMIT 1",
        (kind, ref, title, values, once.mark, user.id, once.within, ["failed", "cancelled"]),
    ).fetchone()
    if first and not first["same"] and once.strict:
        raise KeyUsed("this key was sent before with other values. Use a new key for each request")
    return first["id"] if first and first["same"] else None


def ask(
    db: Database, user: User, question: str, depth: str = "auto", privacy: str = "personal",
    once: Once | None = None,
) -> UUID:  # fmt: skip
    """`depth` is auto or deep. Deep always goes to Claude."""
    given = {"depth": depth, "user_class": user.user_class}
    return _create(db, user, "ask", question, privacy, given, once=once)


def start(db: Database, user: User, kind: str, title: str, given: dict) -> UUID:
    """An exam or an improvement cycle: public test data only. One of each kind at a time."""
    try:
        return _create(db, user, kind, title, "public", given)
    except psycopg.errors.UniqueViolation:
        with db.space(user.tenant_id) as conn:
            return conn.execute(
                "SELECT id FROM runs WHERE kind = %s ORDER BY created_at DESC LIMIT 1", (kind,)
            ).fetchone()["id"]


def start_work(
    db: Database, user: User, kind: str, ref: str, title: str, given: dict,
    *, parent_id: UUID | None = None, once: Once | None = None,
) -> UUID:  # fmt: skip
    """A service, Gym or workflow run. Several may be open at once."""
    return _create(db, user, kind, title, "personal", given, ref, parent_id, once)


def steer(db: Database, user: User, run_id: UUID, wanted: str) -> bool:
    """Asks the worker to resume or cancel. False when the run is not in a state for that."""
    states = ("paused",) if wanted == "resume" else OPEN
    with db.space(user.tenant_id) as conn:
        changed = conn.execute(
            "UPDATE runs SET wanted = %s WHERE id = %s AND status = ANY(%s) RETURNING id",
            (wanted, run_id, list(states)),
        ).fetchone()
        if changed:
            audit.record(conn, user, f"run.{wanted}", str(run_id))
            conn.execute(f"NOTIFY {CHANNEL}")
    return changed is not None


def recent(db: Database, user: User, kinds: Sequence[str] = (), ref: str = "") -> list[dict]:
    """The newest runs, of these kinds or this one service only when some are named."""
    with db.space(user.tenant_id) as conn:
        rows = conn.execute(
            "SELECT r.id, r.kind, r.ref, r.title, r.status, r.reason, r.reason_code, r.resume_at, "
            "r.created_at, "
            "extract(epoch FROM r.finished_at - r.created_at) AS seconds, "
            "(SELECT string_agg(DISTINCT s.name, ', ') FROM run_steps s "
            " WHERE s.run_id = r.id AND s.kind = 'model') AS models, "
            "r.input ->> 'mission' AS mission, "
            "jsonb_typeof(r.result -> 'payload') = 'object' AS has_answer "
            "FROM runs r WHERE (cardinality(%s::text[]) = 0 OR r.kind = ANY(%s)) "
            "AND (%s = '' OR r.ref = %s) "
            "ORDER BY r.created_at DESC LIMIT %s",
            (list(kinds), list(kinds), ref, ref, RECENT),
        ).fetchall()
    return [{**r, "state": state(r)} for r in rows]


def read(db: Database, user: User, run_id: UUID) -> dict | None:
    with db.space(user.tenant_id) as conn:
        run = conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,)).fetchone()
        if run is None:
            return None
        del run["once"]  # The mark of the form is nobody's business.
        steps = conn.execute(
            "SELECT * FROM run_steps WHERE run_id = %s ORDER BY id", (run_id,)
        ).fetchall()
    has_answer = bool(run["result"] and run["result"].get("payload"))
    whole = {**run, "steps": steps, "has_answer": has_answer}
    whole["state"] = state(whole)
    return whole if user.user_class == "founder" else _for_others(whole)


def _for_others(run: dict) -> dict:
    """The record of a run may not show what its answer may not show."""
    if run["kind"] not in ("ask", "exam", "improve"):
        bare = [{**s, "request": {}, "response": {}} for s in run["steps"]]
        return {**run, "partial": "", "steps": bare}

    def allowed(text: str) -> bool:
        return policy.check(text, "tester", run["title"]).allowed

    steps = []
    for step in run["steps"]:
        if step["kind"] == "model" and not allowed(step["response"]["text"]):
            step = {**step, "response": {**step["response"], "text": WITHHELD}}
        said = step["request"].get("messages", ())
        kept = [
            m if m["role"] != "assistant" or allowed(m.get("content") or "")
            else {**m, "content": WITHHELD}
            for m in said
        ]  # fmt: skip
        steps.append({**step, "request": {**step["request"], "messages": kept}} if said else step)
    # What is being written now has not been checked.
    return {**run, "partial": "", "steps": steps}


def replay(run: dict) -> dict:
    """Does every part that is code again from the saved record, and compares. Asks no model."""
    from finbuzz.harness import tools
    from finbuzz.harness.ask import finish

    if (run["result"] or {}).get("reason_code", run["reason_code"]) == NOT_KEPT:
        return {"same": False, "differences": ["the terms of a source do not allow keeping it"]}
    different = []
    for step in run["steps"]:
        if step["kind"] == "tool":
            again = tools.again(tools.TOOLS, step["name"], step["request"]["arguments"],
                                step["response"])  # fmt: skip
            if again != step["response"]:
                different.append(step["key"])
    answers = [s for s in run["steps"] if s["kind"] == "model" and s["response"]["text"]]
    if run["result"] and answers:
        again = finish(run, run["steps"], answers[-1])
        if again.model_dump(mode="json", exclude={"as_of", "sources"}) != {
            k: v for k, v in run["result"].items() if k not in ("as_of", "sources")
        }:
            different.append("result")
            if any(s["kind"] == "memory" and DELETED in str(s["response"]) for s in run["steps"]):
                different.append("because a note it used was deleted since")
    return {"same": not different, "differences": different}

"""Learns from what you say about an answer.

A correction becomes a note that is found when a similar question comes, and a test case, so that
the same mistake can be looked for later.
"""

from __future__ import annotations

from uuid import UUID

import psycopg

from finbuzz.harness import numbers
from finbuzz.memory import store
from finbuzz.memory.records import Refused, Where, tokens

MOST_CUE = 2000
MOST_RIGHT = 450
"""In tokens. With its title it still fits the room that `ask` has for notes."""
_ANSWERED = """
    SELECT id, title, result -> 'payload' ->> 'text' AS answer FROM runs
    WHERE kind = 'ask' AND status = 'done' AND result -> 'payload' ->> 'text' IS NOT NULL"""


def answered(where: Where, start: str = "") -> dict:
    """A question that has an answer: by the first characters of its run, or the latest one."""
    start = start.strip().lower()
    if start and (len(start) < 6 or not set(start) <= set("0123456789abcdef-")):
        raise Refused("give at least the first 6 characters of the run's id")
    with where.db.space(where.tenant_id) as conn:
        rows = conn.execute(
            f"{_ANSWERED} AND starts_with(id::text, %s) ORDER BY created_at DESC LIMIT 2", (start,)
        ).fetchall()
    if not rows:
        raise Refused("there is no answered question to correct")
    if start and len(rows) > 1:
        raise Refused("several questions start like this. Give more of the id")
    return rows[0]


def was_wrong(where: Where, answer: dict, right: str, why: str = "") -> store.Saved:
    """Saves the right answer. Saying it again for the same question adds a version."""
    if tokens(right) > MOST_RIGHT:
        raise Refused(
            "the right answer is too long to go along with later questions. Keep it to about "
            "1,500 letters, or 650 in an Indian script"
        )
    note = store.remember(
        where, "reflective", right, origin="you", title=store.short(answer["title"]),
        cue=answer["title"][:MOST_CUE], why=why, key=f"feedback:{answer['id']}",
    )  # fmt: skip
    if not note.new:
        note = store.correct(where, note.id, text=right, why=why)
    with where.db.space(where.tenant_id) as conn:
        conn.execute("DELETE FROM own_cases WHERE memory_id = %s", (note.id,))
        conn.execute(
            "INSERT INTO own_cases (tenant_id, memory_id, run_id, question, wrong_answer, "
            "right_answer) VALUES (%s, %s, %s, %s, %s, %s)",
            (where.tenant_id, note.id, answer["id"], answer["title"], answer["answer"], right),
        )
        _mark(conn, answer["id"], helpful=False)
    return note


def was_right(where: Where, answer: dict) -> int:
    """The notes that were used for a good answer count a little more next time."""
    with where.db.space(where.tenant_id) as conn:
        return _mark(conn, answer["id"], helpful=True)


def _mark(conn: psycopg.Connection, run_id: UUID, helpful: bool) -> int:
    return conn.execute(
        "UPDATE memory_uses SET helpful = %s WHERE run_id = %s AND how = 'asked'",
        (helpful, run_id),
    ).rowcount


def cases(where: Where) -> list[dict]:
    """Your own test cases, for the exams of part 7."""
    with where.db.space(where.tenant_id) as conn:
        return conn.execute(
            "SELECT c.*, m.privacy FROM own_cases c JOIN memories m ON m.id = c.memory_id "
            "ORDER BY c.at"
        ).fetchall()


def not_judged(held: list[dict]) -> int:
    """How many of these cases code cannot judge, because the right answer holds no figure."""
    return sum(1 for case in held if repeats_the_mistake(case, "") is None)


def repeats_the_mistake(case: dict, answer: str) -> bool | None:
    """Judged by code, from the figures alone. None when the correction holds no figure."""
    right = case["right_answer"]
    if not numbers.find(right):
        return None
    missing = numbers.unproven(right, [answer])
    old = numbers.unproven(case["wrong_answer"], [right, case["question"]])
    return bool(missing) or any(not numbers.unproven(n.text, [answer]) for n in old)

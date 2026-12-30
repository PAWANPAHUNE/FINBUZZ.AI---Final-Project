"""What the Models page shows: who does which work, exams, limits left and speed."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.models import catalog
from finbuzz.models.contracts import NO_MODELS
from finbuzz.models.state import State

ALIVE_SECONDS = 15
# My starting values. A class that is slower on average is marked, not blocked.
TARGET_SECONDS = {
    "sort_extract": 30, "structured": 15, "explain": 15, "check": 20,
    "research": 300, "critical": 180, "improve": 180,
}  # fmt: skip


def overview(db: Database, user: User, has_groq_key: bool = True) -> dict:
    now = datetime.now(UTC)
    with db.space(user.tenant_id) as conn:
        exams = conn.execute(
            "SELECT DISTINCT ON (model, task_class) model, task_class, passed, scores, at, run_id "
            "FROM exam_results ORDER BY model, task_class, id DESC"
        ).fetchall()
        speed = conn.execute(
            "SELECT task_class, name AS model, count(*) AS calls, avg(ms) / 1000 AS seconds, "
            "avg(first_token_ms) / 1000 AS first_seconds, "
            "sum(input_tokens + output_tokens) AS tokens, "
            "sum(cached_tokens)::float / nullif(sum(input_tokens), 0) AS cached, "
            "sum(charged_usd) AS charged_usd, sum(list_price_usd) AS list_price_usd "
            "FROM run_steps WHERE kind = 'model' AND at > now() - interval '7 days' "
            "GROUP BY 1, 2 ORDER BY 1, 2"
        ).fetchall()
        beat = conn.execute(
            "SELECT extract(epoch FROM now() - at) AS age FROM worker_beat"
        ).fetchone()
    marks = {(e["model"], e["task_class"]): e for e in exams}
    everyone = {m.id: m for route in catalog.ROUTES.values() for m in route}
    return {
        "worker_alive": bool(beat) and beat["age"] < ALIVE_SECONDS,
        "classes": [
            {"name": name, "means": catalog.MEANS[name],
             "models": [{"id": m.id, "exam": marks.get((m.id, name))} for m in route]}
            for name, route in catalog.ROUTES.items()
        ],
        "limits": [_limit(State(db, m), m, now) | {"off": _off(m, has_groq_key)}
                   for m in everyone.values()],
        "speed": [{**s, "slow": s["seconds"] > TARGET_SECONDS[s["task_class"]]} for s in speed],
    }  # fmt: skip


def _off(model: catalog.Model, has_groq_key: bool) -> str | None:
    """Why it cannot be asked at all, whatever is left of it."""
    if os.environ.get(NO_MODELS):
        return "switched off on this computer"
    return "no key is saved" if model.provider == "groq" and not has_groq_key else None


def _limit(state: State, model: catalog.Model, now: datetime) -> dict:
    left, rests = state.requests_left(now), state.row["rests_until"]
    detail = state.row.get("detail") or {}
    return {
        "model": model.id, "provider": model.provider, "basis": model.basis,
        "requests_left": None if left is None else int(left),
        "requests_limit": state.row.get("requests_limit"),
        "plan_used": detail.get("used"), "stopped": state.blocked,
        "rests_until": rests if rests and rests > now else None,
    }  # fmt: skip

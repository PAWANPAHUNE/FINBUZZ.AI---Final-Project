"""Six real jobs for the start page of the Gym: docs/architecture/harness-view.md, Missions."""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from finbuzz.agents.profiles import all_profiles
from finbuzz.core.identity import User
from finbuzz.gym import missions
from finbuzz.gym import run as gym
from finbuzz.harness import runs
from finbuzz.services import registry
from finbuzz.services.portfolio import store
from finbuzz.web import once
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/gym/missions")
NEEDS = {
    "portfolio": ("A saved portfolio", "portfolio.save"),
    "trades": ("Finished trades in your journal", "journal.new_idea"),
}


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, str] = {}
    task: str = Field("", max_length=4_000)
    """The person wrote the words anew. The places in it are filled all the same."""


@router.get("")
def shown(user: ApiUser, db: Db) -> dict:
    with db.space(user.tenant_id) as conn:
        names = _saved_names(conn)
        there = {"portfolio": bool(names), "trades": _has_trades(conn)}
        last = _last(conn, user)
    return {"missions": [_shown(m, names, there, last) for m in missions.all_missions().values()]}


@router.post("/{mission_id}/runs", status_code=201)
def start(
    mission_id: str, wanted: Wanted, user: ApiUser, db: Db, key: once.ApiKey, reply: Response
) -> dict:
    mission = missions.all_missions().get(mission_id)
    if mission is None:
        raise HTTPException(404, "no such job")
    with db.space(user.tenant_id) as conn:
        names = _saved_names(conn)
    # A value that is not sent is the one that the box shows.
    values = {b.name: _box(b, names)["value"] for b in mission.asks_for} | wanted.values
    try:
        task, limits = missions.fill(mission, values, wanted.task.strip())
        given = {"task": task, "limits": limits, "agent": mission.role, "effort": mission.effort}
        run_id = gym.start(db, user, given, key, mission=mission.id)
    except missions.BadValue as wrong:
        raise HTTPException(422, [{"field": wrong.name, "problem": str(wrong)}]) from None
    except ValueError:
        # Every box was checked, so only the words themselves can be too long or too short.
        raise HTTPException(
            422, [{"field": "task", "problem": "the task needs 3 to 4,000 letters"}]
        ) from None
    return once.made(run_id, key, reply)


def _shown(
    mission: missions.Mission, names: list[str], there: dict[str, bool], last: dict[str, dict]
) -> dict:
    role = all_profiles()[mission.role]
    boxes = [_box(b, names) for b in mission.asks_for]
    first = {b["name"]: b["value"] for b in boxes}
    return {
        "id": mission.id, "title": missions.put(mission.title, first),
        "you_get": mission.you_get, "task": mission.task,
        "role": {"id": role.id, "name": role.name}, "effort": mission.effort,
        "limits": mission.limits, "reads": [r.model_dump() for r in mission.reads],
        "services": [_service(s.id) for s in mission.services], "asks_for": boxes,
        "needs": [{"what": NEEDS[n][0], "there": there[n], "open": NEEDS[n][1]}
                  for n in mission.needs],
        "last": last.get(mission.id),
    }  # fmt: skip


def _saved_names(conn: psycopg.Connection) -> list[str]:
    return [p["name"] for p in store.listed(conn) if not p["plan"]]


def _box(box: missions.Box, names: list[str]) -> dict:
    choices = names if box.choose == "portfolio" else []
    value = choices[0] if choices and box.value not in choices else box.value
    return {"name": box.name, "label": box.label, "value": value, "help": box.help,
            "kind": box.kind, "choices": choices}  # fmt: skip


def _service(name: str) -> dict:
    held = registry.get(name)
    return {"id": name, "title": held.title if held else "", "does": held.does if held else "",
            "there": held is not None}  # fmt: skip


def _has_trades(conn: psycopg.Connection) -> bool:
    return conn.execute(
        "SELECT EXISTS (SELECT FROM theses WHERE status = 'closed') AS there"
    ).fetchone()["there"]


def _last(conn: psycopg.Connection, user: User) -> dict[str, dict]:
    """The newest run of each job that ended with an answer. How long it worked is known only when
    its start was written down and it never had to wait."""
    rows = conn.execute(
        "SELECT DISTINCT ON (input ->> 'mission') input ->> 'mission' AS mission, id, kind, "
        "status, reason_code, finished_at, "
        "CASE WHEN started_at IS NOT NULL AND NOT EXISTS (SELECT FROM run_steps s "
        "WHERE s.run_id = runs.id AND (s.kind = 'failure' OR s.name = 'asked you')) "
        "THEN extract(epoch FROM finished_at - started_at) END AS seconds "
        "FROM runs WHERE input ? 'mission' AND user_id = %s AND status = 'done' "
        "AND jsonb_typeof(result -> 'payload') = 'object' "
        "ORDER BY input ->> 'mission', finished_at DESC",
        (user.id,),
    ).fetchall()
    return {
        r["mission"]: {"run": r["id"], "at": r["finished_at"],
                       "seconds": r["seconds"] and float(r["seconds"]),
                       "state": runs.state(r | {"has_answer": True})}
        for r in rows
    }  # fmt: skip

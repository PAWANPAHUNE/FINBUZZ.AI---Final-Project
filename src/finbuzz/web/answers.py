"""The newest saved answers of a whole page in one request, each with its age.

A page shows them at once. What is out of date says why, and is worked out again when the page
wants it; the old answer stays until the new one is there.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import NamedTuple
from uuid import UUID

import psycopg
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import runs
from finbuzz.services import registry
from finbuzz.services import run as service_run
from finbuzz.services.saving import local_day
from finbuzz.web import fresh
from finbuzz.web.after import GYM
from finbuzz.web.problems import problems
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/answers")
MOST = 40
LOOKED_AT = 60
DATED = ("on", "late")
"""What a schedule adds by itself."""
ONLY_YOU = "only_you"
"""The last renewal came to a part that asks a model."""
NOT_AGAIN = timedelta(minutes=10)
"""So long nothing is started by itself again after a try that brought no answer."""
NEXT_DAY = timedelta(hours=2)
"""A source may be late with the prices of a day. Then it is asked again, but not every minute."""
GONE = {"no_portfolio", "empty"}
"""Nothing is saved any more. That is the newest truth and no failed try: an older answer about what
was taken away must not stand in its place."""


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: str
    given: dict = {}
    any_values: bool = False
    """The newest answer of this service, whatever was typed for it."""
    renew: bool = False
    """Work it out again when it is out of date."""


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asks: list[Ask] = Field(max_length=MOST)


@router.post("")
def answers(page: Page, user: ApiUser, db: Db) -> dict:
    """In the order they were asked for."""
    looked = [_find(db, user, ask) for ask in page.asks]
    now = fresh.look(db, user) if any(f.run for f in looked) else None
    return {"answers": [_shown(db, user, ask, one, now)
                        for ask, one in zip(page.asks, looked, strict=True)]}  # fmt: skip


class Found(NamedTuple):
    about: dict
    given: dict = {}
    """What a renewed answer is asked with."""
    run: dict | None = None
    """The run whose answer is shown."""
    newest: dict | None = None
    """The last run with these values, whatever came of it."""


def _find(db: Database, user: User, ask: Ask) -> Found:
    held = registry.get(ask.capability)
    if held is None or held.writes:
        return Found({"state": "writes" if held else "missing"})
    try:
        given = {} if ask.any_values else held.takes.model_validate(ask.given).model_dump(
            mode="json")  # fmt: skip
    except ValidationError as error:
        return Found({"state": "wrong", "problems": problems(error, held)})
    with db.space(user.tenant_id) as conn:
        rows = [r for r in _runs(conn, held.id)
                if ask.any_values or _fits(r, given, ask.given)]  # fmt: skip
    answered = next((r for r in rows if r["has_answer"]), None)
    ended = next((r for r in rows if r["status"] in ("done", "failed")), None)
    if ended and ended["code"] in GONE:
        answered = None
    chosen = answered or ended
    run = runs.read(db, user, chosen["id"]) if chosen else None
    if ask.any_values and chosen:
        given = {k: v for k, v in chosen["given"].items() if k not in DATED}
    else:
        given = ask.given
    state = "there" if answered else "no_answer" if ended else "none"
    return Found({"state": state}, given, run, rows[0] if rows else None)


def _runs(conn: psycopg.Connection, ref: str) -> list[dict]:
    """The newest first. The server names a run of an example itself: its values are not yours."""
    return conn.execute(
        "SELECT id, status, reason, result ->> 'reason_code' AS code, created_at, finished_at, "
        "coalesce(input -> 'given', '{}') AS given, "
        "coalesce(jsonb_typeof(result -> 'payload') = 'object', false) AS has_answer "
        "FROM runs WHERE kind = 'service' AND ref = %s AND starts_with(title, %s) IS FALSE "
        "ORDER BY created_at DESC LIMIT %s",
        (ref, runs.EXAMPLE, LOOKED_AT),
    ).fetchall()


def _fits(run: dict, given: dict, typed: dict) -> bool:
    """An answer to anything else than what is asked here must never stand in its place. A
    schedule names the day it ran, so that is today's answer of then."""
    then, own_day = run["given"], local_day("IN", run["created_at"]).isoformat()
    for name in {*then, *given}:
        if name in typed or name not in DATED:
            if then.get(name) != given.get(name):
                return False
        elif name == "on" and then.get(name) not in (None, own_day):
            return False
    return True


def _shown(db: Database, user: User, ask: Ask, found: Found, now: fresh.Now | None) -> dict:
    run, newest = found.run, found.newest
    made: dict = {"capability": ask.capability, "run": None, "day": None, "made_at": None,
                  "outdated": None, "renewing": None, "last_try": None, **found.about}  # fmt: skip
    if newest and newest["status"] in runs.OPEN:
        made["renewing"] = newest["id"]
    if run is None or now is None:
        return made
    if newest and not made["renewing"] and newest["id"] != run["id"]:
        made["last_try"] = {"run": newest["id"], "at": newest["finished_at"],
                            "why": newest["reason"]}  # fmt: skip
    old = fresh.outdated(run, now, day_typed="on" in ask.given)
    # A page of twelve needs none of the steps.
    made |= {"run": {**run, "steps": []}, "outdated": old, "made_at": run["finished_at"],
             "day": (run["result"] or {}).get("as_of")}  # fmt: skip
    if ask.renew and old and not made["renewing"] and _may_start(run, newest, old["code"]):
        made["renewing"] = _start(db, user, run, found.given)
    return made


def _may_start(run: dict, newest: dict | None, code: str) -> bool:
    """Never what a model had a part in: only a person starts that. And not at once again what
    has just been tried."""
    if any(s["kind"] == "model" for s in run["steps"]) or (run["input"] or {}).get("explain"):
        return False
    if run["ref"] == GYM or newest and newest["code"] == ONLY_YOU:
        return False
    tried = newest["finished_at"] if newest else None
    if tried is None or (code != "new_day" and newest and newest["id"] == run["id"]):
        return True
    return datetime.now(UTC) - tried > (NEXT_DAY if code == "new_day" else NOT_AGAIN)


def _start(db: Database, user: User, run: dict, given: dict) -> UUID | None:
    key = runs.Once(f"renew:{run['id']}", within=NOT_AGAIN)
    try:
        return service_run.start(db, user, run["ref"], given, once=key, by_itself=True)
    except (service_run.NotAllowed, ValidationError):
        return None

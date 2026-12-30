"""The same data as the pages, as JSON."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from finbuzz.capabilities import catalogue, notes
from finbuzz.core import audit
from finbuzz.evals.overview import overview
from finbuzz.harness import forget, runs
from finbuzz.improve import changes
from finbuzz.services import run as service_run
from finbuzz.services.registry import all_capabilities, by_service, get
from finbuzz.web import attach, fresh, once
from finbuzz.web.forms import describe
from finbuzz.web.problems import problems
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api")


@router.get("/items")
def items(
    user: ApiUser,
    db: Db,
    q: str = "",
    inventory: str = "",
    service: str = "",
    part: Annotated[int | None, Query(ge=1, le=13)] = None,
) -> dict:
    own = notes.mine(db, user)
    found = catalogue.search(q, inventory, service, part)
    return {"items": [{**i.model_dump(), "mine": own.get(i.key, notes.EMPTY)} for i in found]}


@router.get("/items/{key}")
def item(key: str, user: ApiUser, db: Db) -> dict:
    found = catalogue.items().get(key)
    if found is None:
        raise HTTPException(404, "no such item")
    return {**found.model_dump(), "mine": notes.mine(db, user).get(key, notes.EMPTY)}


@router.get("/activity")
def activity(user: ApiUser, db: Db) -> dict:
    with db.space(user.tenant_id) as conn:
        return {"events": audit.recent(conn)}


class Question(BaseModel):
    question: runs.QuestionText
    deep: bool = False
    plain: bool = False
    """Only explain or calculate. Nothing is looked up."""
    files: list[UUID] = []


@router.post("/runs", status_code=201)
def ask(asked: Question, user: ApiUser, db: Db, key: once.ApiKey, reply: Response) -> dict:
    if asked.plain and not asked.files:
        depth = "deep" if asked.deep else "auto"
        return once.made(runs.ask(db, user, asked.question, depth, once=key), key, reply)
    try:
        given = {**attach.as_task(asked.question, asked.deep), "files": asked.files}
        return once.made(attach.start_for_api(db, user, given, key), key, reply)
    except attach.NotTaken as no:
        raise HTTPException(422, no.problems) from None
    except ValidationError as error:
        raise HTTPException(422, attach.said(error)) from None


@router.get("/services")
def services(user: ApiUser) -> Response:
    return Response(_every(tuple(map(id, all_capabilities().values()))), media_type=JSON)


JSON = "application/json"


@lru_cache(maxsize=1)
def _every(there: tuple[int, ...]) -> str:
    """The list of all services, written once: it is the same for everybody, every page waits for
    it, and describing each of its forms takes a quarter of a second."""
    return json.dumps({
        "services": [
            {"name": name, "capabilities": [describe(c) for c in held]}
            for name, held in by_service().items()
        ]
    }, default=jsonable_encoder, ensure_ascii=False)  # fmt: skip


@router.get("/capabilities/{capability_id}")
def capability(capability_id: str, user: ApiUser) -> dict:
    held = get(capability_id)
    if held is None:
        raise HTTPException(404, "no such capability")
    return describe(held)


class Wanted(BaseModel):
    given: dict = {}
    explain: bool = False
    question: Annotated[str, Field(max_length=runs.MAX_QUESTION)] = ""


@router.post("/capabilities/{capability_id}/runs", status_code=201)
def start_capability(
    capability_id: str, wanted: Wanted, user: ApiUser, db: Db, key: once.ApiKey, reply: Response
) -> dict:
    try:
        made = service_run.start(
            db, user, capability_id, wanted.given, explain=wanted.explain, question=wanted.question,
            once=key,
        )  # fmt: skip
    except KeyError:
        raise HTTPException(404, "no such capability") from None
    except service_run.NotAllowed as stop:
        raise HTTPException(403, str(stop)) from None
    except ValidationError as error:
        raise HTTPException(422, problems(error, get(capability_id))) from None
    return once.made(made, key, reply)


@router.get("/runs")
def recent_runs(
    user: ApiUser, db: Db, kind: Annotated[list[str] | None, Query()] = None,
    ref: Annotated[str, Query(max_length=100)] = "",
) -> dict:  # fmt: skip
    """`kind`: only these, such as the work of agents, which the many services would push out.
    `ref`: one service only, for the page that shows its newest answer."""
    return {"runs": runs.recent(db, user, kind or (), ref)}


@router.get("/runs/{run_id}")
def run(run_id: UUID, user: ApiUser, db: Db) -> dict:
    found = fresh.read(db, user, run_id)
    if found is None:
        raise HTTPException(404, "no such run")
    return found


@router.delete("/runs/{run_id}")
def delete_run(run_id: UUID, user: ApiUser, db: Db) -> dict:
    """The run, every step and the files it made. The journal, limits and notes stay."""
    try:
        done = forget.run(db, user, run_id)
    except forget.StillOpen as why:
        raise HTTPException(409, str(why)) from None
    if not done:
        raise HTTPException(404, "no such run, or one that stays")
    return {"deleted": run_id}


@router.post("/runs/{run_id}/{wanted}")
def steer(run_id: UUID, wanted: Literal["resume", "cancel"], user: ApiUser, db: Db) -> dict:
    if not runs.steer(db, user, run_id, wanted):
        raise HTTPException(409, f"this run cannot {wanted} now")
    return {"asked": wanted}


@router.get("/models")
def models(request: Request, user: ApiUser, db: Db) -> dict:
    return overview(db, user, request.app.state.has_groq_key)


@router.get("/improve")
def improve(user: ApiUser, db: Db) -> dict:
    return {"changes": changes.recent(db, user), "lessons": changes.lessons(db, user)}

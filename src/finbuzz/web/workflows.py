"""Pages to see and start workflows, and for the questions they wait on."""

from __future__ import annotations

from contextlib import suppress
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from finbuzz.files import store
from finbuzz.harness import approvals
from finbuzz.services.registry import get
from finbuzz.services.risk.known import known
from finbuzz.web import forms, once
from finbuzz.web.render import page
from finbuzz.web.session import ApiUser, Db, PageUser
from finbuzz.workflows import engine
from finbuzz.workflows.library import ready
from finbuzz.workflows.spec import BadWorkflow, Workflow

router = APIRouter()
STATES = {
    "queued": "Waiting to start", "running": "Working", "paused": "Waiting", "done": "Done",
    "failed": "Failed", "cancelled": "Stopped",
}  # fmt: skip
MOST_RUNS = 30
OWN_PAGE = r"^/(?:approvals|(?:runs|gym)/[0-9a-f-]{36})$"


@router.get("/workflows")
def workflows_page(request: Request, user: PageUser, db: Db) -> Response:
    asked: dict[UUID, list[dict]] = {}
    for question in _waiting(db, user):
        asked.setdefault(question["run_id"], []).append(question)
    held = [(w, w.check()) for w in ready().values()]
    return page(
        request, "workflows.html", user=user, workflows=held, runs=_runs(db, user), asked=asked
    )  # fmt: skip


def _runs(db: Db, user) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        rows = conn.execute(
            "SELECT id, title, status, reason, progress, created_at, "
            "jsonb_typeof(result -> 'payload') = 'object' AS has_answer, "
            "result -> 'payload' -> 'left_out' AS left_out "
            "FROM runs WHERE kind = 'workflow' ORDER BY created_at DESC LIMIT %s", (MOST_RUNS,)
        ).fetchall()  # fmt: skip
    return [r | {"state": _state(r)} for r in rows]


def _state(run: dict) -> str:
    """A run that gave nothing is not "Done", and one that left steps out says so."""
    if run["status"] != "done":
        return STATES[run["status"]]
    if not run["has_answer"]:
        return "Not done"
    return "Done in part" if run["left_out"] else "Done"


def _form(held: Workflow) -> SimpleNamespace:
    """The inputs in the shape that the forms of the services are made from. No example goes into
    a box: it stands beside the form."""
    schema = {"type": "object", "properties": held.inputs, "required": held.required}
    writes = any((c := get(s.uses)) and c.writes for s in held.steps)
    takes = SimpleNamespace(model_json_schema=lambda: schema)
    return SimpleNamespace(id=held.id, takes=takes, example={}, writes=writes)


def _steps(held: Workflow) -> list[dict]:
    """What it does, in words, and where a person is asked."""
    known = {s.id: s for s in held.steps}
    made = []
    for step in (known[name] for name in held.order()):
        uses = get(step.uses)
        made.append({
            "title": uses.title if uses else "Your decision", "does": uses.does if uses else "",
            "asks": step.uses == "approve" or bool(uses and uses.writes),
            "sometimes": step.when is not None,
        })  # fmt: skip
    return made


def _show(
    request: Request, user, held: Workflow, status: int = 200, sent: dict | None = None,
    **more: object,
) -> Response:  # fmt: skip
    fields = forms.fields(_form(held), known(request.app.state.db, user.tenant_id))
    fields = fields if sent is None else forms.again(fields, sent)
    values = {"problems": [], **more}
    if any(f["widget"] == "file" for f in fields):
        values["files"] = store.recent(request.app.state.db, user.tenant_id)
    return page(
        request, "workflow.html", status, user=user, held=held, fields=fields,
        steps=_steps(held), wrong=held.check(),
        private=any((c := get(s.uses)) and c.private for s in held.steps),
        example={n: forms.as_words(v) for n, v in held.example.items()}, **values,
    )  # fmt: skip


def _find(workflow_id: str) -> Workflow:
    held = ready().get(workflow_id)
    if held is None:
        raise HTTPException(404, "no such workflow")
    return held


@router.get("/workflows/{workflow_id}")
def workflow_page(request: Request, workflow_id: str, user: PageUser) -> Response:
    return _show(request, user, _find(workflow_id))


@router.post("/workflows/{workflow_id}")
async def start_page(request: Request, workflow_id: str, user: PageUser, db: Db) -> Response:
    held = _find(workflow_id)
    form = await request.form()
    # A browser sends the end of a line as two signs.
    sent = {k: v.replace("\r\n", "\n") for k, v in form.items() if isinstance(v, str)}
    press = once.of_form(sent)
    try:
        given = _numbers(held, forms.read(_form(held), sent))
        if missing := [n for n in held.required if n not in given]:
            raise BadWorkflow(f"{', '.join(missing)}: this is needed")
        run_id = await run_in_threadpool(engine.start, db, user, held, given, once=press)
    except (BadWorkflow, ValueError) as error:
        return _show(request, user, held, 422, sent, problems=[str(error)])
    return once.to_run(run_id, press)


def _numbers(held: Workflow, given: dict) -> dict:
    """A browser sends every value as text. What is no number stays and is refused by name."""
    return {name: _typed(held.inputs[name], value) for name, value in given.items()}


def _typed(kind: dict, value: object) -> object:
    if isinstance(value, list):
        return [_typed(kind.get("items", {}), v) for v in value]
    if isinstance(value, dict):
        return {k: _typed(kind.get("properties", {}).get(k, {}), v) for k, v in value.items()}
    if kind.get("type") in ("number", "integer") and isinstance(value, str):
        with suppress(ValueError):
            return int(value) if kind["type"] == "integer" else float(value.replace(",", ""))
    return value


def _waiting(db: Db, user) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return approvals.waiting(conn)


@router.get("/approvals")
def approvals_page(request: Request, user: PageUser, db: Db) -> Response:
    return page(request, "approvals.html", user=user, waiting=_waiting(db, user))


@router.post("/approvals/{approval_id}")
def decide(
    approval_id: UUID, user: PageUser, db: Db, answer: Annotated[Literal["yes", "no"], Form()],
    back: Annotated[str, Form(pattern=OWN_PAGE)] = "/approvals",
) -> Response:  # fmt: skip
    """`back`: the page of the run that asked. You see there what comes of it."""
    if not approvals.decide(db, user, approval_id, answer == "yes"):
        raise HTTPException(409, "this question was already answered or is too old")
    return RedirectResponse(back, 303)


@router.get("/api/approvals")
def waiting(user: ApiUser, db: Db) -> dict:
    return {"waiting": _waiting(db, user)}


class Decision(BaseModel):
    yes: bool


@router.post("/api/approvals/{approval_id}")
def decide_api(approval_id: UUID, wanted: Decision, user: ApiUser, db: Db) -> dict:
    if not approvals.decide(db, user, approval_id, wanted.yes):
        raise HTTPException(409, "this question was already answered or is too old")
    return {"ok": True}


@router.get("/api/workflows")
def workflows(user: ApiUser) -> dict:
    return {"workflows": [w.model_dump(mode="json", by_alias=True) for w in ready().values()]}


class Wanted(BaseModel):
    given: dict = {}


@router.post("/api/workflows/{workflow_id}/runs", status_code=201)
def start(
    workflow_id: str, wanted: Wanted, user: ApiUser, db: Db, key: once.ApiKey, reply: Response
) -> dict:
    held = _find(workflow_id)
    try:
        return once.made(engine.start(db, user, held, wanted.given, once=key), key, reply)
    except (BadWorkflow, ValueError) as error:
        raise HTTPException(422, str(error)) from None

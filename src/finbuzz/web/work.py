"""Pages for asking, watching a run, the models and the improvement engine."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import TypeAdapter, ValidationError

from finbuzz.evals.overview import overview
from finbuzz.files.kinds import Refused
from finbuzz.harness import approvals, extract, forget, labels, runs
from finbuzz.harness.runs import state
from finbuzz.improve import changes
from finbuzz.models import catalog
from finbuzz.services.registry import get as capability
from finbuzz.web import attach, files, leads, once
from finbuzz.web.entered import entered
from finbuzz.web.render import page
from finbuzz.web.session import Db, PageUser

router = APIRouter()
_QUESTION = TypeAdapter(runs.QuestionText)
Examined = Literal["all", "sort_extract", "structured", "explain", "check"]


def _go(run_id: UUID) -> Response:
    return RedirectResponse(f"/runs/{run_id}", 303)


@router.get("/ask")
def ask_page(request: Request, user: PageUser, db: Db) -> Response:
    return _ask_page(request, user, db)


def _ask_page(request: Request, user, db, status: int = 200, **more: object) -> Response:
    return page(
        request, "ask.html", status, user=user, runs=runs.recent(db, user), state=state,
        longest=runs.MAX_QUESTION, my_files=attach.recent(db, user),
        **{"typed": {}, "problems": [], **more},
    )  # fmt: skip


@router.post("/ask")
async def ask(request: Request, user: PageUser, db: Db) -> Response:
    try:
        form = await files.any_form(request)
    except Refused as problem:
        return _ask_page(request, user, db, 422, problems=[str(problem)])
    chosen, key = form.getlist("files"), once.of_form(form)
    deep, plain = (form.get(tick) in ("on", "true") for tick in ("deep", "plain"))
    typed = {
        "question": str(form.get("question") or ""), "deep": deep, "plain": plain, "files": chosen,
    }  # fmt: skip
    try:
        question = _QUESTION.validate_python(typed["question"])
        if plain and not any(chosen) and files.uploaded(form) is None:
            made = runs.ask(db, user, question, "deep" if deep else "auto", once=key)
            return once.to_run(made, key)
        made = await attach.start(db, user, form, attach.as_task(question, deep), key)
        return once.to_run(made, key, "gym")
    except ValidationError as error:
        problems = attach.said(error)
    except attach.NotTaken as no:
        problems = no.problems
    return _ask_page(request, user, db, 422, typed=typed, problems=problems)


@router.get("/runs/{run_id}")
def run_page(
    request: Request, run_id: UUID, user: PageUser, db: Db, replay: bool = False,
    twice: bool = False,
) -> Response:  # fmt: skip
    run = runs.read(db, user, run_id)
    if run is None:
        raise HTTPException(404, "no such run")
    calls = [s for s in run["steps"] if s["kind"] == "model"]
    with db.space(user.tenant_id) as conn:
        asked = [a for a in approvals.waiting(conn) if a["run_id"] == run_id]
    kept_back = any(s["response"].get("text") == runs.WITHHELD for s in run["steps"])
    can_replay = run["kind"] == "ask" and run["status"] == "done" and not kept_back
    return page(
        request, "run.html", user=user, run=run, state=state, calls=calls, asked=asked,
        is_open=run["status"] in runs.OPEN, means=catalog.MEANS,
        sums=[s for s in run["steps"] if s["kind"] == "tool" and s["name"] == "calculate"],
        tokens=sum(s["input_tokens"] + s["output_tokens"] for s in calls),
        charged=sum(s["charged_usd"] for s in calls),
        list_price=sum(s["list_price_usd"] for s in calls),
        held=capability(run["ref"]), entered=_entered(run), after=leads.after(run),
        can_replay=can_replay, other_language=_in_another_language(run),
        not_read=labels.NOT_READ, twice=once.TWICE if twice else "",
        replayed=runs.replay(run) if replay and can_replay else None,
    )  # fmt: skip


def _entered(run: dict) -> list[dict]:
    if run["kind"] != "service":
        return []
    return entered(capability(run["ref"]), run["input"].get("given") or {})


def _in_another_language(run: dict) -> bool:
    held = (run["result"] or {}).get("payload") or {}
    return labels.is_other_language(str(held.get("text", "")))


@router.post("/runs/{run_id}/delete")
def delete(run_id: UUID, user: PageUser, db: Db) -> Response:
    try:
        done = forget.run(db, user, run_id)
    except forget.StillOpen as why:
        raise HTTPException(409, str(why)) from None
    if not done:
        raise HTTPException(404, "no such run, or one that stays")
    return RedirectResponse("/ask", 303)


@router.post("/runs/{run_id}/{wanted}")
def steer(run_id: UUID, wanted: Literal["resume", "cancel"], user: PageUser, db: Db) -> Response:
    if not runs.steer(db, user, run_id, wanted):
        raise HTTPException(409, f"this run cannot {wanted} now")
    return _go(run_id)


@router.get("/models")
def models_page(request: Request, user: PageUser, db: Db) -> Response:
    return page(
        request,
        "models.html",
        user=user,
        means=catalog.MEANS,
        **overview(db, user, request.app.state.has_groq_key),
    )


@router.post("/exams")
def start_exam(user: PageUser, db: Db, task_class: Annotated[Examined, Form()]) -> Response:
    if task_class == "all":
        return _go(runs.start(db, user, "exam", "Exam: every kind of work", {}))
    title = f"Exam: {catalog.MEANS[task_class]}"
    return _go(runs.start(db, user, "exam", title, {"classes": [task_class]}))


@router.get("/improve")
def improve_page(request: Request, user: PageUser, db: Db) -> Response:
    return page(
        request, "improve.html", user=user, changes=changes.recent(db, user),
        lessons=changes.lessons(db, user), forms=extract.FORMS,
    )  # fmt: skip


@router.post("/improve")
def start_cycle(user: PageUser, db: Db) -> Response:
    return _go(runs.start(db, user, "improve", "Improvement cycle", {}))


@router.post("/changes/{change_id}")
def undo(change_id: UUID, user: PageUser, db: Db) -> Response:
    if not changes.undo(db, user, change_id):
        raise HTTPException(409, "this change is not in use now")
    return RedirectResponse("/improve", 303)

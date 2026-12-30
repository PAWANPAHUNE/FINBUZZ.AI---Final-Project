"""Plain pages of the Gym: give a task, watch it, mark the answer; and your skills."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ValidationError

from finbuzz.agents.profiles import GENERAL, all_profiles
from finbuzz.files.kinds import Refused
from finbuzz.gym import marks
from finbuzz.gym.budget import room
from finbuzz.harness import approvals, runs
from finbuzz.skills import store
from finbuzz.skills.library import Library
from finbuzz.skills.package import MOST_BYTES, BadPackage
from finbuzz.skills.store import BadSkill
from finbuzz.web import attach, files, once
from finbuzz.web.render import page
from finbuzz.web.session import ApiUser, Db, PageUser
from finbuzz.web.work import state

router = APIRouter()
EFFORTS = ("quick", "normal", "deep")
Answer = Annotated[str, Form(max_length=2000)]


def costs(agent: str = GENERAL) -> dict[str, dict]:
    """The most that each effort can use, so that you see it before you choose."""
    budget = all_profiles()[agent].budget
    return {e: vars(room(budget, e)) for e in EFFORTS}


def _recent(db: Db, user) -> list[dict]:
    return [r for r in runs.recent(db, user) if r["kind"] == "gym"]


def _start_page(request: Request, user, db: Db, status: int = 200, **more: object) -> Response:
    with db.space(user.tenant_id) as conn:
        to_mark = len(marks.unmarked(conn))
    return page(
        request, "gym.html", status, user=user, roles=all_profiles().values(), costs=costs(),
        general=GENERAL, runs=_recent(db, user), state=state, to_mark=to_mark,
        my_files=attach.recent(db, user),
        **{"typed": {}, "problems": [], **more},
    )  # fmt: skip


@router.get("/gym")
def gym_page(request: Request, user: PageUser, db: Db) -> Response:
    return _start_page(request, user, db)


@router.post("/gym")
async def start(request: Request, user: PageUser, db: Db) -> Response:
    try:
        form = await files.any_form(request)
    except Refused as problem:
        return _start_page(request, user, db, 422, problems=[str(problem)])
    sent = {
        k: v
        for k, v in form.items()
        if isinstance(v, str) and k not in attach.UPLOAD | {once.FIELD}
    }
    lines = [x.strip() for x in sent.get("limits", "").splitlines() if x.strip()]
    given = {**sent, "limits": lines, "programs": sent.get("programs") == "on"}
    key = once.of_form(form)
    try:
        run_id = await attach.start(db, user, form, given, key)
    except attach.NotTaken as no:
        typed = {**sent, "files": form.getlist("files")}
        return _start_page(request, user, db, 422, typed=typed, problems=no.problems)
    return once.to_run(run_id, key, "gym")


@router.get("/gym/marks")
def marks_page(request: Request, user: PageUser, db: Db) -> Response:
    with db.space(user.tenant_id) as conn:
        waiting = marks.unmarked(conn)
    return page(request, "gym_marks.html", user=user, waiting=waiting)


@router.get("/gym/{run_id}")
def run_page(
    request: Request, run_id: UUID, user: PageUser, db: Db, twice: bool = False
) -> Response:
    run = runs.read(db, user, run_id)
    if run is None or run["kind"] != "gym":
        raise HTTPException(404, "no such task")
    with db.space(user.tenant_id) as conn:
        mark = marks.of(conn, run_id)
        asked = [a for a in approvals.waiting(conn) if a["run_id"] == run_id]
    return page(
        request, "gym_run.html", user=user, run=run, state=state, mark=mark, asked=asked,
        is_open=run["status"] in runs.OPEN, story=story(run["steps"]),
        used=[s for s in run["steps"] if s["kind"] == "model"],
        files=attach.of_run(db, user, run), twice=once.TWICE if twice else "",
        memory=next((s["response"] for s in run["steps"] if s["key"] == "memory"), {}),
    )  # fmt: skip


def story(steps: list[dict]) -> list[dict]:
    """The steps in plain words: who, what, and what came of it."""
    rows = []
    for step in steps:
        told, asked = step["response"].get("told") or {}, step["request"]
        if step["kind"] == "model":
            data = step["response"].get("data") or {}
            what = data.get("thought") or (
                "Next step" if step["response"].get("text") == "" else ""
            )
            rows.append({"who": step["name"], "what": what or "Answers", "came": "", "bad": False})
        elif step["kind"] == "tool":
            came = told.get("error") or told.get("title") or told.get("says") or ""
            if "found" in told:
                came = ", ".join(f["name"] for f in told["found"])
            rows.append(
                {"who": asked.get("agent", ""), "what": f"{step['name']} {_brief(asked)}".strip(),
                 "came": str(came)[:200], "bad": "error" in told}
            )  # fmt: skip
        elif step["kind"] == "failure":
            rows.append({"who": step["name"], "what": "did not answer", "came": "", "bad": True})
    return rows


def _brief(asked: dict) -> str:
    return str(asked.get("arguments", ""))[:160]


@router.post("/gym/{run_id}/mark")
def mark(
    run_id: UUID, user: PageUser, db: Db, good: Annotated[Literal["yes", "no"], Form()],
    right: Answer = "", back: Annotated[Literal["run", "marks"], Form()] = "run",
) -> Response:  # fmt: skip
    if not marks.mark(db, user, run_id, good == "yes", right):
        raise HTTPException(409, "only a finished answer can be marked")
    return RedirectResponse("/gym/marks" if back == "marks" else f"/gym/{run_id}", 303)


# Skills


def _skills_page(request: Request, user, db: Db, status: int = 200, problem: str = "") -> Response:
    with db.space(user.tenant_id) as conn:
        mine = store.newest(conn)
    return page(
        request, "skills.html", status, user=user, mine=mine, problem=problem,
        originals=Library(db, user.tenant_id).lines(),
    )  # fmt: skip


@router.get("/skills")
def skills_page(request: Request, user: PageUser, db: Db) -> Response:
    return _skills_page(request, user, db)


@router.post("/skills")
async def bring_in(
    request: Request, user: PageUser, db: Db, package: Annotated[UploadFile, File()]
) -> Response:
    from finbuzz.services.studio.library import bring_in

    try:
        row = bring_in(db, user.tenant_id, await package.read(MOST_BYTES + 1))
    except (BadPackage, BadSkill) as problem:
        return _skills_page(request, user, db, 422, f"This skill was not taken in: {problem}")
    return RedirectResponse(f"/skills/{row['name']}", 303)


@router.get("/skills/{name}")
def skill_page(request: Request, name: str, user: PageUser, db: Db) -> Response:
    held = Library(db, user.tenant_id).read(name)
    with db.space(user.tenant_id) as conn:
        rows = store.versions(conn, name)
    if held is None and not rows:
        raise HTTPException(404, "no such skill")
    return page(request, "skill.html", user=user, skill=name, held=held, rows=rows)


@router.post("/skills/{name}/undo")
def undo(name: str, user: PageUser, db: Db) -> Response:
    if store.go_back(db, user, name) is None:
        raise HTTPException(409, "no version of yours is in use")
    return RedirectResponse(f"/skills/{name}", 303)


@router.post("/skills/{name}/{version}")
def decide(
    name: str, version: int, user: PageUser, db: Db,
    answer: Annotated[Literal["release", "refuse"], Form()], mark: Annotated[str, Form()],
) -> Response:  # fmt: skip
    try:
        done = store.decide(db, user, name, version, mark, answer == "release")
    except BadSkill as problem:
        raise HTTPException(409, str(problem)) from None
    if not done:
        raise HTTPException(409, "this version was decided already, or its text is another one")
    return RedirectResponse(f"/skills/{name}", 303)


# The same for programs with your sign-in


class Mark(BaseModel):
    good: bool
    right_answer: str = ""


@router.post("/api/gym", status_code=201)
def start_api(wanted: dict, user: ApiUser, db: Db, key: once.ApiKey, reply: Response) -> dict:
    try:
        return once.made(attach.start_for_api(db, user, wanted, key), key, reply)
    except attach.NotTaken as no:
        raise HTTPException(422, no.problems) from None
    except ValidationError as error:
        raise HTTPException(
            422, [{"field": e["loc"][-1] if e["loc"] else "", "problem": e["msg"]}
                  for e in error.errors()]
        ) from None  # fmt: skip


@router.get("/api/gym/efforts")
def efforts(user: ApiUser, agent: str = GENERAL) -> dict:
    if agent not in all_profiles():
        raise HTTPException(404, "no such agent")
    return {"efforts": costs(agent)}


@router.get("/api/gym/agents")
def agents(user: ApiUser) -> dict:
    return {
        "agents": [
            {"id": p.id, "name": p.name, "does": p.does, "engine": p.engine,
             "private": p.private, "asks": p.asks, "skills": p.skills}
            for p in all_profiles().values()
        ]
    }  # fmt: skip


@router.post("/api/gym/{run_id}/mark")
def mark_api(run_id: UUID, wanted: Mark, user: ApiUser, db: Db) -> dict:
    if not marks.mark(db, user, run_id, wanted.good, wanted.right_answer[:2000]):
        raise HTTPException(409, "only a finished answer can be marked")
    return {"ok": True}

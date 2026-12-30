"""Puts the story of a run together from its saved record."""

from __future__ import annotations

from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.core.secrets import redact_all
from finbuzz.files import store
from finbuzz.harness import runs
from finbuzz.models.catalog import called
from finbuzz.services.gym import ALL_FILES
from finbuzz.web.story import checks, context, places, plan, refs, said, titles, turns
from finbuzz.web.story.record import GYM, Record, title
from finbuzz.web.story.shape import Head, MadeBy, View, Yours
from finbuzz.web.story.thinking import lead

TESTER = (
    "Only the founder of this Finbuzz sees what was asked and found on the way. You see who "
    "worked, when, and what it cost."
)
OPINION = "An answer read like an opinion on an investment. Only the founder sees one."
REMOVED = (
    "The terms of a source do not allow keeping its data, so what was asked and found was removed "
    "after a day."
)


def read(db: Database, user: User, run_id: UUID) -> View | None:
    """None for a run that is not there or belongs to somebody else."""
    run = runs.read(db, user, run_id)
    if run is None:
        return None
    with db.space(user.tenant_id) as conn:
        asked = conn.execute(
            "SELECT id, says, status, asked_at, decided_at, expires_at <= now() AS over "
            "FROM approvals WHERE run_id = %s ORDER BY asked_at", (run_id,)
        ).fetchall()  # fmt: skip
    wanted = {str(i) for i in (run["input"].get("given") or {}).get("files") or ()}
    held = store.recent(db, user.tenant_id, ALL_FILES) if wanted else ()
    return view(run, asked, {str(f.id): f.name for f in held if str(f.id) in wanted})


def view(run: dict, asked: list[dict], file_names: dict[str, str]) -> View:
    """`run` as `runs.read` gives it, so whoever reads this sees no more than on the run page."""
    rec = Record(run, asked, file_names)
    found = refs.of_run(rec)
    made = View(
        run=_head(rec), made_by=_made_by(rec), context=context.of_run(rec), plan=plan.of_run(rec),
        work=turns.turns(rec), checks=checks.of_run(rec, found), yours=_yours(rec),
        answer_refs=found, not_recorded=_not_recorded(rec), held_back=_held_back(rec),
    )  # fmt: skip
    # What was typed is saved as it was typed. A key in it is not shown again.
    return View.model_validate(redact_all(made.model_dump(mode="json")))


def _head(rec: Record) -> Head:
    run, held = rec.run, rec.run["result"] or {}
    is_task = rec.is_gym or run["kind"] in ("ask", "exam", "improve")
    named = rec.workflow.title if rec.workflow else titles.service(run["ref"])
    return Head(
        id=run["id"], kind=run["kind"], title=title(run), does=None if is_task else named,
        uses=run["ref"] if not is_task else GYM if rec.is_gym else None, role=lead(rec),
        effort=rec.given.get("effort") if rec.is_gym else run["input"].get("depth"),
        mission=run["input"].get("mission"), status=run["status"], state=run["state"],
        over=rec.over, progress=run["progress"], reason=run["reason"],
        created_at=run["created_at"], started_at=run.get("started_at"),
        finished_at=run["finished_at"], made_up=held.get("provenance_kind") == "synthetic",
        example=run["title"].startswith(runs.EXAMPLE),
    )  # fmt: skip


def _made_by(rec: Record) -> MadeBy | None:
    """What the page may claim about this answer. Nothing while the run goes on."""
    if not rec.over:
        return None
    sources = [s.name for s in titles.used((rec.run["result"] or {}).get("sources") or ())]
    sources = list(dict.fromkeys(sources))
    models = list(dict.fromkeys(s["name"] for s in rec.models))
    others = [n for n in sources if n != "You"]
    typed = "the values of the example" if rec.is_example else "what you entered"
    rests = f" from {said.joined(others) if others else typed}"
    if not models:
        tried = any(s["kind"] == "failure" for s in rec.steps)
        end = "An AI was asked and gave no answer." if tried else "No AI took part."
        says = f"Worked out by code{rests}. {end}" if rec.payload else f"There is no answer. {end}"
        return MadeBy(by="code", says=says, sources=sources)
    names = said.joined([called(m) for m in models])
    if not rec.payload:
        says = f"There is no answer. {names} took part."
        return MadeBy(by="both" if _code_worked(rec) else "model", says=says, models=models,
                      sources=sources)  # fmt: skip
    if _code_worked(rec):
        did = "chose the steps and wrote the words" if rec.is_gym or not rec.is_service \
            else "read or wrote words beside them"  # fmt: skip
        says = f"Code worked out the figures{rests if others else ''}. {names} {did}."
        return MadeBy(by="both", says=says, models=models, sources=sources)
    says = f"{names} wrote this. No service and no sum stands behind it."
    return MadeBy(by="model", says=says, models=models, sources=sources)


def _code_worked(rec: Record) -> bool:
    """A service gave a result, or a sum was done. A search alone is no figure."""
    if rec.is_service or rec.workflow or rec.results:
        return True
    return any(
        s["kind"] == "tool" and s["name"] not in ("find", "open", "find_in_finbuzz", "decide")
        and "error" not in (s["response"].get("told") or s["response"])
        for s in rec.steps
    )  # fmt: skip


def _yours(rec: Record) -> list[Yours]:
    made = []
    for one in rec.approvals:
        state = {"approved": "yes", "used": "yes", "refused": "no"}.get(one["status"], "waiting")
        if state == "waiting" and one["over"]:
            state = "too old"
        turn = next((s["key"] for s in rec.steps if s["name"] == "asked you"
                     and s["response"].get("id") == str(one["id"])), None)  # fmt: skip
        made.append(Yours(
            id=one["id"], says=one["says"], state=state, asked_at=one["asked_at"],
            decided_at=one["decided_at"], turn=turn and _asked_by(rec, turn),
        ))  # fmt: skip
    return made


def _asked_by(rec: Record, key: str) -> str | None:
    """The turn that had to wait: the step of a workflow, the action of an agent or the service."""
    if key.startswith("ask:"):
        return f"flow:{key.split(':')[1]}"
    return places.parent(key, rec.flow) or (places.ROOT if rec.is_service else None)


def _held_back(rec: Record) -> str | None:
    if rec.run["reason_code"] == runs.NOT_KEPT:
        return REMOVED
    return TESTER if rec.blank else OPINION if rec.withheld else None


def _not_recorded(rec: Record) -> list[str]:
    """What nobody can show, because it was never written down."""
    if rec.blank:
        return []
    made = []
    if rec.run.get("started_at") is None and rec.run["status"] != "queued":
        made.append("When the work began, and so how long the run waited in the line")
    if any("window" not in s["request"] for s in rec.models):
        made.append("How much room each call of a model was allowed")
    memory = next((s["response"] for s in rec.steps if s["name"] == "your notes"), None)
    if rec.is_gym and memory is not None and memory.get("fits") and "fits_why" not in memory:
        made.append("Why each service was offered to the model")
    if rec.is_gym and rec.models and not rec.checks:
        made.append("Each look at the figures of the answer. Only those that found something are "
                    "known, from what the model was told")  # fmt: skip
    if any(s["response"].get("tool_calls") and not s["response"].get("text") for s in rec.models):
        made.append("Why the model chose its steps: it gave no reason")
    if rec.is_service and not any(s["kind"] in ("tool", "model") for s in rec.steps):
        made.append("The single steps inside this service. Its sources and its result are here")
    return made

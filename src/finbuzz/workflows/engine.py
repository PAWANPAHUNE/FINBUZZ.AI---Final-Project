"""Runs a workflow as a LangGraph graph.

Steps that do not wait for each other run side by side. Every finished step is saved in the run, so
a run that was stopped, or that waited for a person, reads them back and goes on at the right place.
"""

from __future__ import annotations

import operator
from datetime import UTC, datetime
from typing import Annotated, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from finbuzz.core.contracts import HAS_VALUE, Result, SourceRef, kind_of, strictest
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import Data, DataGap
from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import Run
from finbuzz.models.contracts import Paused
from finbuzz.services.kit import CannotDo, Context, Limits, digest, moment, plain
from finbuzz.services.registry import get
from finbuzz.services.run import for_reader, reason_for
from finbuzz.workflows.spec import (
    LeftOut,
    NotKnown,
    Step,
    Workflow,
    fill,
    holds,
    needs,
    split,
    uses,
)  # fmt: skip

AT_ONCE = 4
NOT_ASKED = "runs only if"
"""How the reason of a step begins whose condition was not met. The condition follows."""


class _State(TypedDict):
    done: Annotated[dict[str, dict], operator.or_]


class Stopped(Exception):
    """A step that had to work did not."""


class _Refused(Exception):
    """There is no yes."""


def start(
    db: Database, user: User, workflow: Workflow, given: dict, *, parent_id: UUID | None = None,
    once: runs.Once | None = None,
) -> UUID:  # fmt: skip
    """The exact steps are saved with the run, so a later edit does not change it."""
    if wrong := workflow.check():
        raise ValueError("; ".join(wrong))
    inputs = workflow.read_inputs(given)
    return runs.start_work(
        db, user, "workflow", workflow.id, workflow.title,
        {"given": inputs, "workflow": workflow.model_dump(mode="json", by_alias=True),
         "user_class": user.user_class},
        parent_id=parent_id, once=once,
    )  # fmt: skip


def work(run: Run) -> None:
    from finbuzz.data.engine import open_data

    carry(run, open_data(run.db, run.tenant_id))


def carry(run: Run, data: Data) -> None:
    workflow = Workflow.model_validate(run.row["input"]["workflow"])
    inputs = run.row["input"]["given"]
    ends: dict[str, Exception] = {}
    graph = StateGraph(_State)
    for step in workflow.steps:
        graph.add_node(step.id, _node(run, data, step, inputs, ends))
    for step in workflow.steps:
        # A list means: wait for all of them.
        graph.add_edge(sorted(needs(step)) or START, step.id)
    waited_for = {n for s in workflow.steps for n in needs(s)}
    for step in workflow.steps:
        if step.id not in waited_for:
            graph.add_edge(step.id, END)
    done = graph.compile().invoke(
        {"done": {}}, {"max_concurrency": AT_ONCE, "recursion_limit": len(workflow.steps) + 5}
    )["done"]
    _stop_for(run, ends)
    run.update(result=_result(run, workflow, done).model_dump(mode="json"))


def _stop_for(run: Run, ends: dict[str, Exception]) -> None:
    """Why the run cannot be finished now. Said only here, when no step is at work any more."""
    waits = [e for e in ends.values() if isinstance(e, Paused)]
    for end in ends.values():
        if not isinstance(end, (Paused, Stopped)):
            raise end
    for end in ends.values():
        if isinstance(end, Stopped):
            run.update(reason=str(end))
            return
    if waits:
        # What goes on by itself comes first. The question is asked again after that.
        raise min(waits, key=lambda w: (w.resume_at is None, str(w.resume_at)))


def _node(run: Run, data: Data, step: Step, inputs: dict, ends: dict[str, Exception]):
    """A step never breaks off the graph: steps beside it would work on while the run is over."""

    def do(state: _State) -> dict:
        before = {n: state["done"].get(n) for n in needs(step)}
        over = any(not isinstance(e, Paused) for e in ends.values())
        if over or None in before.values():
            return {}
        try:
            saved = run.note(
                f"flow:{step.id}", "tool", step.id, {"uses": step.uses},
                lambda: _do(run, data, step, inputs, before),
            )["response"]  # fmt: skip
        except Exception as end:
            ends[step.id] = end
            return {}
        if saved["status"] == "failed":
            ends[step.id] = Stopped(f"{step.id}: {saved['reason']}")
        return {"done": {step.id: saved}}

    return do


def _do(run: Run, data: Data, step: Step, inputs: dict, before: dict[str, dict]) -> dict:
    ctx = Context(run, data, prefix=f"{step.id}:")
    for name, saved in before.items():
        # The rights and limits of a value go along to every step that uses it, and into what that
        # step writes down.
        take = ctx.put_in if name in uses(step) else ctx.take_over
        take(saved["sources"], saved["limits"])
    answers = {n: s["answer"] for n, s in before.items()}
    try:
        for wanted in step.conditions:
            if not holds(wanted, inputs, answers):
                return _saved(ctx, "skipped", f"{NOT_ASKED} {wanted}")
        given = fill(step.given, inputs, answers)
        # An input that was not given is left out, so the default counts.
        given = {k: v for k, v in given.items() if v is not None}
        if step.uses == "approve":
            _wait_for_yes(run, ctx, step, step.says, given)
            return {
                **_saved(ctx, "done"),
                "answer": {"headline": "You approved this.", "data": given},
            }
        held = get(step.uses)
        run.progress(held.title)
        if held.writes:
            given = ctx.complete(held, given)  # The question shows every value, defaults too.
            _wait_for_yes(run, ctx, step, step.says or f"{held.title}: {held.does}. Go on?", given)
        found = ctx.finish(held, given)
    except LeftOut as gone:
        return _saved(ctx, "skipped", str(gone))
    except (DataGap, CannotDo, NotKnown) as problem:
        said = _gave_nothing(problem, before) if isinstance(problem, NotKnown) else str(problem)
        reason = reason_for(ctx, run.row["input"]["user_class"], said)
        return _saved(ctx, "skipped" if step.if_missing == "skip" else "failed", reason)
    except _Refused as no:
        return _saved(ctx, "failed", str(no))
    return {
        **_saved(ctx, "done"), "title": held.title,
        "sources": [s.model_dump(mode="json") for s in found.sources],
        "limits": [Limits.of(found).saved()],
        "answer": plain(found.model_dump(mode="json", exclude={"sources"})),
    }  # fmt: skip


def _gave_nothing(gap: NotKnown, before: dict[str, dict]) -> str:
    """In the words on the page: a person knows the title of a step, not its place in a file."""
    title = (before.get(gap.step) or {}).get("title") or gap.step.replace("_", " ")
    return f'"{title}" gave no {gap.what} to go on with'


def _saved(ctx: Context, status: str, reason: str = "") -> dict:
    return {
        "status": status, "reason": reason, "answer": None,
        "sources": [s.model_dump(mode="json") for s in ctx.sources.values()],
        "limits": [m.saved() for m in ctx.limits],
    }  # fmt: skip


def _wait_for_yes(run: Run, ctx: Context, step: Step, says: str, given: dict) -> None:
    """Returns only with a person's yes to these values. Until there is one, the run waits."""
    for name, value in given.items():
        says = says.replace("{" + name + "}", str(value))
    if reason_for(ctx, run.row["input"]["user_class"], says) != says:
        raise _Refused("the question would show data that only its owner may see")
    action = f"{step.uses} in {run.row['ref']}:{step.id}"

    def request() -> dict:
        with run.db.space(run.tenant_id) as conn:
            made = approvals.request(conn, run.tenant_id, action, says, given, run.id)
        return {"id": str(made)}

    # Named after the values, so a yes to other values is never found again here.
    key = f"ask:{step.id}:{digest(given)}"
    asked = UUID(run.note(key, "check", "asked you", {}, request)["response"]["id"])
    with run.db.space(run.tenant_id) as conn:
        now = approvals.state(conn, asked)
        if now == "approved":
            approvals.use(conn, asked, action, given)
    if now == "waiting":
        raise Paused("approval", "Finbuzz waits for your yes or no", None)
    if now not in ("approved", "used"):
        raise _Refused("you said no" if now == "refused" else "the question got too old")


def _result(run: Run, workflow: Workflow, done: dict[str, dict]) -> Result:
    good = {n: d for n, d in done.items() if d["answer"]}
    left = [f"{n}: {d['reason']}" for n, d in done.items() if d["status"] != "done"]
    shown = [n for n in workflow.shows or [workflow.order()[-1]] if n in good]
    # A stopped workflow still shows what it did finish.
    shown = shown or list(good)
    parts = [{"step": n, "title": good[n].get("title", n), **good[n]["answer"]} for n in shown]
    leading = next((p for p in parts if p["step"] == workflow.headline), None)
    sources = tuple(
        # Also of a step without an answer: its reason is told, and may name what it read.
        {s.model_dump_json(): s for d in done.values() for s in map(_ref, d["sources"])}.values()
    )
    if not parts or not any(d["sources"] for d in good.values()):
        return Result(
            status="not_evaluable", reason_code="workflow:stopped", provenance_kind="byok",
            market="NONE", output_class="data", as_of=datetime.now(UTC),
            capability=f"workflow:{workflow.id}@1", run_id=str(run.id),
        )  # fmt: skip
    answers = [d["answer"] for d in good.values()]
    days = [datetime.fromisoformat(a["as_of"]) for a in answers if a.get("as_of")]
    # The weakest step decides: a result made from old data is old.
    worst = max(answers, key=lambda a: HAS_VALUE.index(a.get("status", "ok")))
    status, reason = worst.get("status", "ok"), worst.get("reason_code", "")
    if _lacking(workflow, done) and status == "ok":
        status, reason = "partial", "steps_left_out"
    made = Result(
        status=status, reason_code=reason,
        provenance_kind=kind_of(sources),
        # As the headline: of the same part.
        market=(leading or parts[-1]).get("market") or "IN",
        payload={
            "headline": (leading or {}).get("headline") or _not_wanted(run, workflow, done)
            or parts[-1]["headline"],
            "parts": parts, "left_out": left,
        },
        output_class=strictest(a.get("output_class", "calculation") for a in answers),
        sources=sources,
        as_of=min(map(moment, days), default=datetime.now(UTC)),
        capability=f"workflow:{workflow.id}@1", run_id=str(run.id),
    )  # fmt: skip
    return made if run.row["input"]["user_class"] == "founder" else for_reader(made)


def _not_wanted(run: Run, workflow: Workflow, done: dict[str, dict]) -> str:
    """The main step rested because of what the person entered. The sentence of an earlier step,
    such as "New trades are allowed", would then say the opposite."""
    step = next((s for s in workflow.steps if s.id == workflow.headline), None)
    why = (done.get(workflow.headline) or {}).get("reason", "")
    for wanted in step.conditions if step else []:
        head, path = split(wanted.value)
        if head == "input" and why == f"{NOT_ASKED} {wanted}":
            said = run.row["input"]["given"].get(path[0])
            name = path[0].replace("_", " ")
            word = "not given" if said is None else str(said).replace("_", " ")
            held = get(step.uses)
            return f'"{held.title if held else step.id}" did not run, because {name} is {word}.'
    return ""


def _lacking(workflow: Workflow, done: dict[str, dict]) -> set[str]:
    """Steps that should have worked and did not. One whose condition was not met is no gap, and
    neither is a step that would have used its answer."""
    idle: set[str] = set()
    for name in workflow.order():
        if (made := done.get(name)) is None or made["status"] == "done":
            continue
        why = made["reason"] or ""
        if why.startswith(NOT_ASKED) or why in {str(LeftOut(n)) for n in idle}:
            idle.add(name)
    return {n for n, d in done.items() if d["status"] != "done"} - idle


def _ref(saved: dict) -> SourceRef:
    return SourceRef.model_validate(saved)

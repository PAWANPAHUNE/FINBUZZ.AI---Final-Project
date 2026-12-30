"""The turns of a run in the order they began: what was done, and while it runs what comes next."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import timedelta

from finbuzz.services.registry import get
from finbuzz.services.words import many
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import GYM, Kept, Record, actions
from finbuzz.web.story.shape import State, Turn
from finbuzz.web.story.thinking import lead, of_failure, of_model
from finbuzz.web.story.tools import KINDS, day_of, of_kept, of_tool, step_of
from finbuzz.workflows.engine import AT_ONCE, NOT_ASKED
from finbuzz.workflows.spec import needs

YOUR_YES = "Asked for your yes"
_THINKS = re.compile(r"is thinking, step (\d+)$")
_NOTES = {
    "your notes": ("source", "Looked for your notes, and for services that fit"),
    "run capsule": ("code", "Put the older talk on one page"),
}  # fmt: skip


def turns(rec: Record) -> list[Turn]:
    made = [t for s in rec.steps if (t := _saved(rec, s))]
    if rec.workflow:
        made += _of_flow(rec, {t.id for t in made})
    made += _coming(rec, {t.id for t in made})
    if rec.is_service:
        made = [_whole(rec), *made]
    return _in_order(made)


def _saved(rec: Record, step: dict) -> Turn | None:
    about = _about(rec, step)
    if about is None:
        return None
    parent = places.parent(step["key"], rec.flow) or (places.ROOT if rec.is_service else None)
    place = {"id": step["key"], "step": step["id"], "parent": parent, "at": step["at"],
             "ms": step["ms"]}  # fmt: skip
    return Turn(**({"state": "done"} | about | place))


def _about(rec: Record, step: dict) -> dict | None:
    kind, key = step["kind"], step["key"]
    if kind == "model":
        return of_model(rec, step)
    if kind == "failure":
        return of_failure(step)
    if kind == "memory":
        what, title = _NOTES.get(step["name"], ("code", titles.OTHER))
        return {"kind": what, "title": title, "came": _notes(step)}
    if kind == "check":
        # The checks and the questions to you have places of their own in the story.
        is_files = step["name"] == "your files"
        return {"kind": "source", "title": "Looked at your files"} if is_files else None
    if key.startswith("flow:"):
        return _flow_step(rec, step)
    if places.step(key):
        return step_of(rec, step)
    made = of_tool(rec, step)
    return made | ({"found_by": found} if (found := _found_by(rec, step, made)) else {})


def _notes(step: dict) -> str | None:
    held = step["response"]
    if step["name"] != "your notes" or not held:
        return None
    notes, fits = len(held.get("notes") or ()), len(held.get("fits") or ())
    return f"{many(notes, 'note')} and {many(fits, 'hit')} among services and methods"


def _found_by(rec: Record, step: dict, made: dict) -> str | None:
    """How the finder came to offer this service, from the last search that named it."""
    if step["name"] != "use" or not (name := made.get("uses")):
        return None
    before = [s for s in rec.steps if s["id"] < step["id"]]
    for one in reversed(before):
        held = one["response"]
        if one["name"] == "find" and name in (why := held.get("why") or {}):
            return f"A search of the agent found it. {said.why(why[name])}"
        if one["name"] == "your notes" and name in [f["name"] for f in held.get("fits") or ()]:
            why = (held.get("fits_why") or {}).get(name)
            return "It was offered at the start. " + (said.why(why) if why else said.NO_REASON)
    return None


def _flow_step(rec: Record, step: dict) -> dict:
    """A step of a workflow, with everything that happened inside it as one turn."""
    held, about = step["response"], _planned(rec, step["name"])
    if not held:
        return about | {"state": None}
    if about["title"] == YOUR_YES and held["status"] == "done":
        return about | {"came": "You said yes"}
    made = {**about, "sources": titles.used(held.get("sources") or ())}
    if held["status"] == "skipped":
        return made | {"state": "skipped", "came": said.short(rested(held["reason"]))}
    if held["status"] == "failed":
        is_no = "you said no" in held["reason"] or "too old" in held["reason"]
        return made | {"state": "refused" if is_no else "failed", "came": _reason(rec, held)}
    kept = Kept("", {**held, "ref": "", "open": not rec.closed(held["sources"])})
    return made | {"came": of_kept(kept), "day": day_of(held["answer"])}


def _reason(rec: Record, held: dict) -> str:
    return "It could not be done" if rec.closed(held["sources"]) else said.short(held["reason"])


def rested(reason: str) -> str:
    """ "runs only if amount is known" is said of the step, and here of the run."""
    return f"Not needed: it {reason}" if reason.startswith(NOT_ASKED) else reason


def _planned(rec: Record, name: str) -> dict:
    step = next(s for s in rec.workflow.steps if s.id == name)
    if step.uses == "approve":
        return {"kind": "code", "title": YOUR_YES}
    called = {s.id: titles.service(s.uses) for s in rec.workflow.steps}
    asked = said.given(get(step.uses), step.given, rec.given, called) or None
    return {
        "kind": "service", "title": titles.service(step.uses), "uses": step.uses, "asked": asked,
        "agent": lead(rec, f"{name}:") if step.uses == GYM else None,
    }  # fmt: skip


def _of_flow(rec: Record, there: set[str]) -> Iterator[Turn]:
    """The steps of a workflow that have not ended yet."""
    for name, state in flow_states(rec).items():
        if f"flow:{name}" not in there:
            yield Turn(id=f"flow:{name}", state=state, **_planned(rec, name))


def flow_states(rec: Record) -> dict[str, State | None]:
    """Ended, at work, waiting for others, or never begun because the run is over."""
    ended = {s["name"]: _flow_step(rec, s).get("state", "done")
             for s in rec.steps if s["key"].startswith("flow:")}  # fmt: skip
    begun = {p for s in rec.steps if (p := places.parent(s["key"], rec.flow))}
    asked = {s["key"].split(":")[1] for s in rec.steps if s["key"].startswith("ask:")}
    left = [s for s in rec.workflow.steps if s.id not in ended]
    ready = {s.id for s in left if needs(s) <= set(ended)}

    def state(name: str) -> State:
        if rec.over:
            return "skipped"
        # At most so many go on side by side, so of more than that nobody knows which began.
        works = name in asked or f"flow:{name}" in begun
        works = works or (name in ready and len(ready) <= AT_ONCE)
        return "now" if works and rec.run["status"] != "queued" else "next"

    return {s.id: ended[s.id] if s.id in ended else state(s.id) for s in rec.workflow.steps}


def _coming(rec: Record, there: set[str]) -> Iterator[Turn]:
    """What a model chose and is not done yet, and the turn it is thinking about."""
    agents = [s for s in rec.models if places.turn(s["key"]) or rec.run["kind"] == "ask"]
    open_: list[str] = []
    for step in agents:
        for place, action in enumerate(actions(step)):
            key = (f"tool:{step['key'].partition(':')[2]}:{place}" if rec.run["kind"] == "ask"
                   else f"{step['key']}:do:{place}")  # fmt: skip
            if key in there or _was_done(rec, step):
                continue
            state = "skipped" if rec.over else "next" if open_ else "now"
            open_.append(key)
            kind = KINDS.get(action["name"], "code")
            name = str(action["given"].get("name", ""))
            title = titles.service(name) if kind == "service" else _upper(said.wants(action))
            yield Turn(id=key, parent=step["key"], state=state, kind=kind, title=title,
                       uses=name if kind == "service" and get(name) else None)  # fmt: skip
    thinks = _THINKS.search(rec.run["progress"] or "")
    if rec.over or rec.run["status"] != "running" or not thinks:
        return
    inside = next((k for k in open_ if _asks_helper(rec, k)), None)
    before = f"{inside}{places.HELPER}" if inside else _desk_at_work(rec)
    key = f"{before}turn:{thinks[1]}"
    if key not in there:
        yield Turn(id=key, parent=places.parent(key, rec.flow), state="now", kind="model",
                   title="Is thinking", agent=None if inside else lead(rec, before))  # fmt: skip


def _was_done(rec: Record, step: dict) -> bool:
    """Claude's tools in a question are saved under their values and not under their place."""
    return rec.run["kind"] == "ask" and step["provider"] == "claude"


def _asks_helper(rec: Record, key: str) -> bool:
    outer, _, place = key.rpartition(":do:")
    step = next((s for s in rec.models if s["key"] == outer), None)
    return bool(step) and actions(step)[int(place)]["name"] == "helper"


def _desk_at_work(rec: Record) -> str:
    """In a workflow the agent is one of its steps: the one that has not ended."""
    ended = {s["name"] for s in rec.steps if s["key"].startswith("flow:")}
    works = [s.id for s in rec.workflow.steps if s.uses == GYM] if rec.workflow else []
    return next((f"{name}:" for name in works if name not in ended), "")


def _whole(rec: Record) -> Turn:
    """A single service as one turn: its own steps, if it saved any, happened inside it."""
    run, held = rec.run, rec.run["result"] or {}
    began, ended = run.get("started_at"), run["finished_at"]
    # A question to you or a model that could not answer made it stop, nobody knows for how long.
    waited = any(s["name"] == "asked you" or s["kind"] == "failure" for s in rec.steps)
    sources = titles.used(held.get("sources") or ())
    state = {"queued": "next", "running": "now", "paused": "now"}.get(run["status"], "failed")
    has_figures = bool(rec.payload)
    closed = rec.closed(held.get("sources") or [])
    # The reason stands with the run. It may name a figure, so it is not said again beside a model.
    reason = None if rec.models else said.short(run["reason"]) or None
    came = _headline(rec, closed) if has_figures else reason
    return Turn(
        id=places.ROOT, state="done" if has_figures else state, kind="service",
        title=titles.service(run["ref"]), uses=run["ref"], sources=sources,
        asked=said.values(get(run["ref"]), rec.given, lambda _: None), came=came,
        day=day_of(held) if has_figures else None, at=ended,
        ms=int((ended - began) / timedelta(milliseconds=1)) if began and ended and not waited
        else None,
    )  # fmt: skip


def _headline(rec: Record, closed: bool) -> str:
    facts = {"facts": rec.payload.get("facts") or [], "headline": rec.payload.get("headline", "")}
    return of_kept(Kept("", {"answer": facts, "open": not closed}))


def _in_order(made: list[Turn]) -> list[Turn]:
    """By the moment each began. One that holds others began before all of them."""
    known = {t.id: t for t in made}
    began: dict[str, float] = {}
    for at, turn in enumerate(made):
        when = (turn.at - timedelta(milliseconds=turn.ms or 0)).timestamp() if turn.at else None
        # What is not saved yet comes last, in the order in which it was chosen.
        mine = when if when is not None else 1e12 + at
        while turn:
            began[turn.id] = min(began.get(turn.id, mine), mine)
            turn = known.get(turn.parent or "")
    depth = {t.id: _depth(t, known) for t in made}
    return sorted(made, key=lambda t: (began[t.id], depth[t.id]))


def _depth(turn: Turn, known: dict[str, Turn]) -> int:
    outer = known.get(turn.parent or "")
    return 1 + _depth(outer, known) if outer else 0


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]

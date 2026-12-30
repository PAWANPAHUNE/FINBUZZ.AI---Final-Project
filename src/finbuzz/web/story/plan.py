"""The parts of a task and who took each. A run without a plan has none, and none is made up."""

from __future__ import annotations

from finbuzz.services.registry import get
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import GYM, Record, actions
from finbuzz.web.story.shape import Planned
from finbuzz.web.story.thinking import lead
from finbuzz.web.story.tools import role
from finbuzz.web.story.turns import flow_states
from finbuzz.workflows.spec import needs

REST = "Everything else, and the answer"


def of_run(rec: Record) -> list[Planned]:
    if rec.workflow:
        return _of_flow(rec)
    return _of_helpers(rec) if rec.is_gym and not rec.blank else []


def _of_flow(rec: Record) -> list[Planned]:
    states, made = flow_states(rec), []
    for name in rec.workflow.order():
        step = next(s for s in rec.workflow.steps if s.id == name)
        held = get(step.uses)
        made.append(Planned(
            id=name, part=titles.service(step.uses) if step.uses != "approve" else "Your yes",
            who=lead(rec, f"{name}:") if step.uses == GYM else None, state=states[name],
            turn=f"flow:{name}", after=sorted(needs(step)),
            asks_you=step.uses == "approve" or bool(held and held.writes),
        ))  # fmt: skip
    return made


def _of_helpers(rec: Record) -> list[Planned]:
    """A Gym task is planned when parts of it went to specialists. What it chose from turn to turn
    was no plan, and stands in the work."""
    saved = {s["key"]: s for s in rec.steps}
    made = []
    for step in rec.models:
        if places.is_helpers(step["key"]):
            continue
        for place, action in enumerate(actions(step)):
            key = f"{step['key']}:do:{place}"
            if action["name"] != "helper" or (saved.get(key) is None and rec.over):
                continue
            told = saved[key]["response"].get("told") if key in saved else None
            made.append(Planned(
                id=f"part:{len(made) + 1}", part=said.short(action["given"].get("task", "")),
                who=role((told or {}).get("agent") or action["given"].get("agent")), turn=key,
                state="now" if told is None else "failed" if "error" in told else "done",
            ))  # fmt: skip
    if not made:
        return []
    state = "done" if rec.payload else "failed" if rec.over else "now"
    return [*made, Planned(id="rest", part=REST, who=lead(rec), state=state,
                           after=[p.id for p in made])]  # fmt: skip

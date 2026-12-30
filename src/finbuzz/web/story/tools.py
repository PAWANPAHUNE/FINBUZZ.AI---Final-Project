"""One turn of a tool: a service that an agent used, a sum, a search, a decision, a helper."""

from __future__ import annotations

from datetime import date
from functools import partial

from finbuzz.agents.profiles import all_profiles
from finbuzz.gym import desk
from finbuzz.services.kit import BY_RIGHTS
from finbuzz.services.registry import get
from finbuzz.services.words import many, show
from finbuzz.web.days import stated
from finbuzz.web.story import places, said, titles
from finbuzz.web.story.record import Kept, Record, read
from finbuzz.web.story.record import desk as desk_of
from finbuzz.web.story.shape import Role

REFUSED = {
    "the user said no": "You said no",
    "the question got too old": "The question to you got too old",
    "the question to the user would show data that only its owner may see":
        "The question would have shown data that only its owner may see",
    "a program cannot change records": "A program may not change your records",
    desk._NO: "This agent may not use it, or nothing has this name",
}  # fmt: skip
HIDDEN_WHY = "It could not be done. The reason holds data that stays on this Mac"
NOT_TOLD = "The model was not told if this worked"
KINDS = {
    "find": "search", "open": "search", "use": "service", "calculate": "sum",
    "decide": "decision", "helper": "helper", "program": "program",
}  # fmt: skip


def of_tool(rec: Record, step: dict) -> dict:
    """What a turn says about itself, apart from its place and its time."""
    name, response = step["name"], step["response"]
    asked = read(step["request"].get("arguments"))
    if rec.run["kind"] == "ask":
        return _of_question(step, asked)
    if rec.blank:
        return {"kind": KINDS.get(name, "service"), "title": BLANK.get(name, "Used a tool"),
                "state": None}  # fmt: skip
    look = partial(_find, rec, step["key"])
    told = response.get("told") or {}
    made = {
        "agent": role(step["request"].get("agent")), "kind": KINDS.get(name, "code"),
        **_SHAPES.get(name, _unknown)(asked, response, look),
    }  # fmt: skip
    if error := told.get("error"):
        made |= {"state": _state(told), "came": _why(response, error), "ref": None,
                 "model_saw": "nothing" if response.get("shut") else None}  # fmt: skip
    return made


BLANK = {
    "find": "Looked for a service", "open": "Read about a service", "use": "Used a service",
    "calculate": "Calculated", "decide": "Noted a decision", "helper": "Asked a specialist",
    "program": "Ran a small program",
}  # fmt: skip


def role(agent: str | None) -> Role | None:
    return Role(id=agent, name=said.role(agent)) if agent else None


def _find(rec: Record, key: str, ref: str) -> Kept | None:
    return rec.results.get((desk_of(key), ref))


def _state(told: dict) -> str:
    code = str(told.get("code", ""))
    is_no = told["error"] in REFUSED or "powers:" in code or BY_RIGHTS in code
    return "refused" if is_no else "failed"


def _why(response: dict, error: str) -> str:
    """The whole reason is for the person. One that rests on a closed figure is not repeated."""
    if response.get("shut") or error == desk._KEPT:
        return HIDDEN_WHY
    if error in REFUSED:
        return REFUSED[error]
    return said.short((response.get("left") or "").partition(": ")[2] or error)


def _search(asked: dict, response: dict, look) -> dict:
    found = [_called(f["name"]) for f in (response.get("told") or {}).get("found", ())]
    return {
        "title": "Looked for a service or a method",
        "asked": f"“{said.short(asked.get('words', ''))}”",
        "came": f"{many(len(found), 'hit')}: {said.joined(found)}" if found else None,
    }


def _open(asked: dict, response: dict, look) -> dict:
    told, name = response.get("told") or {}, str(asked.get("name", ""))
    page = f"Page {asked['page']}" if asked.get("page", 1) != 1 else None
    if kept := look(name):
        title = f"Read more rows of “{kept.held['title']}”"
        return {"title": title, "asked": page or "The first page", "came": None}
    came = None
    if "service" in told:
        came = f"It takes {many(len(told.get('values') or {}), 'value')}"
    elif "method" in told:
        came = f"Page {told.get('page', '')} of a written method"
    return {"title": f"Read about “{_called(name)}”", "asked": page, "came": came}


def _use(asked: dict, response: dict, look) -> dict:
    held = get(str(asked.get("name", "")))
    given = asked.get("values")
    made = {
        "title": held.title if held else "A service that is not there",
        "asked": said.values(held, given if isinstance(given, dict) else {}, look),
        "uses": held.id if held else None,
    }
    if not (kept := next(iter(response.get("results") or ()), None)):
        return made
    one = Kept("", kept)
    return made | {
        "ref": kept["ref"], "came": of_kept(one), "sources": titles.used(kept["sources"]),
        "day": day_of(kept["answer"]), "model_saw": saw(one, bool(response.get("hushed"))),
    }  # fmt: skip


def of_kept(kept: Kept) -> str:
    if kept.held.get("quiet"):
        return f"{said.figures(kept)}. {NOT_TOLD}"
    return said.short(kept.held["answer"]["headline"]) if kept.is_open else said.figures(kept)


def saw(kept: Kept, hushed: bool = False) -> str:
    if hushed or kept.held.get("quiet"):
        return "nothing"
    return "figures" if kept.held["open"] else "places"


def _sum(asked: dict, response: dict, look) -> dict:
    told = response.get("told") or {}
    made = {
        "title": "Calculated",
        "asked": said.short(said.slots(str(asked.get("expression", "")), look)),
    }  # fmt: skip
    if kept := next(iter(response.get("results") or ()), None):
        # With a figure put in by code the result has a name of its own, such as r4.
        one = Kept("", kept)
        value = said.show_one(kept["answer"]["facts"]) if one.is_open else said.figures(one)
        return made | {"ref": kept["ref"], "came": value, "model_saw": saw(one),
                       "sources": titles.used(kept["sources"])}  # fmt: skip
    came = show(float(told["result"])) if "result" in told else None
    return made | {"came": came, "model_saw": "figures" if came else None}


def _decision(asked: dict, response: dict, look) -> dict:
    return {
        "title": "Noted a decision", "came": said.short(said.slots(str(asked.get("what")), look)),
        "why": said.short(said.slots(str(asked.get("why")), look)),
    }  # fmt: skip


def _helper(asked: dict, response: dict, look) -> dict:
    told = response.get("told") or {}
    who = told.get("agent") or asked.get("agent")
    return {
        "title": f"Asked {said.role(who)}",
        "asked": said.short(said.slots(str(asked.get("task", "")), look)),
        "came": said.short(said.slots(told["says"], look)) if told.get("says") else None,
        "model_saw": "figures" if told.get("says") else None,
    }  # fmt: skip


def _program(asked: dict, response: dict, look) -> dict:
    code = str(asked.get("code", ""))
    used = len(response.get("results") or ())
    return {
        "title": "Ran a small program",
        "asked": f"A program of {many(len(code.splitlines()), 'line')}",
        "came": f"It used {many(used, 'service')}" if used else "It used no service",
    }


def _unknown(asked: dict, response: dict, look) -> dict:
    return {"title": "Tried a tool that is not there"}


_SHAPES = {
    "find": _search, "open": _open, "use": _use, "calculate": _sum, "decide": _decision,
    "helper": _helper, "program": _program,
}  # fmt: skip


def _called(name: str) -> str:
    if held := get(name):
        return held.title
    role_ = all_profiles().get(name)
    return role_.name if role_ else said.short(name.replace("-", " ").capitalize(), 60)


def day_of(answer: dict) -> date | None:
    return stated(answer["as_of"]) if answer.get("as_of") else None


def _of_question(step: dict, asked: dict) -> dict:
    told, is_sum = step["response"], step["name"] == "calculate"
    kind, title = titles.OF_A_QUESTION.get(
        step["name"], ("code", "Tried a tool that is not there")
    )  # fmt: skip
    given = str(asked.get("expression", "")) if is_sum else _pairs(asked)
    made = {"kind": kind, "title": title, "asked": said.short(given) or None}
    if "error" in told:
        return made | {"state": "failed", "came": said.short(told["error"])}
    came = show(float(told["result"])) if "result" in told else said.short(_pairs(told))
    return made | {"came": came or None, "model_saw": "figures"}


def _pairs(held: dict) -> str:
    """Not what stands in lists: that is a table, and this is one line."""
    return "; ".join(
        f"{k.replace('_', ' ')}: {v}" for k, v in held.items()
        if v is not None and not isinstance(v, dict | list) and k != "asked_at"
    )  # fmt: skip


def step_of(rec: Record, step: dict) -> dict:
    """A part of a service's own work."""
    name, response = places.step(step["key"]) or step["name"], step["response"]
    sources = titles.used(response.get("sources") or ())
    return {
        "kind": "source" if sources or name in titles.YOURS else "code",
        "title": titles.step(name),
        "sources": sources, "day": _one_day(response.get("value")),
        "came": said.joined([s.what for s in sources]) or None,
    }  # fmt: skip


def _one_day(value: object) -> date | None:
    """The day of what was read, when all of it is of one day. A range has no single day."""
    rows = [value, *(value.values() if isinstance(value, dict) else ())]
    days = {r["day"] for r in rows if isinstance(r, dict) and isinstance(r.get("day"), str)}
    try:
        return date.fromisoformat(days.pop()) if len(days) == 1 else None
    except ValueError:
        return None

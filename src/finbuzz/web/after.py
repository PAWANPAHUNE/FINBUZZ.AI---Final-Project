"""What can follow the answer of a feature: a task for an agent, and the next features.

The texts stand in core-features.yaml. A task goes to a hosted model, so only what the person typed
may stand in it. No figure of an answer does: its source may forbid that, and the agent works it
out again under the rules of the Gym. A form takes names, days and ids along for the same reason;
a figure in a form would count as typed by you.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finbuzz.agents.profiles import all_profiles
from finbuzz.services.kit import Capability
from finbuzz.services.registry import get
from finbuzz.web.entered import entered, written

PLACE = re.compile(r"\{(\w+)\}")
MOST_TASK = 4_000
ALL, GYM = "entered", "gym.task"
_NAME = re.compile(r"(?=.*[A-Za-z])[A-Za-z0-9&.^=_-]{1,40}")
_DAY_OR_ID = re.compile(r"\d{4}-\d\d-\d\d|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
OTHER = "The ready task is for another service of this feature. Write the task yourself"
NOT_TYPED = "This answer began without a value that the task needs. Write the task yourself"
AN_EXAMPLE = (
    "This was the example, with values that are not yours. Start it with your own, and an agent "
    "can go on from there"
)
TOO_LONG = "What you typed is too long for a ready task. Write the task yourself"


class _Fixed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Take(_Fixed):
    name: str
    source: str = Field(alias="from", pattern=r"^(entered|given\.\w+)$")
    example: str
    without: str = ""
    """What stands there when the box was empty. Without it there is no ready task then."""


class AgentTask(_Fixed):
    role: str
    effort: Literal["normal", "deep"]
    button: str
    task: str
    uses: tuple[str, ...]
    files: str = Field("", pattern=r"^(|given\.\w+)$")
    takes: tuple[Take, ...] = ()


class Bring(_Fixed):
    name: str
    source: str = Field(alias="from", pattern=r"^(run|given\.\w+|data\.\w+)$")


class Next(_Fixed):
    key: str
    opens: str
    why: str
    brings: tuple[Bring, ...] = ()


def task_shown(one: AgentTask) -> dict:
    """With its places, and once more with the example in them."""
    return _head(one) | {
        "task": one.task,
        "takes": [t.model_dump(by_alias=True, exclude={"without"}) for t in one.takes],
        "example": put(one.task, {t.name: t.example for t in one.takes}),
    }


def next_shown(some: tuple[Next, ...], titles: Mapping[str, str]) -> list[dict]:
    return [_next(n, titles) | {"brings": [b.model_dump(by_alias=True) for b in n.brings]}
            for n in some]  # fmt: skip


def task_of(one: AgentTask, run: dict) -> tuple[dict | None, str]:
    """The words with what was typed for this answer, or why there are none."""
    given = run["input"].get("given") or {}
    held = get(GYM if run["kind"] == "gym" else run["ref"])
    boxes = set(held.takes.model_fields) if held else set()
    needed = [t.source for t in one.takes] + ([one.files] if one.files else [])
    if any(s != ALL and s.removeprefix("given.") not in boxes for s in needed):
        # "I would add no rupees" would be untrue where nobody was asked for them.
        return None, OTHER
    ready = {}
    for take in one.takes:
        text = _typed(held, given, take.source) or take.without
        if not text:
            return None, NOT_TYPED
        # A text of several lines, such as rows of trades, stands on lines of its own.
        ready[take.name] = f"\n{text}\n" if "\n" in text else text
    task = put(one.task, ready).strip()
    if len(task) > MOST_TASK:
        return None, TOO_LONG
    file = given.get(one.files.removeprefix("given.")) if one.files else None
    return _head(one) | {"task": task, "files": [file] if file else []}, ""


def next_of(
    some: tuple[Next, ...], titles: Mapping[str, str], run: dict | None = None
) -> list[dict]:
    """Without a run the forms open empty."""
    return [_next(n, titles) | {"values": _brought(n, run) if run else {}} for n in some]


def put(text: str, ready: Mapping[str, str]) -> str:
    """In one pass, so a typed text that looks like a place stays as it is."""
    return PLACE.sub(lambda m: ready.get(m[1], m[0]), text)


def _head(one: AgentTask) -> dict:
    role = all_profiles()[one.role]
    return {"role": {"id": role.id, "name": role.name}, "effort": one.effort, "button": one.button}


def _next(one: Next, titles: Mapping[str, str]) -> dict:
    held = get(one.opens)
    return {"key": one.key, "title": titles[one.key], "why": one.why, "opens": one.opens,
            "service": held.title if held else "", "there": held is not None}  # fmt: skip


def _typed(held: Capability | None, given: Mapping, source: str) -> str:
    if held is None:
        return ""
    if source == ALL:
        return ". ".join(f"{e['label']}: {'; '.join(e['lines'])}" for e in entered(held, given))
    name = source.removeprefix("given.")
    value = given.get(name)
    if name not in held.takes.model_fields or value in (None, "", [], {}, "0", 0):
        return ""
    return written(held, name, value)


def _brought(one: Next, run: dict) -> dict:
    held = get(one.opens)
    if held is None:
        return {}
    many = held.takes.model_json_schema()["properties"]
    made = {}
    for bring in one.brings:
        value = _found(bring.source, run)
        if value in (None, "", []):
            continue
        wants_list = "array" in str(many[bring.name].get("type", ""))
        if wants_list and not isinstance(value, list):
            value = [value]
        elif isinstance(value, list) and not wants_list:
            value = value[0]
        made[bring.name] = value
    return made


def _found(source: str, run: dict) -> object:
    if source == "run":
        return str(run["id"])
    root, _, name = source.partition(".")
    if root == "given":
        return (run["input"].get("given") or {}).get(name)
    payload = (run["result"] or {}).get("payload") or {}
    value = (payload.get("data") or {}).get(name)
    some = value if isinstance(value, list) else [value]
    return value if all(isinstance(v, str) and _is_name(v) for v in some) else None


def _is_name(text: str) -> bool:
    return bool(_NAME.fullmatch(text) or _DAY_OR_ID.fullmatch(text))

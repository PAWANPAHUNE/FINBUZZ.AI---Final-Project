"""The saved record of one run, sorted so that the parts of its story can be read from it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property

from finbuzz.harness import runs
from finbuzz.services.registry import get
from finbuzz.web.story import places
from finbuzz.workflows.spec import Workflow

GYM = "gym.task"
_SENT_BACK = re.compile(
    r"^Finbuzz's check found numbers with no proof: (.*?)\. Write the whole answer again\.", re.S
)


@dataclass(frozen=True)
class Kept:
    """One result of a service in the Gym, with the turn that brought it."""

    turn: str
    held: dict

    @property
    def is_open(self) -> bool:
        """A model was allowed to read it."""
        return self.held["open"] and not self.held.get("quiet")


@dataclass
class Record:
    run: dict
    """As `runs.read` gives it to this reader, so nothing here can show more than the run page."""
    approvals: list[dict] = field(default_factory=list)
    file_names: dict[str, str] = field(default_factory=dict)

    @property
    def steps(self) -> list[dict]:
        return self.run["steps"]

    @cached_property
    def blank(self) -> bool:
        """The words of the steps are not for this reader, or were removed after a day."""
        if self.run["reason_code"] == runs.NOT_KEPT:
            return True
        return bool(self.steps) and not any(s["request"] or s["response"] for s in self.steps)

    @cached_property
    def withheld(self) -> bool:
        """An answer of this run is an opinion, and this reader may not see one."""
        return any(s["response"].get("text") == runs.WITHHELD for s in self.models)

    @property
    def over(self) -> bool:
        return self.run["status"] not in runs.OPEN

    @property
    def payload(self) -> dict:
        return (self.run["result"] or {}).get("payload") or {}

    @cached_property
    def models(self) -> list[dict]:
        return [s for s in self.steps if s["kind"] == "model"]

    @cached_property
    def workflow(self) -> Workflow | None:
        held = self.run["input"].get("workflow") if self.run["kind"] == "workflow" else None
        return Workflow.model_validate(held) if held else None

    @cached_property
    def flow(self) -> set[str]:
        return {s.id for s in self.workflow.steps} if self.workflow else set()

    @cached_property
    def is_gym(self) -> bool:
        """The run is one open task, started on the page of the Gym or as a service."""
        return self.run["kind"] == "gym" or self.run["ref"] == GYM

    @cached_property
    def is_service(self) -> bool:
        return self.run["kind"] == "service" and not self.is_gym

    @property
    def is_example(self) -> bool:
        return self.run["title"].startswith(runs.EXAMPLE)

    @property
    def given(self) -> dict:
        return self.run["input"].get("given") or {}

    @cached_property
    def results(self) -> dict[tuple[str, str], Kept]:
        """By desk and name. What a helper or a program found is listed again by the action that
        asked for it; the first is the one that did the work."""
        made: dict[tuple[str, str], Kept] = {}
        for step in self.steps:
            for held in step["response"].get("results") or () if step["kind"] == "tool" else ():
                made.setdefault((desk(step["key"]), held["ref"]), Kept(step["key"], held))
        return made

    @cached_property
    def sent_back(self) -> dict[str, tuple[list[str], str]]:
        """By the key of an answer: what its check found, and the next turn of the same work."""
        made, last = {}, {}
        for step in () if self.withheld else self.models:
            family = _family(step["key"])
            before, last[family] = last.get(family), step
            if before is None or not answer(before) or _takes_over(before, step):
                continue
            check = self.checks.get(before["key"])
            found = check["response"].get("unproven") if check else _told(step)
            if found:
                made[before["key"]] = (found, step["key"])
        return made

    def same_work(self, step: dict) -> list[dict]:
        """All turns of the agent, the question or the explanation that this turn belongs to."""
        return [s for s in self.models if _family(s["key"]) == _family(step["key"])]

    @cached_property
    def replaced(self) -> str | None:
        """The answer of Groq that read like a judgement, so that Claude did the work again."""
        last: dict[str, dict] = {}
        for step in self.models:
            family = _family(step["key"])
            before, last[family] = last.get(family), step
            if before and answer(before) and _takes_over(before, step):
                return before["key"]
        return None

    @cached_property
    def checks(self) -> dict[str, dict]:
        """The check of an answer, by the key of the model turn that wrote it."""
        made = {}
        # What had no proof in an opinion would tell the figures of that opinion.
        for step in () if self.withheld else self.steps:
            if step["kind"] == "check" and step["name"] == "numbers have proof":
                before, _, number = step["key"].rpartition("check:")
                kind = "model" if self.run["kind"] == "ask" else "turn"
                made[f"{before}{kind}:{number}"] = step
        return made

    @cached_property
    def pages(self) -> list[dict]:
        """Where the older talk was put on one page: the turn that read it, and when."""
        return [
            {"turn": s["key"].replace("page:", "turn:"), "at": s["at"]}
            for s in self.steps if s["kind"] == "memory" and s["name"] == "run capsule"
        ]  # fmt: skip

    def closed(self, sources: list[dict]) -> bool:
        """A model took part in this run and may not see what came from these sources."""
        return bool(self.models) and not all(s["rights"].get("ai_process") for s in sources)


def desk(key: str) -> str:
    """The step of a workflow whose agent it is, or "" for a task of its own."""
    return key.partition("turn:")[0]


def _family(key: str) -> str:
    """Turns that go on from each other: of one agent, one question or one explanation."""
    if found := places.turn(key):
        return found[0]
    return key.partition("explain:")[0] + "explain" if "explain:" in key else key.split(":")[0]


def _takes_over(before: dict, step: dict) -> bool:
    """That is no repair: the first answer was thrown away as a whole."""
    if places.turn(step["key"]):
        return before["provider"] != step["provider"]
    # The turns of the second model of a question are counted from 100 (harness/ask.py).
    first, second = (s["key"].rpartition(":")[2] for s in (before, step))
    return first.isdigit() and second.isdigit() and int(first) < 100 <= int(second)


def _told(step: dict) -> list[str]:
    """Runs from before each check was a step: read from what the model was told next."""
    for said in reversed(messages(step)):
        if said["role"] != "user":
            break
        if found := _SENT_BACK.match(said["content"] or ""):
            return found[1].split(", ")
    return []


def messages(step: dict) -> list[dict]:
    return step["request"].get("messages") or []


def actions(step: dict) -> list[dict]:
    """What a model wanted to do: a tool and its values."""
    said = step["response"]
    if wanted := (said.get("data") or {}).get("actions"):
        return [{"name": a.get("tool", ""), "given": read(a.get("arguments"))} for a in wanted]
    return [
        {"name": c["name"], "given": read(c["arguments"])} for c in said.get("tool_calls") or ()
    ]


def answer(step: dict) -> str:
    said = step["response"]
    if places.turn(step["key"]) and (data := said.get("data")):
        return data.get("answer") or ""
    return "" if said.get("tool_calls") else said.get("text") or ""


def read(arguments: object) -> dict:
    """The values of an action. A model may have written anything."""
    try:
        found = json.loads(arguments or "{}") if isinstance(arguments, str) else arguments
    except (ValueError, RecursionError):
        return {}
    if isinstance(found, dict) and isinstance(inside := found.get("values"), str):
        return {**found, "values": read(inside)}
    return found if isinstance(found, dict) else {}


def title(run: dict) -> str:
    """The person's own words where there are some, else the name of the service."""
    if run["ref"] == GYM and run["kind"] == "service":
        return (run["input"].get("given") or {}).get("task") or run["title"]
    held = get(run["ref"]) if run["kind"] == "service" else None
    return run["title"] or (held.title if held else "")

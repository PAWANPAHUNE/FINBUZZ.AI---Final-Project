"""What a workflow is: steps in a file, checked before anything runs.

    id: morning-brief
    title: Morning brief
    does: Market state, today's events and news on your companies
    inputs: {symbols: {type: array, items: {type: string}, description: Your companies}}
    steps:
      - {id: regime, uses: market.regime}
      - {id: news, uses: news.for_companies, given: {symbols: $input.symbols}, if_missing: skip}
      - {id: report, uses: reports.brief, given: {parts: [$regime, $news]}, after: [regime, news]}

`$input.x` is an input, `$step.y` a value from that step's `data`, and `$step` its whole answer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from contextlib import suppress
from typing import Literal, Self

import jsonschema
from pydantic import BaseModel, ConfigDict, Field, model_validator

from finbuzz.services.registry import get

MOST_STEPS = 40
_ID = r"^[a-z][a-z0-9_]{0,39}$"
_REF = re.compile(r"^\$([a-z][a-z0-9_]*)((?:\.[A-Za-z0-9_]+)*)$")


class BadWorkflow(ValueError):
    """The workflow cannot run. The text says which step and why."""


class NotKnown(Exception):
    """A step gave no such value. Going on with a default would look like a real figure."""

    def __init__(self, ref: str) -> None:
        super().__init__(f"{ref} is not known")
        self.step, path = split(ref)
        names = [p for p in path if not p.isdecimal()] or ["answer"]
        self.what = names[-1].replace("_", " ")


class LeftOut(Exception):
    """The value should come from a step that was left out."""

    def __init__(self, step: str) -> None:
        super().__init__(f"{step} was left out")


class Condition(BaseModel):
    """Runs the step only if this is true. No free code."""

    model_config = ConfigDict(extra="forbid")

    value: str = Field(pattern=_REF.pattern)
    is_: Literal["==", "!=", ">", ">=", "<", "<=", "in", "present"] = Field("present", alias="is")
    than: float | str | bool | list | None = None

    def __str__(self) -> str:
        """In words, for the person who asks why a step did not run."""
        name = " ".join(self.value.lstrip("$").split(".")[1:] or [self.value[1:]])
        wants = {
            "==": "is",
            "!=": "is not",
            "in": "is one of",
            "present": "is given",
            ">": "is above",
            ">=": "is at least",
            "<": "is below",
            "<=": "is at most",
        }
        than = ", ".join(map(_word, self.than if isinstance(self.than, list) else [self.than]))
        text = f"{name} {wants[self.is_]}" + ("" if self.is_ == "present" else f" {than}")
        return text.replace("_", " ")


def _word(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return f"{value:g}" if isinstance(value, float) else str(value)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=_ID)
    uses: str
    """A capability id, or `approve`."""
    given: dict = {}
    says: str = ""
    """The question for the person, for `approve` and for a step that changes records. {names} are
    filled from `given`, and all values are shown beside it. A step that changes records always
    asks, for exactly the values it is about to use."""
    after: list[str] = []
    when: Condition | list[Condition] | None = None
    """Several conditions must all be true. They are looked at in this order."""
    if_missing: Literal["stop", "skip"] = "stop"

    @property
    def conditions(self) -> list[Condition]:
        return self.when if isinstance(self.when, list) else [self.when] if self.when else []


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,59}$")
    title: str = Field(max_length=120)
    does: str = Field(max_length=500)
    items: list[str] = []
    inputs: dict[str, dict] = {}
    required: list[str] = []
    together: dict[str, str] = {}
    """Whoever fills in the first must fill in the second too: news belong to one market."""
    example: dict = {}
    steps: list[Step] = Field(min_length=1, max_length=MOST_STEPS)
    shows: list[str] = []
    """Steps whose answers make up the result, in order. Empty means the last one."""
    headline: str = ""
    """The step whose sentence stands for the whole. Empty means the last one that is shown."""

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        names = [s.id for s in self.steps]
        if len(set(names)) != len(names) or "input" in names:
            raise BadWorkflow("two steps have the same name, or one is called input")
        for step in self.steps:
            for name in needs(step):
                if name not in names:
                    raise BadWorkflow(f"step {step.id} needs {name}, which does not exist")
            for ref in _refs(step.given) + [c.value for c in step.conditions]:
                head, path = split(ref)
                if head == "input" and (not path or path[0] not in self.inputs):
                    raise BadWorkflow(f"step {step.id} uses {ref}, which is not an input")
        if unknown := {*self.together, *self.together.values()} - set(self.inputs):
            raise BadWorkflow(f"together names unknown inputs: {', '.join(sorted(unknown))}")
        if self.headline and self.headline not in self.shows:
            raise BadWorkflow("the headline comes from a step that is not shown")
        if unknown := set(self.shows) - set(names):
            raise BadWorkflow(f"shows names unknown steps: {', '.join(sorted(unknown))}")
        self.order()
        return self

    def order(self) -> list[str]:
        """The steps so that each comes after what it needs. A circle is refused."""
        left, done = {s.id: needs(s) for s in self.steps}, []
        while left:
            ready = [n for n, wants in left.items() if wants <= set(done)]
            if not ready:
                raise BadWorkflow(f"these steps wait for each other: {', '.join(left)}")
            done += ready
            left = {n: w for n, w in left.items() if n not in ready}
        return done

    def check(self, *, writes: bool = True) -> list[str]:
        """What is wrong with the capabilities it uses. Empty means it can run."""
        found = []
        for step in self.steps:
            if step.uses == "approve":
                if not step.says:
                    found.append(f"{step.id}: an approval needs a question")
                continue
            held = get(step.uses)
            if held is None:
                found.append(f"{step.id}: there is no capability {step.uses}")
                continue
            if held.writes and not writes:
                found.append(f"{step.id}: {step.uses} changes your records")
            fields = held.takes.model_fields
            extra = sorted(step.given.keys() - fields)
            found += [f"{step.id}: {step.uses} has no input {n}" for n in extra]
            found += [
                f"{step.id}: {step.uses} needs {n}"
                for n, f in fields.items()
                if f.is_required() and n not in step.given
            ]
        return found

    def read_inputs(self, given: dict) -> dict:
        filled = {n: a["default"] for n, a in self.inputs.items() if "default" in a} | given
        schema = {
            "type": "object", "properties": self.inputs, "required": self.required,
            "additionalProperties": False,
        }  # fmt: skip
        try:
            jsonschema.validate(filled, schema)
        except jsonschema.ValidationError as error:
            raise BadWorkflow(_wrong(error)) from None
        for one, other in self.together.items():
            if filled.get(one) and not filled.get(other):
                raise BadWorkflow(f"enter the {other} to which the {one} belongs")
        return filled


_KINDS = {"number": "a number", "integer": "a whole number", "string": "a text",
          "array": "a list", "object": "a group of values", "boolean": "yes or no"}  # fmt: skip
_SAYS = {
    "enum": "must be one of {0}",
    "minimum": "must be {0} or more", "maximum": "must be {0} or less",
    "minItems": "needs at least {0}", "maxItems": "takes at most {0}",
    "maxLength": "is longer than {0} characters", "minLength": "needs at least {0} characters",
}  # fmt: skip


def _wrong(error: jsonschema.ValidationError) -> str:
    """Which input and why, for a person who has never seen this file."""
    path = [f"row {p + 1}" if isinstance(p, int) else str(p).replace("_", " ")
            for p in error.absolute_path]  # fmt: skip
    where = ", ".join(path).capitalize() or "The inputs"
    wants = error.validator_value
    if error.validator == "type":
        kinds = [wants] if isinstance(wants, str) else wants
        return f"{where}: this is not {' or '.join(_KINDS.get(k, k) for k in kinds)}"
    if error.validator == "enum":
        wants = ", ".join(str(w).replace("_", " ") for w in wants)
    if error.validator == "required":
        missing = [n for n in wants if n not in error.instance]
        return f"{where}: {', '.join(missing)} is needed"
    if error.validator == "additionalProperties":
        known = error.schema.get("properties", {})
        return f"{where}: there is no input called " + ", ".join(
            sorted(n for n in error.instance if n not in known)
        )
    said = _SAYS.get(error.validator, "does not fit")
    return f"{where}: this {said.format(wants)}"


def split(ref: str) -> tuple[str, list[str]]:
    found = _REF.match(ref)
    if not found:
        raise BadWorkflow(f"{ref} is not a reference")
    return found[1], [p for p in found[2].split(".") if p]


def _refs(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if _REF.match(value) else []
    if isinstance(value, dict):
        return [r for v in value.values() for r in _refs(v)]
    if isinstance(value, list):
        return [r for v in value for r in _refs(v)]
    return []


def uses(step: Step) -> set[str]:
    """The steps whose values this one gets."""
    return {split(r)[0] for r in _refs(step.given)} - {"input"}


def needs(step: Step) -> set[str]:
    asked = {split(c.value)[0] for c in step.conditions}
    return set(step.after) | uses(step) | asked - {"input"}


def fill(value: object, inputs: dict, answers: dict[str, dict | None]) -> object:
    """Puts real values in place of references. An input that was not given is None."""
    if isinstance(value, str) and _REF.match(value):
        head, path = split(value)
        if head == "input":
            found: object = inputs.get(path[0])
            path = path[1:]
        else:
            answer = answers.get(head)
            if answer is None:
                raise LeftOut(head)
            found = answer.get("data") if path else answer
        for part in path:
            if isinstance(found, dict):
                found = found.get(part)
            elif isinstance(found, list) and part.isdecimal() and int(part) < len(found):
                found = found[int(part)]
            else:
                found = None
        if found is None and head != "input":
            raise NotKnown(value)
        return found
    if isinstance(value, dict):
        return dict(_present(value.items(), inputs, answers))
    if isinstance(value, list):
        return [v for _, v in _present(enumerate(value), inputs, answers)]
    return value


def _present(pairs: Iterable[tuple], inputs: dict, answers: dict) -> Iterator[tuple]:
    """Without what a step that was left out would have given. The result names that step."""
    for key, value in pairs:
        with suppress(LeftOut):
            yield key, fill(value, inputs, answers)


def holds(when: Condition, inputs: dict, answers: dict[str, dict | None]) -> bool:
    if when.is_ == "present":
        try:
            return fill(when.value, inputs, answers) is not None
        except (NotKnown, LeftOut):
            return False
    left, right = fill(when.value, inputs, answers), when.than
    if left is None:
        raise NotKnown(when.value)
    if when.is_ in ("==", "!="):
        return (left == right) == (when.is_ == "==")
    if when.is_ == "in":
        return isinstance(right, list) and left in right
    try:
        a, b = float(left), float(right)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise NotKnown(when.value) from None
    return {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b}[when.is_]

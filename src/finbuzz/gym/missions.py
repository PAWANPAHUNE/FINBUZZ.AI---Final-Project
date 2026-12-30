"""Six real jobs that a person can give away. They stand in missions.yaml; the routes are in
web/missions.py. A job is only words, a leader and boxes: it goes the same way as any other task."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from finbuzz.services.words import grouped

FILE = Path(__file__).with_suffix(".yaml")
_PLACE = re.compile(r"\{(\w+)\}")
_SYMBOL = re.compile(r"[A-Z0-9&.^=_-]{1,40}")
MOST_WORDS = 1_000
MOST_MONEY = Decimal(10) ** 11
"""₹10,000 crore. More is a typing mistake."""
MOST_DAYS, MOST_MONTHS = 60, 60


class BadValue(ValueError):
    """What is wrong with a box, for the person who filled it."""

    def __init__(self, name: str, problem: str) -> None:
        super().__init__(problem)
        self.name = name


class _Fixed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Reads(_Fixed):
    what: str
    why: str
    private: bool = False


class Likely(_Fixed):
    """A service the agent will probably need. `trial` is for trying it without a model."""

    id: str
    trial: dict = Field({}, alias="try")
    model: bool = False
    may_be_empty: bool = False


class Box(_Fixed):
    name: str
    label: str
    value: str
    help: str = ""
    kind: Literal["name", "symbol", "words", "number", "percent", "day", "days", "months"] = "name"
    choose: Literal["", "portfolio"] = ""


class Mission(_Fixed):
    id: str
    title: str
    you_get: tuple[str, ...]
    task: str
    role: str
    effort: Literal["normal", "deep"]
    limits: tuple[str, ...] = ()
    reads: tuple[Reads, ...]
    services: tuple[Likely, ...]
    asks_for: tuple[Box, ...] = ()
    needs: tuple[Literal["portfolio", "trades"], ...] = ()


@cache
def all_missions() -> dict[str, Mission]:
    held = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    return {m.id: m for m in map(Mission.model_validate, held)}


def fill(mission: Mission, values: Mapping[str, str], task: str = "") -> tuple[str, list[str]]:
    """The words and limits with each value in its place. Raises BadValue."""
    boxes = {b.name: b for b in mission.asks_for}
    if unknown := sorted(set(values) - set(boxes)):
        raise BadValue(unknown[0], f"this job has no box called {unknown[0]}")
    ready = {n: _checked(b, str(values.get(n, b.value))) for n, b in boxes.items()}
    if {"from", "to"} <= set(ready) and ready["from"] >= ready["to"]:
        raise BadValue("from", "the first day must be before the last one")
    return put(task or mission.task, ready), [put(line, ready) for line in mission.limits]


def put(text: str, ready: Mapping[str, str]) -> str:
    """In one pass, so that a value which looks like a place stays as it was typed."""
    return _PLACE.sub(lambda m: ready.get(m[1], m[0]), text)


def _checked(box: Box, typed: str) -> str:
    said = " ".join(typed.split())
    if not said:
        raise BadValue(box.name, f"{box.label}: fill this in")
    if len(said) > MOST_WORDS:
        raise BadValue(box.name, f"{box.label}: at most {MOST_WORDS:,} letters")
    return _KINDS.get(box.kind, lambda _, text: text)(box, said)


def _symbol(box: Box, said: str) -> str:
    if not _SYMBOL.fullmatch(said.upper()):
        raise BadValue(box.name, f"{box.label}: one exchange symbol, such as INFY")
    return said.upper()


def _amount(box: Box, said: str) -> Decimal:
    try:
        amount = Decimal(said.replace(",", "").removeprefix("₹").removesuffix("%").strip())
    except InvalidOperation:
        amount = None
    if amount is None or not amount.is_finite():
        raise BadValue(box.name, f"{box.label}: write it in digits")
    if amount <= 0:
        raise BadValue(box.name, f"{box.label}: it must be above zero")
    return amount


def _number(box: Box, said: str) -> str:
    if (amount := _amount(box, said)) > MOST_MONEY:
        raise BadValue(box.name, f"{box.label}: this is more than Finbuzz counts with")
    return grouped(float(amount), 0 if amount == amount.to_integral_value() else 2)


def _percent(box: Box, said: str) -> str:
    if (amount := _amount(box, said)) > 100:
        raise BadValue(box.name, f"{box.label}: at most 100")
    return f"{amount.normalize():f}"


def _whole(most: int, what: str):
    def check(box: Box, said: str) -> str:
        if not said.isascii() or not said.isdigit() or not 1 <= int(said) <= most:
            raise BadValue(box.name, f"{box.label}: a whole number of {what}, 1 to {most}")
        return str(int(said))

    return check


def _day(box: Box, said: str) -> str:
    try:
        return date.fromisoformat(said).isoformat()
    except ValueError:
        raise BadValue(box.name, f"{box.label}: a day, such as 2023-12-29") from None


_KINDS = {
    "symbol": _symbol, "number": _number, "percent": _percent, "day": _day,
    "days": _whole(MOST_DAYS, "days"), "months": _whole(MOST_MONTHS, "months"),
}  # fmt: skip

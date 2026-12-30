"""How much a task may use, and when it has to stop."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from finbuzz.agents.profiles import Budget
from finbuzz.data.contracts import DataGap
from finbuzz.harness.engine import Run

Effort = Literal["quick", "normal", "deep"]
NO_PROGRESS = 3
MOST_HELPERS = 3
MS_PER_MINUTE = 60_000


@dataclass(frozen=True)
class Room:
    calls: int
    tokens: int
    minutes: int
    helpers: int = 0


def room(budget: Budget, effort: Effort) -> Room:
    """Quick is one or two calls. Deep doubles the budget and allows helpers."""
    if effort == "quick":
        return Room(2, min(budget.tokens, 15_000), min(budget.minutes, 5))
    times = 2 if effort == "deep" else 1
    return Room(
        budget.calls * times, budget.tokens * times, budget.minutes * times,
        MOST_HELPERS if effort == "deep" else 0,
    )  # fmt: skip


def all_calls(room: Room) -> str:
    return f"all {room.calls} model calls are used"


@dataclass
class Meter:
    """What was used so far, counted step by step. A run that goes on counts the same steps again
    from the record and comes to the same number. Waiting is free."""

    calls: int = 0
    tokens: int = 0
    ms: int = 0

    def add(self, step: dict) -> None:
        """One model step. Its call was counted when it began."""
        self.tokens += step["input_tokens"] + step["output_tokens"]
        self.ms += step["ms"]

    def add_inside(self, steps: Iterable[dict], key: str) -> None:
        """An action, with the model calls that happened inside it."""
        for step in steps:
            if step["key"] == key:
                self.ms += step["ms"]
            elif step["key"].startswith(f"{key}:") and step["kind"] == "model":
                self.calls += 1
                self.tokens += step["input_tokens"] + step["output_tokens"]

    def spent(self, room: Room) -> str:
        """What is used up, in words, or an empty text."""
        if self.calls >= room.calls:
            return all_calls(room)
        if self.tokens >= room.tokens:
            return f"all {room.tokens:,} tokens are used"
        late = self.ms >= room.minutes * MS_PER_MINUTE
        return f"all {room.minutes} minutes are used" if late else ""


class NoRoom(DataGap):
    """A service wanted a model, but the task's budget is used up."""

    def __init__(self, why: str) -> None:
        super().__init__("budget", f"{why}, or kept for the answer. So no model was asked")


class Metered:
    """The run as a service sees it. Before each new model call the task's own meter is read."""

    def __init__(self, run: Run, meter: Meter, room: Room, action: str) -> None:
        self._run, self._meter, self._room, self._action = run, meter, room, action

    def __getattr__(self, name: str) -> object:
        return getattr(self._run, name)

    def model(self, key: str, *asked: object) -> dict:
        if key not in self._run.saved:
            now = Meter(self._meter.calls, self._meter.tokens, self._meter.ms)
            now.add_inside(self._run.steps, self._action)
            # The last call is for the answer.
            if now.calls >= self._room.calls - 1:
                raise NoRoom(all_calls(self._room))
            if why := now.spent(self._room):
                raise NoRoom(why)
        return self._run.model(key, *asked)

    def model_or_none(self, key: str, *asked: object) -> dict | None:
        return Run.model_or_none(self, key, *asked)  # type: ignore[arg-type]

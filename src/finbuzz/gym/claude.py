"""The main engine: Claude through its Agent SDK, one turn at a time.

The SDK can also run a whole task in one session with tools inside. Finbuzz does not use that: a
session that is cut off loses every turn, a pause for your yes is not possible in the middle of it,
and a budget could be checked only at its end. So Claude fills in a form with its next actions or
its answer, the desk does the actions, and each turn is a saved step.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from finbuzz.gym import talk
from finbuzz.gym.desk import MOST_ACTIONS, Desk
from finbuzz.gym.engine import Kind, system_of, think
from finbuzz.gym.finder import fields_of
from finbuzz.models.contracts import Request

NOTHING = "You gave neither an action nor an answer. Give one of the two."


class Action(BaseModel):
    tool: Literal["find", "open", "use", "calculate", "decide", "helper", "program"]
    arguments: str = Field(description="The tool's values as one JSON object in a string")


class Move(BaseModel):
    """What to do next."""

    thought: str = Field(description="Why, in one or two sentences")
    actions: list[Action] = Field(
        description=f"Up to {MOST_ACTIONS} actions that do not wait for each other. Empty when "
        "you answer"
    )
    answer: str = Field(description="The final answer to the task. Empty while you still act")


class Last(BaseModel):
    """The end of the task."""

    answer: str = Field(description="The final answer to the task")


class ClaudeEngine:
    def __init__(self, kind: Kind) -> None:
        self._kind = kind

    def go(self, desk: Desk, messages: list[dict]) -> tuple[str, list[dict]]:
        system = f"{system_of(desk).text}\n\n{self._kind.rules}"
        tools = "\n".join(
            f"- {t.name}: {t.does} Values: {json.dumps(fields_of(t.takes), ensure_ascii=False)}"
            for t in desk.tools
        )

        def shape(some: list[dict], is_last: bool) -> Request:
            return Request(
                task_class=self._kind.task_class, privacy=desk.run.row["privacy"],
                system=system if is_last else f"{system}\n\nYour tools\n{tools}",
                messages=[{**m, "content": m.get("content") or ""} for m in some],
                answer=Last if is_last else Move, max_output_tokens=self._kind.output,
                effort="medium",
            )  # fmt: skip

        while True:
            turn = think(desk, self._kind, messages, shape)
            move = turn.said["data"]
            actions, answer = move.get("actions") or [], move["answer"].strip()
            if not actions and (answer or turn.is_last):
                return answer, [*messages, {"role": "assistant", "content": answer}]
            if not actions:
                messages = [*messages, {"role": "user", "content": NOTHING}]
                continue
            wanted = [{"name": a["tool"], "arguments": a["arguments"]} for a in actions]
            done = [
                talk.told(turn.number, n, desk.do(turn.number, n, a["name"], a["arguments"]))
                for n, a in enumerate(wanted)
            ]
            messages = [*messages, talk.asked(turn.number, move["thought"], wanted), *done]

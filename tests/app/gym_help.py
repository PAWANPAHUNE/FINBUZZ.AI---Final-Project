"""Plays a task in the Gym with scripted models, the real services and the real database."""

from __future__ import annotations

import json
from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.gym import run as gym
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.models.contracts import Reply, ToolCall

from .fake_data import FakeData
from .fakes import Fake

LOAN = {"amount": 5000000, "yearly_rate": 8.5, "months": 240}
LOAN_TASK = "What is the monthly payment on a home loan of ₹50,00,000 at 8.5% for 240 months?"


def call(*wanted: tuple[str, dict]) -> Reply:
    """What a Groq model says when it wants tools."""
    return Reply(
        tool_calls=tuple(
            ToolCall(id=f"x{n}", name=name, arguments=json.dumps(given))
            for n, (name, given) in enumerate(wanted)
        )
    )


def use(name: str, **values: object) -> tuple[str, dict]:
    return "use", {"name": name, "values": values}


def move(*wanted: tuple[str, dict], answer: str = "", why: str = "Next step") -> Reply:
    """What Claude fills in."""
    actions = [{"tool": n, "arguments": json.dumps(g)} for n, g in wanted]
    data = {"thought": why, "actions": actions, "answer": answer}
    return Reply(text=json.dumps(data), data=data)


def play(
    db: Database, user: User, task: str, groq: Fake | None = None, claude: Fake | None = None,
    data: object = None, **given: object,
) -> dict:  # fmt: skip
    if groq and "engine" not in given:
        given["engine"] = "groq"
    run_id = gym.start(db, user, {"task": task, **given})
    return go_on(db, user, run_id, groq, claude, data)


def go_on(
    db: Database, user: User, run_id: UUID, groq: Fake | None = None, claude: Fake | None = None,
    data: object = None,
) -> dict:  # fmt: skip
    models = {"groq": groq or Fake("no Groq was expected"), "claude": claude or Fake("none")}
    held = data or FakeData()
    advance(db, user.tenant_id, run_id, models, lambda r: gym.carry(r, held), sleep=lambda _: None)
    return runs.read(db, user, run_id)


def text(run: dict) -> str:
    return run["result"]["payload"]["text"]


def held(run: dict) -> dict:
    return run["result"]["payload"]["data"]

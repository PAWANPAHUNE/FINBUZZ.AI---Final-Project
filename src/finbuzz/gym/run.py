"""Starts a task and does it as a run of its own. A capability does the same inside another run."""

from __future__ import annotations

from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import runs
from finbuzz.harness.engine import Run
from finbuzz.services import run as service_run
from finbuzz.services.registry import get

CAPABILITY = "gym.task"


def check(given: dict):
    """The values as the task will use them. Raises ValidationError."""
    return get(CAPABILITY).takes.model_validate(given)


def start(
    db: Database, user: User, given: dict, once: runs.Once | None = None, mission: str = ""
) -> UUID:
    """Checks the values and saves the run. Raises ValidationError. `mission`: the ready job that
    it came from (gym/missions.py)."""
    checked = check(given)
    return runs.start_work(
        db, user, "gym", checked.agent, checked.task,
        {"given": checked.model_dump(mode="json"), "user_class": user.user_class,
         **({"mission": mission} if mission else {})},
        once=once,
    )  # fmt: skip


def work(run: Run) -> None:
    from finbuzz.data.engine import open_data

    carry(run, open_data(run.db, run.tenant_id))


def carry(run: Run, data) -> None:
    made = service_run.perform(run, get(CAPABILITY), data)
    if made.payload:
        # The answer first, then each result with the service's own figures.
        held = made.payload["data"]
        first = {"title": "Answer", "headline": "", "text": held["text"]}
        payload = {**made.payload, "text": held["text"], "parts": [first, *held["parts"]]}
        made = made.model_copy(update={"payload": payload})
    run.update(result=made.model_dump(mode="json"))

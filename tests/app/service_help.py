"""Runs a capability from start to finish with the real database and scripted models.

result = run_capability(db, founder, "risk.position_size", {...}, data=FakeData(...))
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import advance
from finbuzz.services import run as service_run
from finbuzz.services.registry import get

from .fakes import Fake


def run_capability(
    db: Database, user: User, capability_id: str, given: dict, *, data: object = None,
    groq: Fake | None = None, claude: Fake | None = None, explain: bool = False,
    question: str = "",
) -> dict:  # fmt: skip
    """The saved run. `run["result"]["payload"]` holds the answer."""
    run_id = service_run.start(db, user, capability_id, given, explain=explain, question=question)
    return go_on(db, user, run_id, data=data, groq=groq, claude=claude)


def go_on(
    db: Database, user: User, run_id: UUID, *, data: object = None, groq: Fake | None = None,
    claude: Fake | None = None,
) -> dict:  # fmt: skip
    work: Callable = service_run.work
    if data is not None:

        def work(run):
            held = get(run.row["ref"])
            run.update(result=service_run.perform(run, held, data).model_dump(mode="json"))

    models = {"groq": groq or Fake("no model was expected"), "claude": claude or Fake("none")}
    advance(db, user.tenant_id, run_id, models, work, sleep=lambda _: None)
    return runs.read(db, user, run_id)


def decide(settings: Settings, db: Database, user: User, run: dict, yes: bool = True) -> None:
    """The person's click. Only the web app's own sign-in to the database may do it."""
    with db.space(user.tenant_id) as conn:
        [asked] = [a for a in approvals.waiting(conn) if a["run_id"] == run["id"]]
    web = Database(settings.app_url)
    web.open()
    try:
        assert approvals.decide(web, user, asked["id"], yes)
    finally:
        web.close()

"""Which code does which kind of run."""

from __future__ import annotations

import importlib

from finbuzz.harness.engine import Run

KINDS = {
    "ask": "finbuzz.harness.ask", "exam": "finbuzz.evals.exam",
    "improve": "finbuzz.improve.cycle", "service": "finbuzz.services.run",
    "workflow": "finbuzz.workflows.engine", "gym": "finbuzz.gym.run",
}  # fmt: skip
WATCHERS = ("finbuzz.workflows.schedules",)
"""Modules that look for due work beside the worker's loop. Each has `watch(db, stop)`."""


def watch_all(db, stop) -> None:
    for name in WATCHERS:
        importlib.import_module(name).watch(db, stop)


def work_of(run: Run) -> None:
    importlib.import_module(KINDS[run.row["kind"]]).work(run)

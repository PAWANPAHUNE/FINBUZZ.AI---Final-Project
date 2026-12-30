"""The background program. The only part of Finbuzz that may reach a model.

DBOS remembers which runs are open, so a run goes on after a crash or a restart, once. It is given
ids only: questions and answers stay in the tables that are closed to other users.

A run that has to wait gives its place back. `take` hands it out again when its time has come or
when the user says so, as a new stretch of work with a number of its own.
"""

from __future__ import annotations

import logging
import os
import shutil
import signal
import threading
from collections.abc import Callable
from uuid import UUID

import psycopg

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.logs import clean_logs
from finbuzz.core.network import block_outside
from finbuzz.core.secrets import drop_other_accounts
from finbuzz.files import store
from finbuzz.harness import kinds, runs
from finbuzz.harness.engine import Run, advance
from finbuzz.models import state
from finbuzz.sandbox import box

GROQ_HOST = "api.groq.com"
LOOK_SECONDS = 2.0
DATABASE_AWAY_SECONDS = 5.0
AWAY = "away"
# Each lane has places of its own, so an exam never holds up a question, and a download of the
# prices of a whole index never holds up a sum. The market lane mostly waits for such downloads.
QUESTIONS, SERVICES, MARKET, BACKGROUND = "runs", "services", "market", "background"
AT_ONCE = {QUESTIONS: 2, SERVICES: 4, MARKET: 6, BACKGROUND: 1}
LANES = {"service": SERVICES, "exam": BACKGROUND, "improve": BACKGROUND}
WHOLE_MARKET = ("market", "sectors", "macro", "news", "screens", "positioning", "backtest")
"""Families of services that read many shares at once, or many days."""
log = logging.getLogger("finbuzz")
Work = Callable[[Run], None]


def queue_of(kind: str, ref: str | None = None) -> str:
    """`ref`: the id of the service, such as `risk.position_size`."""
    if kind == "service" and (ref or "").split(".")[0] in WHOLE_MARKET:
        return MARKET
    return LANES.get(kind, QUESTIONS)


def _start_jobs(settings: Settings, db: Database, providers: dict, work: Work | None):
    from dbos import DBOS, SetWorkflowID

    DBOS(
        config={
            "name": "finbuzz", "system_database_url": settings.jobs_url, "log_level": "WARNING",
            # The same name after an update, so open runs go on. Every step is safe to repeat.
            "application_version": "runs-1", "executor_id": "this-computer",
            "run_admin_server": False,
        }
    )  # fmt: skip

    @DBOS.step(name="advance")
    def step(tenant_id: str, run_id: str) -> str:
        try:
            return advance(
                db, UUID(tenant_id), UUID(run_id), providers, work,
                cap_usd=settings.monthly_cap_usd,
            )  # fmt: skip
        except psycopg.OperationalError:
            log.warning("the database was away; run %s goes on soon", run_id)
            return AWAY

    @DBOS.workflow(name="run", max_recovery_attempts=20)
    def carry(tenant_id: str, run_id: str) -> str:
        while (status := step(tenant_id, run_id)) == AWAY:
            DBOS.sleep(DATABASE_AWAY_SECONDS)
        return status

    DBOS.launch()
    for queue, places in AT_ONCE.items():
        DBOS.register_queue(queue, worker_concurrency=places)

    def start(tenant_id: UUID, run_id: UUID, kind: str, turn: int) -> None:
        with db.space(tenant_id) as conn:
            row = conn.execute("SELECT ref FROM runs WHERE id = %s", (run_id,)).fetchone()
        # The same stretch of work has the same name, so it cannot be started twice.
        with SetWorkflowID(f"{run_id}:{turn}"):
            DBOS.enqueue_workflow(
                queue_of(kind, row and row["ref"]), carry, str(tenant_id), str(run_id)
            )

    return start


def take(conn: psycopg.Connection, start: Callable[[UUID, UUID, str, int], None]) -> int:
    """Passes on every run that is new, that may go on, or that the user wants to steer.

    In one transaction: a run is marked as started only when it is in the queue.
    """
    with conn.transaction():
        rows = conn.execute(
            "SELECT id, tenant_id, kind, action, turn FROM auth.take_runs()"
        ).fetchall()
        if any(action == "resume" for *_, action, _ in rows):
            state.allow_again(conn)
        for run_id, tenant_id, kind, action, turn in rows:
            if action != "cancel":
                start(tenant_id, run_id, kind, turn)
    return len(rows)


def providers(settings: Settings) -> dict:
    from finbuzz.models.claude import Claude
    from finbuzz.models.groq import Groq

    return {"groq": Groq(settings.groq_key), "claude": Claude()}


def local_programs() -> set[str]:
    """What the worker may start: Claude, and the closed box (used by finbuzz.sandbox only)."""
    return {p for p in (shutil.which("claude"), box.SANDBOX) if p}


def run_forever(settings: Settings, work: Work | None = None) -> None:
    """`work` does one run. Without it, only questions are known."""
    clean_logs()
    drop_other_accounts()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    held = providers(settings)
    db = Database(settings.worker_url)
    db.open()
    block_outside(hosts={GROQ_HOST}, programs=local_programs())
    box.sweep()
    store.use(settings.finbuzz_data_dir)
    start = _start_jobs(settings, db, held, work)
    kinds.watch_all(db, stop)
    code = 0
    try:
        with psycopg.connect(settings.worker_url, autocommit=True) as conn:
            conn.execute(f"LISTEN {runs.CHANNEL}")
            parent = os.getppid()
            # When the main program is gone, nobody would stop this one.
            while not stop.is_set() and os.getppid() == parent:
                take(conn, start)
                for _ in conn.notifies(timeout=LOOK_SECONDS, stop_after=1):
                    pass
    except psycopg.Error as error:
        log.error("the worker lost the database: %s", error)
        code = 1
    # Stops at once, also in the middle of a run. Closing things first would make a working run
    # fail; like this it is simply unfinished, and goes on at the next start. Only the closed boxes
    # end first, because they hold files of the user in the clear.
    box.stop()
    os._exit(code)


def beat_age(conn: psycopg.Connection) -> float | None:
    """Seconds since the worker last looked for work."""
    row = conn.execute("SELECT extract(epoch FROM now() - at) AS age FROM worker_beat").fetchone()
    return float(row["age"]) if row else None

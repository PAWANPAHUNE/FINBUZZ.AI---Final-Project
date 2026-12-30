"""The background worker with the real job system: once, in order, and across a crash."""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.core.db import POOL_SIZE, Database
from finbuzz.core.identity import User
from finbuzz.core.logs import clean_record
from finbuzz.harness import runs, worker

ROOT = Path(__file__).resolve().parents[2]
# The real worker with scripted providers. It writes down each call, and can be told to hang.
CODE = """
import json, os, sys, time
from pathlib import Path
sys.path[:0] = [{src!r}, {root!r}]
from finbuzz.core.config import Settings
from finbuzz.harness import worker
from finbuzz.models.contracts import ProviderError, Reply, ToolCall
folder = Path({folder!r})
class Scripted:
    def __init__(self, name): self.name = name
    def call(self, request, model, on_text):
        with open(folder / "calls", "a") as f: f.write(self.name + "\\n")
        if self.name == "claude":
            if (folder / "claude-down").exists(): raise ProviderError("busy", "down")
            return Reply(text="There is no data to judge it.")
        if len(request.messages) == 1:
            call = ToolCall(id="1", name="calculate", arguments=json.dumps({{"expression": "2+3"}}))
            return Reply(tool_calls=(call,))
        while (folder / "hang").exists(): time.sleep(0.05)
        return Reply(text="It is 5.")
worker.providers = lambda _: {{n: Scripted(n) for n in ("groq", "claude")}}
worker.run_forever(Settings(_env_file=None, finbuzz_data_dir=folder.parent / "data-link"))
"""


@pytest.fixture
def folder(settings: Settings, tmp_path: Path) -> Path:
    (tmp_path / "data-link").symlink_to(settings.finbuzz_data_dir)
    made = tmp_path / "scripts"
    made.mkdir()
    return made


@pytest.fixture
def start(folder: Path):
    started: list[subprocess.Popen] = []

    def go() -> subprocess.Popen:
        code = CODE.format(src=str(ROOT / "src"), root=str(ROOT), folder=str(folder))
        started.append(subprocess.Popen([sys.executable, "-c", code], env={**os.environ}))
        return started[-1]

    yield go
    for process in started:
        if process.poll() is None:
            process.send_signal(signal.SIGKILL)
        process.wait()


def wait_for(database: Database, user: User, run_id, *wanted: str, seconds: float = 20) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        run = runs.read(database, user, run_id)
        if run["status"] in wanted:
            return run
        time.sleep(0.1)
    raise AssertionError(f"still {run['status']}: {run['reason']}")


def calls(folder: Path) -> list[str]:
    file = folder / "calls"
    return file.read_text().split() if file.exists() else []


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGTERM])
def test_a_stopped_worker_goes_on_without_asking_twice(db, founder, start, folder, how) -> None:
    (folder / "hang").touch()
    first = start()
    run_id = runs.ask(db, founder, "What is 2+3?")
    end = time.monotonic() + 20
    while len(calls(folder)) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    first.send_signal(how)
    first.wait(timeout=10)
    (folder / "hang").unlink()

    start()
    run = wait_for(db, founder, run_id, "done", "failed")

    assert run["result"]["payload"]["text"] == "It is 5."
    # The finished first call is kept. Only the one that was cut off is made again.
    assert calls(folder) == ["groq", "groq", "groq"]
    assert [s["key"] for s in run["steps"]] == ["model:0", "tool:0:0", "model:1", "check:1"]


def test_a_blocked_critical_task_pauses_and_goes_on_when_asked(
    db,
    founder,
    start,
    folder,
    owner: psycopg.Connection,
) -> None:
    (folder / "claude-down").touch()
    first = start()
    run_id = runs.ask(db, founder, "Should I buy Reliance?")
    paused = wait_for(db, founder, run_id, "paused")
    assert "Claude Opus" in paused["reason"]
    assert set(calls(folder)) == {"claude"}, "never handed to a weaker model"

    first.send_signal(signal.SIGKILL)
    first.wait()
    (folder / "claude-down").unlink()
    owner.execute("TRUNCATE provider_state")
    start()
    time.sleep(1)
    assert runs.steer(db, founder, run_id, "resume")

    run = wait_for(db, founder, run_id, "done", "failed")
    assert run["result"]["payload"]["text"] == "There is no data to judge it."


def test_the_job_system_holds_no_question(settings: Settings, db, founder, start) -> None:
    start()
    run_id = runs.ask(db, founder, "What is 2+3 for my zebra account?")
    wait_for(db, founder, run_id, "done")

    with psycopg.connect(settings.jobs_url) as conn:
        tables = conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname = 'dbos'"
        ).fetchall()
        text = "".join(
            json.dumps(conn.execute(f"SELECT t::text FROM {t} t").fetchall()) for (t,) in tables
        )
    assert str(run_id) in text
    assert "zebra" not in text


def test_a_short_database_failure_does_not_lose_a_run(
    settings: Settings, db, founder, start, folder, owner: psycopg.Connection
) -> None:
    (folder / "hang").touch()
    start()
    run_id = runs.ask(db, founder, "What is 2+3?")
    end = time.monotonic() + 20
    while len(calls(folder)) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    owner.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'finbuzz_worker' "
        "AND datname = current_database()"
    )
    (folder / "hang").unlink()
    time.sleep(1)

    # The main program starts a stopped worker again.
    start()
    fresh = Database(settings.worker_url)
    fresh.open()
    run = wait_for(fresh, founder, run_id, "done", "failed", seconds=30)
    fresh.close()

    assert run["status"] == "done"


def test_paused_runs_leave_room_for_other_questions(db, founder, start, folder) -> None:
    (folder / "claude-down").touch()
    start()
    for name in ("Reliance", "Infosys", "TCS", "ITC"):
        wait_for(db, founder, runs.ask(db, founder, f"Should I buy {name}?"), "paused", seconds=40)

    assert wait_for(db, founder, runs.ask(db, founder, "What is 2+3?"), "done")


def test_a_run_stopped_before_the_worker_saw_it_harms_nothing(db, founder, start) -> None:
    stopped = runs.ask(db, founder, "What is 2+2?")
    after = runs.ask(db, founder, "What is 2+3?")
    assert runs.steer(db, founder, stopped, "cancel")
    worker = start()

    assert wait_for(db, founder, after, "done")
    assert wait_for(db, founder, stopped, "cancelled")
    assert worker.poll() is None


def test_a_paused_run_goes_on_by_itself_when_its_time_has_come(
    db, founder, start, folder, owner: psycopg.Connection
) -> None:
    (folder / "claude-down").touch()
    start()
    run_id = runs.ask(db, founder, "Should I buy Reliance?")
    wait_for(db, founder, run_id, "paused")
    (folder / "claude-down").unlink()
    owner.execute("TRUNCATE provider_state")
    owner.execute("UPDATE runs SET resume_at = now()")

    assert wait_for(db, founder, run_id, "done")


def test_a_finished_run_cannot_be_turned_into_a_stopped_one(
    db, founder, start, owner: psycopg.Connection
) -> None:
    start()
    run_id = runs.ask(db, founder, "What is 2+3?")
    wait_for(db, founder, run_id, "done")
    owner.execute("UPDATE runs SET wanted = 'cancel'")
    time.sleep(3)

    assert runs.read(db, founder, run_id)["status"] == "done"


def test_a_failure_is_logged_without_what_was_asked() -> None:
    try:
        raise ValueError("the question was about my zebra account")
    except ValueError:
        record = clean_record("finbuzz", 40, "x.py", 1, "run %s failed", ("7",), sys.exc_info())
    said = logging.Formatter().format(record)

    assert "run 7 failed" in said and "ValueError" in said and "test_worker.py" in said
    assert "zebra" not in said


def test_a_slow_download_never_holds_up_a_question_or_a_small_sum() -> None:
    # Seen on 26 December 2026: a position size waited minutes behind two downloads of prices.
    size, breadth = (
        worker.queue_of("service", s) for s in ("risk.position_size", "market.breadth")
    )
    assert len({size, breadth, worker.queue_of("ask"), worker.queue_of("exam")}) == 4
    assert set(worker.AT_ONCE) == {size, breadth, worker.queue_of("ask"), worker.queue_of("exam")}


def test_every_place_has_a_database_connection_of_its_own() -> None:
    # A run that waits for a download keeps its connection open while it listens.
    assert sum(worker.AT_ONCE.values()) + 2 <= POOL_SIZE

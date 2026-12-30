"""A Finbuzz of its own for the journeys: a new database in /tmp, two accounts, scripted models.

    python frontend/tests/serve.py --port 8733

`founder@example.com` and `ravi@example.com`, password PASSWORD. The database is removed at the end.
It has no worker program: a thread here does every run at once, with data and models that are made
up (what they say: scripts.py). So a journey proves the pages and the engine, never a price or
a model.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import sys
import tempfile
import threading
from contextlib import suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ["FINBUZZ_NO_MODELS"] = "1"

import psycopg  # noqa: E402
import uvicorn  # noqa: E402

from finbuzz.core.config import Settings  # noqa: E402
from finbuzz.core.db import Database  # noqa: E402
from finbuzz.core.identity import create_user  # noqa: E402
from finbuzz.core.setup import prepare  # noqa: E402
from finbuzz.harness import kinds, runs, worker  # noqa: E402
from finbuzz.harness.engine import Run, advance  # noqa: E402
from finbuzz.web.app import create_app  # noqa: E402
from frontend.tests import scripts  # noqa: E402
from tests.app.conftest import PASSWORD, RUN, sweep  # noqa: E402

PEOPLE = ("founder@example.com", "ravi@example.com")
SLOW = "slowly"
"""A question with this word saves four steps, one each half second, so a page can be watched."""


def slowly(run: Run) -> None:
    from finbuzz.harness import live

    for n in range(1, 5):
        live.say(run.db, run.id, f"word {n} ")
        stop.wait(0.5)
        run.note(f"step:{n}", "tool", f"Step {n} of 4", {}, lambda: {"value": 1})


def work(run: Run) -> None:
    (slowly if SLOW in run.row["title"] else kinds.work_of)(run)


stop = threading.Event()


def do_runs(settings: Settings, db: Database) -> None:
    """What harness/worker.py does, without its programs and its memory of open jobs."""

    def start(tenant_id, run_id, *_) -> None:
        models = scripts.models(db, tenant_id, run_id, stop)
        threading.Thread(
            target=advance, args=(db, tenant_id, run_id, models, work), daemon=True
        ).start()

    # At the end the database goes first.
    with (
        suppress(psycopg.OperationalError),
        psycopg.connect(settings.worker_url, autocommit=True) as conn,
    ):
        conn.execute(f"LISTEN {runs.CHANNEL}")
        while not stop.is_set():
            worker.take(conn, start)
            for _ in conn.notifies(timeout=0.5, stop_after=1):
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8733)
    port = parser.parse_args().port
    sweep()
    folder = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    (folder / RUN).write_text(str(os.getpid()))
    if (models := ROOT / "var" / "models").exists():
        (folder / "models").symlink_to(models)
    settings = Settings(_env_file=None, finbuzz_data_dir=folder)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        prepare(settings)
        for email in PEOPLE:
            create_user(settings.owner_url, email, PASSWORD)
        app = create_app(settings)
        db = Database(settings.worker_url)
        db.open()
        threading.Thread(target=do_runs, args=(settings, db), daemon=True).start()
        uvicorn.run(app, port=port, log_level="warning", timeout_graceful_shutdown=1)
    finally:
        stop.set()
        settings.cluster.stop()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()

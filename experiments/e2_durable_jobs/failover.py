"""Kill a worker mid-step, then start a *different* one: another host, or a new version.

Only the version label changes, not the code. Temporal ignores the label, so this run says
nothing about how Temporal treats changed workflow code.

Usage: python failover.py temporal|dbos <address-or-database-url> <workdir>
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE, ADDRESS, WORKDIR = sys.argv[1:4]
sys.argv = [sys.argv[0], ENGINE, ADDRESS, "-", WORKDIR]

import drive  # noqa: E402  (reads sys.argv at import)
import effects  # noqa: E402

PATIENCE = 30
FINISHED = {"temporal": "COMPLETED", "dbos": "SUCCESS"}
UNFINISHED = {"temporal": "RUNNING", "dbos": "PENDING"}


def start_worker(executor: str, version: str, recover: str = "") -> subprocess.Popen:
    env = {**os.environ, "E2_EXECUTOR": executor, "E2_VERSION": version}
    if recover:
        env["E2_RECOVER"] = recover
    proc = subprocess.Popen(
        [sys.executable, str(HERE / f"{ENGINE}_job.py"), ADDRESS],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        text=True,
    )
    if proc.stdout.readline().strip() != "ready":
        raise RuntimeError("worker did not start")
    return proc


MISMATCHES: list[str] = []


async def replaced_by(
    api, label: str, executor: str, version: str, recover: str = "", expect_finished: bool = True
) -> None:
    first = start_worker("host-a", "v1")
    s = drive.spec(hold=4)
    await api.start(s)
    drive.until(lambda: effects.count("effects", f"{s['id']}:charge") == 1, "effect")
    drive.kill(first)
    second = start_worker(executor, version, recover)
    # Poll the status: a blocking get_result would leave a thread that never exits.
    deadline = asyncio.get_running_loop().time() + PATIENCE
    status = await api.status(s)
    while status != FINISHED[ENGINE] and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.5)
        status = await api.status(s)
    drive.kill(second)
    outcome = status if status == FINISHED[ENGINE] else f"not finished after {PATIENCE}s: {status}"
    want = FINISHED[ENGINE] if expect_finished else UNFINISHED[ENGINE]
    if status != want:
        MISMATCHES.append(f"{label}: status {status}, expected exactly {want}")
    steps = drive.tally(s)
    expected_notify = 1 if expect_finished else 0
    if steps["charge"]["effects"] != 1 or steps["notify"]["effects"] != expected_notify:
        MISMATCHES.append(f"{label}: effects {steps}, expected charge 1 and notify {expected_notify}")
    print(json.dumps({"engine": ENGINE, "replacement": label, "status": outcome}), flush=True)


async def main() -> None:
    api = drive.Temporal() if ENGINE == "temporal" else drive.Dbos()
    await api.connect()
    # Temporal finishes by itself; DBOS stays pending until the new host recovers the dead one.
    by_itself = ENGINE == "temporal"
    await replaced_by(api, "another host, same code", "host-b", "v1", expect_finished=by_itself)
    if ENGINE == "dbos":
        await replaced_by(api, "another host that recovers host-a", "host-b", "v1", "host-a")
    # Last: once a v2 worker has registered, DBOS no longer hands new jobs to v1 workers.
    await replaced_by(api, "same host, new version label", "host-a", "v2", expect_finished=by_itself)
    print(json.dumps({"engine": ENGINE, "result": "FAILED" if MISMATCHES else "PASSED", "mismatches": MISMATCHES}))
    if MISMATCHES:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

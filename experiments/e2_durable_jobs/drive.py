"""Run the same failure scenarios against Temporal or DBOS and print what happened.

Usage: python drive.py temporal|dbos <address-or-database-url> <server-pid-or-pgdata> <workdir>
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE, ADDRESS, SERVER, WORKDIR = sys.argv[1:5]


from endpoints import check_endpoint  # noqa: E402

try:
    check_endpoint(ENGINE, ADDRESS)
except ValueError as exc:
    raise SystemExit(f"refusing endpoint: {exc}") from exc
os.environ["E2_EFFECTS_DB"] = str(Path(WORKDIR) / f"effects-{ENGINE}.db")

import effects  # noqa: E402  (reads E2_EFFECTS_DB at import)

WAIT = 60


def start_worker() -> subprocess.Popen:
    with open(Path(WORKDIR) / f"{ENGINE}-worker.log", "a") as log:
        proc = subprocess.Popen(
            [sys.executable, str(HERE / f"{ENGINE}_job.py"), ADDRESS],
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
        )
    if proc.stdout.readline().strip() != "ready":
        raise RuntimeError("worker did not start; see the worker log")
    return proc


def kill(proc: subprocess.Popen) -> None:
    proc.send_signal(signal.SIGKILL)
    proc.wait()


def until(check, label: str) -> float:
    start = time.time()
    while not check():
        if time.time() - start > WAIT:
            raise TimeoutError(label)
        time.sleep(0.05)
    return time.time() - start


def spec(**over) -> dict:
    base = {"id": uuid.uuid4().hex[:8], "hold": 0, "fail_times": 0}
    return {**base, "approval": False, "step_timeout": 10, **over}


class Temporal:
    async def connect(self):
        from temporalio.client import Client

        self.client = await Client.connect(ADDRESS)

    async def start(self, s):
        from temporal_job import QUEUE, Job

        await self.client.start_workflow(Job.run, s, id=s["id"], task_queue=QUEUE)

    async def approve(self, s):
        await self.client.get_workflow_handle(s["id"]).signal("approve")

    async def result(self, s):
        handle = self.client.get_workflow_handle(s["id"])
        return await asyncio.wait_for(handle.result(), WAIT)

    async def cancel(self, s):
        await self.client.get_workflow_handle(s["id"]).cancel()

    async def status(self, s):
        return (await self.client.get_workflow_handle(s["id"]).describe()).status.name


class Dbos:
    async def connect(self):
        from dbos import DBOSClient

        self.client = DBOSClient(system_database_url=ADDRESS)

    async def start(self, s):
        options = {"queue_name": "e2", "workflow_name": "job", "workflow_id": s["id"]}
        self.client.enqueue(options, s)

    async def approve(self, s):
        self.client.send(s["id"], "yes", "approval")

    async def result(self, s):
        handle = self.client.retrieve_workflow(s["id"])
        return await asyncio.wait_for(asyncio.to_thread(handle.get_result), WAIT)

    async def cancel(self, s):
        self.client.cancel_workflow(s["id"])

    async def status(self, s):
        return self.client.retrieve_workflow(s["id"]).get_status().status


def tally(s) -> dict:
    return {
        step: {t: effects.count(t, f"{s['id']}:{step}") for t in ("attempts", "effects")}
        for step in ("charge", "notify")
    }


async def client_only(s: dict) -> None:
    """Start a job from a separate process that exits at once (a disconnecting client)."""
    argv = [sys.executable, __file__, ENGINE, ADDRESS, SERVER, WORKDIR, json.dumps(s)]
    subprocess.run(argv, check=True, timeout=WAIT)


async def submit(api, s: dict) -> None:
    await api.connect()
    await api.start(s)


async def crash_mid_step(api, worker):
    s = spec(hold=4)
    await api.start(s)
    until(lambda: effects.count("effects", f"{s['id']}:charge") == 1, "effect")
    kill(worker)
    restarted = time.time()
    worker = start_worker()
    outcome = await api.result(s)
    return worker, {"result": outcome, "recovery_s": round(time.time() - restarted, 1), **tally(s)}


async def crash_while_waiting(api, worker):
    s = spec(approval=True)
    await api.start(s)
    until(lambda: effects.count("effects", f"{s['id']}:charge") == 1, "effect")
    await asyncio.sleep(1)
    kill(worker)
    await api.approve(s)  # approval arrives while no worker is running
    worker = start_worker()
    return worker, {"result": await api.result(s), **tally(s)}


async def client_disconnects(api, worker):
    s = spec(hold=1)
    await client_only(s)
    return worker, {"result": await api.result(s), **tally(s)}


async def provider_fails_twice(api, worker):
    s = spec(fail_times=2)
    await api.start(s)
    return worker, {"result": await api.result(s), **tally(s)}


async def cancel_while_waiting(api, worker):
    s = spec(approval=True)
    await api.start(s)
    until(lambda: effects.count("effects", f"{s['id']}:charge") == 1, "effect")
    await asyncio.sleep(1)
    await api.cancel(s)
    await asyncio.sleep(3)
    return worker, {"status": await api.status(s), **tally(s)}


ONCE = {"attempts": 1, "effects": 1}
EXPECTED = {
    # charge ran twice but its outside effect happened once: the key made the repeat harmless
    "crash_mid_step": {"charge": {"attempts": 2, "effects": 1}, "notify": ONCE},
    "crash_while_waiting": {"charge": ONCE, "notify": ONCE},
    "client_disconnects": {"charge": ONCE, "notify": ONCE},
    "provider_fails_twice": {"charge": {"attempts": 3, "effects": 1}, "notify": ONCE},
    # cancelled while waiting: the charge happened, the later step never ran
    "cancel_while_waiting": {
        "charge": ONCE,
        "notify": {"attempts": 0, "effects": 0},
    },
}
FINISHED = {"COMPLETED", "SUCCESS"}
CANCELLED = {"CANCELED", "CANCELLED"}


def discrepancies(name: str, report: dict) -> list[str]:
    """What differs from the expected outcome. An error in a scenario counts as a mismatch."""
    if "error" in report:
        return [f"{name}: {report['error']}"]
    found = []
    for step, want in EXPECTED[name].items():
        if report.get(step) != want:
            found.append(f"{name}: {step} was {report.get(step)}, expected {want}")
    if name == "cancel_while_waiting":
        if report.get("status") not in CANCELLED:
            found.append(f"{name}: status {report.get('status')}, expected cancelled")
    elif report.get("result") != "done":
        found.append(f"{name}: result was {report.get('result')!r}, expected 'done'")
    return found


async def main() -> None:
    api = Temporal() if ENGINE == "temporal" else Dbos()
    worker = start_worker()
    await api.connect()
    scenarios = (
        crash_mid_step,
        crash_while_waiting,
        client_disconnects,
        provider_fails_twice,
        cancel_while_waiting,
    )
    mismatches: list[str] = []
    try:
        for scenario in scenarios:
            try:
                worker, report = await scenario(api, worker)
            except Exception as exc:  # an experiment records failures and goes on
                report = {"error": f"{type(exc).__name__}: {exc}"[:200]}
                kill(worker)
                worker = start_worker()
            found = discrepancies(scenario.__name__, report)
            mismatches += found
            print(
                json.dumps(
                    {"engine": ENGINE, "scenario": scenario.__name__, "ok": not found, **report}
                )
            )
        rss = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(worker.pid)], capture_output=True, text=True
        )
        print(json.dumps({"engine": ENGINE, "worker_rss_mb": int(rss.stdout) // 1024}))
    finally:
        kill(worker)
    print(json.dumps({"engine": ENGINE, "result": "FAILED" if mismatches else "PASSED", "mismatches": mismatches}))
    if mismatches:
        sys.exit(1)


if __name__ == "__main__":
    api_class = Temporal if ENGINE == "temporal" else Dbos
    pending = sys.argv[5:]
    asyncio.run(submit(api_class(), json.loads(pending[0])) if pending else main())

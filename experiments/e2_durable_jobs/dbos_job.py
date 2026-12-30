"""DBOS version of the same job, run as a worker process."""

import os
import sys
import threading
import time

import effects
from dbos import DBOS

QUEUE = "e2"


@DBOS.step(retries_allowed=True, max_attempts=5, interval_seconds=0.2)
def call_provider(key: str, hold: float, fail_times: int) -> str:
    effects.apply(key, fail_times)
    time.sleep(hold)  # the effect has happened but the step is not yet recorded
    return key


@DBOS.workflow(name="job")
def job(spec: dict) -> str:
    call_provider(f"{spec['id']}:charge", spec["hold"], spec["fail_times"])
    if spec["approval"] and DBOS.recv("approval", timeout_seconds=120) is None:
        return "approval timed out"
    call_provider(f"{spec['id']}:notify", 0, 0)
    return "done"


if __name__ == "__main__":
    config = {"name": "e2-jobs", "system_database_url": sys.argv[1], "log_level": "WARNING"}
    if "E2_EXECUTOR" in os.environ:  # failover.py: who is recovering, and which code version
        config["executor_id"] = os.environ["E2_EXECUTOR"]
        config["application_version"] = os.environ["E2_VERSION"]
    DBOS(config=config)
    DBOS.launch()
    if "E2_RECOVER" in os.environ:  # take over the jobs of an executor known to be dead
        DBOS.recover_workflows([os.environ["E2_RECOVER"]])
    DBOS.register_queue(QUEUE)
    print("ready", flush=True)
    threading.Event().wait()

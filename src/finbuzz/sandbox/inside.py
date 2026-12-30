"""The first code in the box. Sets limits that cannot be raised again, then starts the script."""

import json
import os
import resource
import runpy
import signal
import sys
import threading
import time

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "job.json"), encoding="utf-8") as file:
    job = json.load(file)
for name, most in job["limits"].items():
    kind = getattr(resource, name)
    hard = resource.getrlimit(kind)[1]
    most = most if hard == resource.RLIM_INFINITY else min(most, hard)
    resource.setrlimit(kind, (most, most))
# The system ends the box after this time even when the program that watches it is gone.
signal.signal(signal.SIGALRM, signal.SIG_DFL)
signal.setitimer(signal.ITIMER_REAL, job["seconds"])


def leave_with_the_parent():
    while os.getppid() == job["parent"]:
        time.sleep(0.5)
    os._exit(1)


if job["program"]:
    os.execv(job["program"], [job["program"], *job["args"]])
threading.Thread(target=leave_with_the_parent, daemon=True).start()
script = os.path.join(here, "in", job["script"])
sys.argv = [script, *job["args"]]
# The folder of the script comes first, as when Python starts it.
sys.path[:0] = [os.path.dirname(script)]
sys.path.append(job["libraries"])
runpy.run_path(script, run_name="__main__")

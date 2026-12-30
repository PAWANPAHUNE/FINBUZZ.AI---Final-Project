"""What a box may leave behind, and what happens to it when the program that made it ends."""

from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from finbuzz import sandbox
from finbuzz.files import reader
from finbuzz.sandbox import box, mac

closed_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason=sandbox.unavailable() or "-")
SRC = str(Path(__file__).resolve().parents[2] / "src")
SMALL = sandbox.Limits(output_mb=2, output_files=20)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def until(done, seconds: float = 15) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.05)
    return bool(done())


UNSEEN = {
    "deleted but open": """
import os, time
for i in range(20):
    f = os.open("t", os.O_CREAT | os.O_RDWR, 0o600); os.unlink("t"); os.write(f, b"x" * 2**20)
time.sleep(1)
""",
    "folder shut later": """
import os, time
os.mkdir("d")
open("d/a", "wb").write(b"x")
os.chmod("d", 0); time.sleep(1)
""",
    "folder written through an open handle": """
import os, time
os.mkdir("d"); d = os.open("d", os.O_RDONLY); os.chmod("d", 0o300)
for i in range(10):
    f = os.open(str(i), os.O_CREAT | os.O_WRONLY, 0o600, dir_fd=d); os.write(f, b"x" * 2**17)
time.sleep(1)
""",
    "folder shut until the end": 'import os; os.mkdir("d"); os.chmod("d", 0)',
}


@closed_box
@pytest.mark.parametrize("way", UNSEEN)
def test_output_that_cannot_be_seen_breaks_the_limit(way: str) -> None:
    ran = sandbox.run(UNSEEN[way], limits=SMALL)

    assert not ran.ok and ran.files == {}, ran
    assert "wrote more than" in ran.reason or "cannot be looked into" in ran.reason


@closed_box
def test_shared_memory_made_in_the_box_is_removed_and_no_other() -> None:
    libc = ctypes.CDLL(None)
    ours, theirs = 0x5276A001, 0x5276A002
    mine = libc.shmget(ours, 4096, 0o1600)
    try:
        ran = sandbox.run(f"import ctypes; print(ctypes.CDLL(None).shmget({theirs}, 4096, 0o1600))")

        assert int(ran.stdout) >= 0, "the test needs a box that can make it"
        assert libc.shmget(theirs, 0, 0) == -1
        assert libc.shmget(ours, 0, 0) == mine
    finally:
        libc.shmctl(mine, 0, None)


@closed_box
def test_when_the_program_stops_its_boxes_stop_with_it() -> None:
    code = f"""
import sys, threading, time
sys.path.insert(0, {SRC!r})
from finbuzz import sandbox
from finbuzz.sandbox import box
threading.Thread(target=sandbox.run, args=("import time; time.sleep(60)",), daemon=True).start()
while not box.running():
    time.sleep(0.05)
print(*box.running(), flush=True)
sandbox.stop()
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)

    pid = int(done.stdout.split()[0])
    assert until(lambda: not alive(pid), 5), done.stderr
    assert not list(Path(tempfile.gettempdir()).glob(f"{box._PREFIX}*-{pid}"))
    assert "Traceback" not in done.stderr


@closed_box
@pytest.mark.parametrize("busy", ["time.sleep(90)", "re.match('(a|a)*b', 'a' * 60)"])
def test_a_box_ends_when_its_program_was_killed(busy: str) -> None:
    code = f"""
import sys, threading, time
sys.path.insert(0, {SRC!r})
from finbuzz import sandbox
from finbuzz.sandbox import box
threading.Thread(target=sandbox.run, args=({f"import re, time; {busy}"!r}, (), None, 3)).start()
while not box.running():
    time.sleep(0.05)
print(*box.running(), flush=True)
time.sleep(60)
"""
    program = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    pid = int(program.stdout.readline())
    time.sleep(0.5)
    program.send_signal(signal.SIGKILL)
    program.wait()
    program.stdout.close()

    assert until(lambda: not alive(pid)), "the box outlived its program"
    left = Path(tempfile.gettempdir()).glob(f"{box._PREFIX}{program.pid}-*")
    assert sandbox.sweep() >= 1 and not [p for p in left if p.exists()]


def _left(folder: Path, child: subprocess.Popen, started: int) -> Path:
    dead = subprocess.Popen([sys.executable, "-c", ""])
    dead.wait()
    made = folder / f"{box._PREFIX}{dead.pid}-x"
    made.mkdir()
    (made / box._RECORD).write_text(json.dumps({"pid": child.pid, "started": started}))
    return made


@closed_box
@pytest.mark.parametrize("is_ours", [True, False])
def test_the_sweep_ends_only_what_it_can_prove_is_ours(monkeypatch, tmp_path, is_ours) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        started = mac.usage(child.pid).started
        made = _left(tmp_path, child, started if is_ours else started - 1)

        assert sandbox.sweep() == 1
        assert not made.exists()
        if is_ours:
            assert child.wait(5) == -signal.SIGKILL
        else:
            time.sleep(0.2)
            assert child.poll() is None
    finally:
        child.kill()
        child.wait()


@closed_box
def test_the_sweep_leaves_the_boxes_of_a_working_program(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    started = threading.Thread(target=sandbox.run, args=("import time; time.sleep(1.5)",))
    started.start()
    assert until(box.running)

    assert sandbox.sweep() == 0 and box.running()
    started.join()


@pytest.mark.skipif(not reader.can_read_pictures(), reason="no tesseract on this computer")
def test_the_text_recogniser_reads_only_its_own_packages() -> None:
    program = reader._recogniser()
    looker = sandbox.Program("/bin/ls", program.places, program.links)

    for place in ("/opt/homebrew/etc", "/opt/homebrew/var", "/opt/homebrew/Cellar/openssl@3"):
        ran = sandbox.run("", [place], program=looker)
        assert not ran.ok and ran.stdout == "", place

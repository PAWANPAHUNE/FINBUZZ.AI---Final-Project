"""One closed box for one run: no network, no keys, no other program, one folder to write in.

On a Mac the system's own sandbox enforces this (profile.sb); time, memory and the size of the
output are watched from outside. It is a strong guard for code from a file or a model. It is not a
separate computer: a fault in macOS itself could break it.

One known gap: macOS cannot refuse the old System V calls (profile.sb). Shared memory that a script
makes is removed after the run. Semaphores and message queues carry no creator, so what a script
leaves of those stays until the next restart of the Mac.
"""

from __future__ import annotations

import contextlib
import json
import os
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path, PurePosixPath

from finbuzz.sandbox import mac

SANDBOX = "/usr/bin/sandbox-exec"
IN = "../in"
"""Where a script finds its input files. It starts in the output folder."""
_HERE = Path(__file__).parent
_PREFIX = "finbuzz-box-"
_SCRATCH = ".scratch"
_LOOK_SECONDS = 0.05
_READ = 65_536
_DEEP = 200
_RECORD = "running.json"
"""Which process runs in this box. A script cannot write it."""
_REWRITES = 3
"""A file may be written again, so more may pass through than may stay."""
_GRACE = 5
_PARKED = 30
_live: dict[Path, subprocess.Popen] = {}
_stopping = threading.Event()


@dataclass(frozen=True)
class Limits:
    memory_mb: int = 1024
    output_mb: int = 50
    output_files: int = 500
    text_bytes: int = 2_000_000
    """The most that is kept of what the script prints."""


@dataclass(frozen=True)
class Program:
    """An installed program to run instead of a script, such as the text recogniser."""

    path: str
    places: tuple[str, ...]
    """The folders with its libraries and data, which it may read."""
    links: str
    """The folder with the links to those libraries. The links may be followed, no file read."""


@dataclass(frozen=True)
class Ran:
    ok: bool
    stdout: str = ""
    stderr: str = ""
    files: dict[str, bytes] = field(default_factory=dict)
    reason: str = ""
    """Why it is not ok, in plain words."""
    code: int | None = None
    left_out: tuple[str, ...] = ()
    """Links and other things in the output folder that are not normal files."""


def unavailable() -> str:
    """Why nothing can be run here, or an empty text."""
    if sys.platform != "darwin":
        return (
            "the closed box is built for macOS only. On Linux it would need bubblewrap, "
            "which is not set up, so files and scripts are not opened"
        )
    return "" if os.path.exists(SANDBOX) else "macOS's sandbox-exec is missing on this computer"


def run(
    code_or_script: str, args: Sequence[str] = (), files: Mapping[str, bytes] | None = None,
    timeout: float = 60, *, limits: Limits | None = None, program: Program | None = None,
) -> Ran:  # fmt: skip
    """Runs Python code, or the script with that name in `files`.

    The script starts in an empty output folder and finds `files` in `IN`. Whatever it leaves in the
    output folder comes back in `files`. Nothing of the box is kept.
    """
    limits = limits or Limits()
    if problem := unavailable():
        return Ran(False, reason=problem)
    box = Path(tempfile.mkdtemp(prefix=f"{_PREFIX}{os.getpid()}-")).resolve()
    try:
        _fill(box, code_or_script, args, files or {}, timeout, limits, program)
        return _watch(box, _command(box, program), timeout, limits)
    finally:
        _remove(box)


def running() -> list[int]:
    return [p.pid for p in list(_live.values())]


def stop() -> None:
    """Ends every box and removes its folder. For a program that is about to end itself.

    A run that waits for its box does not come back with a failure: it is simply unfinished.
    """
    _stopping.set()
    for box, process in list(_live.items()):
        process.kill()
        process.wait()
        with contextlib.suppress(FileNotFoundError):
            _remove(box)


def sweep() -> int:
    """Removes boxes whose program is gone, for example after a power cut, and ends what still runs
    in them."""
    gone = 0
    for box in Path(tempfile.gettempdir()).glob(f"{_PREFIX}*"):
        owner = box.name.removeprefix(_PREFIX).split("-")[0]
        if owner.isdigit() and not _alive(int(owner)):
            _end(box)
            with contextlib.suppress(FileNotFoundError):  # Another program cleans up as well.
                _remove(box)
                gone += 1
    return gone


def _end(box: Path) -> None:
    """Kills only the process that the box recorded. Its id may belong to another one by now."""
    try:
        record = json.loads((box / _RECORD).read_text())
        pid, started = int(record["pid"]), int(record["started"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    if started and mac.usage(pid).started == started:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        mac.drop_shared_memory(pid)


# Before the run


def _fill(
    box: Path, code_or_script: str, args: Sequence[str], files: Mapping[str, bytes],
    timeout: float, limits: Limits, program: Program | None,
) -> None:  # fmt: skip
    (box / "in").mkdir()
    (box / "out" / _SCRATCH).mkdir(parents=True)
    for name, content in files.items():
        _put(box / "in", name, content)
    script = code_or_script
    if script not in files:
        script = "_main.py"
        _put(box / "in", script, code_or_script.encode())
    size = limits.output_mb * 2**20
    job = {
        "script": script, "args": [str(a) for a in args], "libraries": _libraries(),
        "program": program.path if program else "", "parent": os.getpid(),
        "seconds": timeout + _GRACE,
        "limits": {
            "RLIMIT_CORE": 0, "RLIMIT_NPROC": 0, "RLIMIT_NOFILE": 256, "RLIMIT_FSIZE": size,
            # Several cores may work at once. This only stops a script whose watcher has died.
            "RLIMIT_CPU": int(timeout * (os.cpu_count() or 1)) + 1,
        },
    }  # fmt: skip
    (box / "job.json").write_text(json.dumps(job), encoding="utf-8")
    shutil.copyfile(_HERE / "inside.py", box / "inside.py")


def _put(folder: Path, name: str, content: bytes) -> None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts or "\0" in name:
        raise ValueError("a file for the box needs a simple relative name")
    target = folder.joinpath(*path.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


@cache
def _python() -> str:
    return os.path.realpath(sys.executable)


@cache
def _libraries() -> str:
    return os.path.realpath(sysconfig.get_path("purelib"))


def _command(box: Path, program: Program | None) -> list[str]:
    runtime = os.path.realpath(sys.base_prefix)
    places = {
        "PYTHON": _python(), "RUNTIME": runtime, "LIBRARIES": _libraries(),
        "PROGRAM": program.path if program else _python(),
        "BOX": str(box), "OUT": str(box / "out"),
    }  # fmt: skip
    more = program.places if program else ()
    places |= {f"PLACE{n}": os.path.realpath(p) for n, p in enumerate(more)}
    profile = (_HERE / "profile.sb").read_text(encoding="utf-8") + "".join(
        f'(allow file-read* file-map-executable (subpath (param "PLACE{n}")))\n'
        f'(allow file-read-metadata (path-ancestors (param "PLACE{n}")))\n'
        for n in range(len(more))
    )
    if program:
        places["LINKS"] = program.links
        profile += '(allow file-read-metadata (path-ancestors (param "LINKS")))\n'
        profile += '(allow file-read-metadata (subpath (param "LINKS")))\n'
    named = [part for name, value in places.items() for part in ("-D", f"{name}={value}")]
    start = [_python(), "-I", "-B", "-X", "utf8", str(box / "inside.py")]
    return [SANDBOX, *named, "-p", profile, *start]


def _environment(box: Path) -> dict[str, str]:
    scratch = str(box / "out" / _SCRATCH)
    return {"HOME": scratch, "TMPDIR": scratch, "LANG": "en_US.UTF-8", "PATH": ""}


# During the run


def _watch(box: Path, command: list[str], timeout: float, limits: Limits) -> Ran:
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=box / "out", env=_environment(box), start_new_session=True,
    )  # fmt: skip
    _live[box] = process
    record = {"pid": process.pid, "started": mac.usage(process.pid).started}
    (box / _RECORD).write_text(json.dumps(record), encoding="utf-8")
    said = {process.stdout: bytearray(), process.stderr: bytearray()}
    end = time.monotonic() + timeout
    problem = ""
    try:
        with selectors.DefaultSelector() as ready:
            for pipe in said:
                ready.register(pipe, selectors.EVENT_READ)
            while not problem and (ready.get_map() or process.poll() is None):
                _listen(ready, said)
                problem = _broken_limit(process, box, end, timeout, limits, said)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        for pipe in said:
            pipe.close()
        _live.pop(box, None)
        mac.drop_shared_memory(process.pid)
        if _stopping.is_set():
            time.sleep(_PARKED)
    # It may have written more between the last look and its end.
    problem = problem or _too_much(box, limits)
    out, errors = (bytes(b).decode("utf-8", "replace") for b in said.values())
    if problem:
        return Ran(False, out, errors, reason=problem, code=process.returncode)
    found, left_out = _collect(box / "out")
    code = process.returncode
    why = "" if code == 0 else f"the script stopped with code {code}"
    return Ran(code == 0, out, errors, found, why, code, left_out)


def _listen(ready: selectors.BaseSelector, said: dict) -> None:
    if not ready.get_map():
        time.sleep(_LOOK_SECONDS)
        return
    for key, _ in ready.select(_LOOK_SECONDS):
        if part := os.read(key.fd, _READ):
            said[key.fileobj] += part
        else:
            ready.unregister(key.fileobj)


def _broken_limit(
    process: subprocess.Popen, box: Path, end: float, timeout: float, limits: Limits, said: dict
) -> str:
    if time.monotonic() > end:
        return f"it took longer than {timeout:g} seconds"
    if sum(map(len, said.values())) > limits.text_bytes:
        return "it printed too much text"
    used = mac.usage(process.pid)
    if used.footprint > limits.memory_mb * 2**20:
        return f"it used more than {limits.memory_mb} MB of memory"
    if used.written > limits.output_mb * 2**20 * _REWRITES:
        return f"it wrote more than {limits.output_mb} MB"
    return _too_much(box, limits)


def _too_much(box: Path, limits: Limits) -> str:
    size = 0
    try:
        for count, entry in enumerate(_walk(box / "out")):
            if count > limits.output_files:
                return f"it made more than {limits.output_files} files"
            size += _size(entry)
            if size > limits.output_mb * 2**20:
                return f"it wrote more than {limits.output_mb} MB"
    except PermissionError:
        return "it made a folder that cannot be looked into"
    return ""


def _size(entry: os.DirEntry) -> int:
    try:
        return entry.stat(follow_symlinks=False).st_size
    except OSError:  # Removed since it was listed.
        return 0


# After the run


def _walk(folder: Path) -> Iterator[os.DirEntry]:
    """Everything below, links as links. A folder that was shut raises PermissionError."""
    waiting = [str(folder)]
    while waiting:
        try:
            entries = list(os.scandir(waiting.pop()))
        except PermissionError:
            raise
        except OSError:  # Removed, or nested deeper than a path can be long.
            continue
        for entry in entries:
            yield entry
            if entry.is_dir(follow_symlinks=False):
                waiting.append(entry.path)


def _collect(out: Path) -> tuple[dict[str, bytes], tuple[str, ...]]:
    found, left_out = {}, []
    for entry in _walk(out):
        name = os.path.relpath(entry.path, out)
        if name.split("/")[0] == _SCRATCH or entry.is_dir(follow_symlinks=False):
            continue
        content = _read(entry.path)
        if content is None:
            left_out.append(name)
        else:
            found[name] = content
    return dict(sorted(found.items())), tuple(sorted(left_out))


def _read(path: str) -> bytes | None:
    """Only a normal file. A link could lead anywhere, and a pipe would wait for ever."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
            return file.read() if stat.S_ISREG(os.fstat(file.fileno()).st_mode) else None
    except OSError:
        return None


def _remove(box: Path) -> None:
    """Also removes what a script locked, and folders nested deeper than a path can be long."""
    moved = 0
    waiting = [str(box)]
    while waiting:
        for entry in list(os.scandir(waiting.pop())):
            if hasattr(os, "lchflags"):
                os.lchflags(entry.path, 0)
            if not entry.is_dir(follow_symlinks=False):
                continue
            path = entry.path
            os.chmod(path, 0o700)
            if len(path) > len(str(box)) + _DEEP:
                moved += 1
                path = f"{box}/{box.name}-{moved}"
                os.rename(entry.path, path)
            waiting.append(path)
    shutil.rmtree(box)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

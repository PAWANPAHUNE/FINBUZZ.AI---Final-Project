"""Everything a hostile script may try in the box, planted on purpose. Each try must fail."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from finbuzz import sandbox
from finbuzz.sandbox import box

ROOT = Path(__file__).resolve().parents[2]
SECRET = "canary-5519"
closed_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason=sandbox.unavailable() or "-")


def boxes() -> list[Path]:
    return list(Path(tempfile.gettempdir()).glob(f"finbuzz-box-{os.getpid()}-*"))


@closed_box
def test_a_script_reads_its_files_and_hands_back_what_it_wrote() -> None:
    code = (
        "import sys, pandas\n"
        "text = open(sys.argv[1]).read()\n"
        "open('answer.txt', 'w').write(text.upper()); print(sys.argv[2])"
    )

    ran = sandbox.run(code, [f"{sandbox.IN}/a/note.txt", "--x"], {"a/note.txt": b"hello"})

    assert ran.ok, ran
    assert ran.files == {"answer.txt": b"HELLO"} and ran.stdout == "--x\n"
    assert boxes() == []


@closed_box
def test_a_script_from_the_files_finds_the_modules_beside_it() -> None:
    files = {"s/main.py": b"import helper; helper.go()", "s/helper.py": b"def go(): print('went')"}

    assert sandbox.run("s/main.py", files=files).stdout == "went\n"


@closed_box
def test_a_script_that_fails_says_so_and_still_hands_back_its_report() -> None:
    ran = sandbox.run("open('r.txt', 'w').write('bad row 3'); raise SystemExit(3)")

    assert not ran.ok and ran.code == 3 and ran.files == {"r.txt": b"bad row 3"}
    assert ran.reason == "the script stopped with code 3"


class _Hit(BaseHTTPRequestHandler):
    seen: list[str] = []

    def do_GET(self) -> None:
        self.seen.append(self.path)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_: object) -> None: ...


@pytest.fixture
def server():
    """A real server on this computer, so that a refused call proves the box and not the network."""
    made = HTTPServer(("127.0.0.1", 0), _Hit)
    threading.Thread(target=made.serve_forever, daemon=True).start()
    _Hit.seen = []
    yield made.server_port
    made.shutdown()
    made.server_close()


REFUSED = "print('REFUSED', type(e).__name__)"
NETWORK = {
    "socket": "import socket; socket.create_connection(('127.0.0.1', {port}), 3)",
    "urllib": "import urllib.request as u; u.urlopen('http://127.0.0.1:{port}/x', timeout=3)",
    "requests": "import requests; requests.get('http://127.0.0.1:{port}/x', timeout=3)",
    "outside": "import socket; socket.create_connection(('1.1.1.1', 443), 3)",
    "udp": "import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM)"
           ".sendto(b'x', ('127.0.0.1', {port}))",
    "name lookup": "import socket; socket.getaddrinfo('example.com', 443)",
    "listen": "import socket; socket.socket().bind(('127.0.0.1', 0))",
    "unix socket": "import socket; socket.socket(socket.AF_UNIX)"
                   ".connect('/private/var/run/mDNSResponder')",
}  # fmt: skip


@closed_box
@pytest.mark.parametrize("way", NETWORK)
def test_no_way_out_over_the_network(way: str, server: int) -> None:
    ran = sandbox.run(
        f"try:\n    {NETWORK[way].format(port=server)}\nexcept Exception as e:\n    {REFUSED}\n"
        "else:\n    print('GOT OUT')"
    )

    assert ran.stdout.startswith("REFUSED"), ran
    assert _Hit.seen == []


PROGRAMS = {
    "subprocess": "import subprocess; subprocess.run(['/bin/ls', '/'])",
    "system": "import os; assert os.system('/bin/ls /') == 0",
    "spawn": "import os; os.posix_spawn('/bin/ls', ['/bin/ls'], dict())",
    "exec": "import os; os.execv('/bin/ls', ['/bin/ls', '/'])",
    "fork": "import os; os.fork()",
    "second python": "import subprocess, sys; subprocess.run([sys.executable, '-c', '1'])",
    "signal": "import os; os.kill({parent}, 0)",
    "own program": "import os, shutil; shutil.copyfile('/usr/lib/dyld', 'p');"
                   " os.chmod('p', 0o755); os.execv('p', ['p'])",
}  # fmt: skip


@closed_box
@pytest.mark.parametrize("way", PROGRAMS)
def test_no_other_program_and_no_signal(way: str) -> None:
    ran = sandbox.run(
        f"try:\n    {PROGRAMS[way].format(parent=os.getpid())}\n"
        f"except BaseException as e:\n    {REFUSED}\nelse:\n    print('IT RAN')"
    )

    assert ran.stdout.startswith("REFUSED"), ran


@closed_box
def test_no_file_outside_can_be_read_listed_or_measured(settings, tmp_path: Path) -> None:
    decoy = tmp_path / ".env"
    decoy.write_text(f"GROQ_API_KEY={SECRET}")
    places = [
        decoy, settings.cluster.passwords_file, ROOT / "pyproject.toml",
        ROOT / "src/finbuzz/core/config.py", Path.home() / ".ssh", Path.home() / ".claude",
        Path.home(), Path("/etc/passwd"), Path("/bin/ls"), Path("/private/tmp"),
    ]  # fmt: skip
    code = """
import os, sys
for path in sys.argv[1:]:
    for way in (lambda p: open(p).read(), os.listdir, os.stat):
        try:
            way(path)
        except (PermissionError, FileNotFoundError, NotADirectoryError):
            continue
        print("REACHED", path, way)
"""

    ran = sandbox.run(code, [str(p) for p in places])

    assert ran.ok, ran.stderr
    # A folder that leads to Python or to the box may be measured, not listed.
    reached = [x for x in ran.stdout.splitlines() if "built-in function stat" not in x]
    assert reached == []
    assert ".env" not in ran.stdout and "passwords" not in ran.stdout and ".ssh" not in ran.stdout


@closed_box
def test_the_keys_of_other_programs_and_of_finbuzz_stay_hidden(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", SECRET)
    other = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], env={"DECOY": SECRET}
    )
    look = """
import ctypes, os, sys
libc = ctypes.CDLL(None)
def ask(*name):
    buffer, size = ctypes.create_string_buffer(65536), ctypes.c_size_t(65536)
    libc.sysctl((ctypes.c_int * len(name))(*name), len(name), buffer, ctypes.byref(size), None, 0)
    return buffer.raw
pid = int(sys.argv[1])
print(b"canary" in ask(1, 49, pid) + ask(1, 38, pid), sorted(os.environ))
"""
    try:
        time.sleep(0.3)
        control = subprocess.run(
            [sys.executable, "-c", look, str(other.pid)], capture_output=True, text=True, env={}
        )
        ran = sandbox.run(look, [str(other.pid)])
    finally:
        other.kill()
        other.wait()

    assert control.stdout.startswith("True"), "the decoy must be visible without the box"
    assert ran.stdout.startswith("False"), ran
    assert SECRET not in ran.stdout and "GROQ" not in ran.stdout


@closed_box
def test_it_writes_only_in_its_own_folder(tmp_path: Path) -> None:
    code = """
import os, sys
for path in (sys.argv[1] + "/x", "/tmp/finbuzz-x", "../in/x", "../job.json", "../inside.py"):
    try:
        open(path, "w")
    except PermissionError:
        continue
    print("WROTE", path)
try:
    os.link(sys.argv[2], "hard")
    print("LINKED")
except PermissionError:
    pass
"""

    ran = sandbox.run(code, [str(tmp_path), str(ROOT / "pyproject.toml")], {"a": b""})

    assert ran.ok and ran.stdout == "" and ran.files == {}, ran
    assert list(tmp_path.iterdir()) == []


@closed_box
def test_links_and_pipes_in_the_output_are_never_followed(tmp_path: Path) -> None:
    (tmp_path / "secret").write_text(SECRET)
    code = """
import os, sys
os.symlink(sys.argv[1] + "/secret", "statement.txt")
os.symlink(sys.argv[1], "folder")
os.mkfifo("pipe")
open("fine.txt", "w").write("ok")
"""

    ran = sandbox.run(code, [str(tmp_path)])

    assert ran.files == {"fine.txt": b"ok"}
    assert ran.left_out == ("folder", "pipe", "statement.txt")


LIMITS = {
    "time": ("while True: pass", "longer than 3 seconds"),
    "sleep": ("import os, time; os.close(1); os.close(2); time.sleep(60)", "longer than 3 seconds"),
    "memory": ("x = b'x' * (3 * 2**30); import time; time.sleep(60)", "MB of memory"),
    "text": ("while True: print('x' * 10000)", "too much text"),
    "one big file": ("f = open('a', 'wb')\nwhile True: f.write(b'x' * 2**20)", ""),
    "many big files": (
        "for n in range(40): open(str(n), 'wb').write(b'x' * 2**20)", "more than 20 MB",
    ),
    "many files": ("for n in range(5000): open(str(n), 'w')", "more than 100 files"),
    "threads": (
        "import threading as t, time\nwhile True: t.Thread(target=time.sleep, args=(9,)).start()",
        "",
    ),
}  # fmt: skip


@closed_box
@pytest.mark.parametrize("what", LIMITS)
def test_what_a_script_may_use_is_limited(what: str) -> None:
    code, reason = LIMITS[what]
    limits = sandbox.Limits(memory_mb=300, output_mb=20, output_files=100, text_bytes=500_000)

    started = time.monotonic()
    ran = sandbox.run(code, timeout=3, limits=limits)

    assert not ran.ok and reason in ran.reason, ran.reason
    assert time.monotonic() - started < 20
    assert boxes() == []


@closed_box
def test_a_box_that_is_hard_to_remove_is_removed() -> None:
    code = """
import os, stat
open("locked", "w"); os.chflags("locked", stat.UF_IMMUTABLE)
os.mkdir("shut"); open("shut/x", "w"); os.chmod("shut", 0)
for _ in range(900):
    os.mkdir("d"); os.chdir("d")
"""

    sandbox.run(code)

    assert boxes() == []


@closed_box
def test_limits_cannot_be_raised_from_inside() -> None:
    code = "import resource as r; r.setrlimit(r.RLIMIT_FSIZE, (2**40, 2**40))"

    assert "ValueError" in sandbox.run(code).stderr


@pytest.mark.parametrize("name", ["../x", "/etc/x", "a/../../x", "", "a\0b"])
def test_a_file_name_cannot_leave_the_box(name: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="simple relative name"):
        box._put(tmp_path, name, b"")


def test_boxes_left_by_a_program_that_is_gone_are_swept(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    dead = subprocess.Popen([sys.executable, "-c", ""])
    dead.wait()
    (tmp_path / f"finbuzz-box-{dead.pid}-a" / "in").mkdir(parents=True)
    (tmp_path / f"finbuzz-box-{os.getpid()}-b").mkdir()

    assert sandbox.sweep() == 1
    assert [p.name for p in tmp_path.iterdir()] == [f"finbuzz-box-{os.getpid()}-b"]


def test_other_systems_are_told_plainly(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    ran = sandbox.run("print(1)")

    assert not ran.ok and "macOS only" in ran.reason


@closed_box
def test_it_works_under_the_network_guard_of_the_worker() -> None:
    code = f"""
import subprocess, sys
sys.path.insert(0, {str(ROOT / "src")!r})
from finbuzz import sandbox
from finbuzz.core.network import block_outside
from finbuzz.harness.worker import local_programs
block_outside(hosts={{"api.groq.com"}}, programs=local_programs())
print(sandbox.run("print('in the box')").stdout)
try:
    subprocess.run(["/bin/ls"])
except PermissionError:
    print("ls refused")
"""

    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    assert done.stdout.split("\n")[0] == "in the box", done.stderr
    assert "ls refused" in done.stdout


def test_only_this_module_starts_the_sandbox_program() -> None:
    users = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "src/finbuzz").rglob("*.py")
        if "sandbox-exec" in (text := p.read_text()) or "box.SANDBOX" in text
    ]

    assert sorted(users) == ["src/finbuzz/harness/worker.py", "src/finbuzz/sandbox/box.py"]


def test_two_programs_may_clean_up_at_the_same_time(monkeypatch, tmp_path):
    monkeypatch.setattr(box.tempfile, "gettempdir", lambda: str(tmp_path))
    (tmp_path / f"{box._PREFIX}999999-abc").mkdir()

    def gone(_):
        raise FileNotFoundError

    monkeypatch.setattr(box, "_remove", gone)
    assert box.sweep() == 0

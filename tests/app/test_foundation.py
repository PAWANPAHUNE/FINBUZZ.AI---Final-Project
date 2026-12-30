from __future__ import annotations

import ast
import subprocess
import sys
from collections.abc import Collection
from pathlib import Path

import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.core.migrate import MigrationChanged, migrate

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/finbuzz"
# Who may import whom (docs/architecture/system-design.md section 2).
ALLOWED = {
    "core": {"core"},
    "capabilities": {"core", "capabilities"},
    "models": {"core", "models"},
    "memory": {"core", "models", "memory"},
    "sandbox": {"sandbox"},
    "files": {"core", "data", "sandbox", "files"},
    "upstream": {"core", "sandbox", "upstream"},
    "harness": {"core", "capabilities", "models", "memory", "files", "sandbox", "harness"},
    "evals": {"core", "models", "harness", "evals"},
    "finance": {"finance"},
    "data": {"core", "data"},
    "services": {
        "core",
        "capabilities",
        "models",
        "memory",
        "harness",
        "data",
        "files",
        "finance",
        "upstream",
        "agents",
        "gym",
        "skills",
        "quant",
        "services",
    },
    "quant": {"core", "data", "finance", "quant"},
    "improve": {"core", "models", "harness", "evals", "improve"},
    "agents": {"memory", "models", "agents"},
    "skills": {"core", "models", "improve", "upstream", "skills"},
    "gym": {
        "core",
        "data",
        "models",
        "memory",
        "harness",
        "sandbox",
        "agents",
        "skills",
        "gym",
    },
}

CONTRACT = {
    "quant": {
        "services.kit",
        "services.words",
        "services.risk",
        "services.saving",
        "harness.approvals",
    },
    "agents": {"services.kit"},
    "skills": {"services.registry"},
    "gym": {
        "services.kit",
        "services.registry",
        "services.run",
        "services.words",
        "services.data_rule",
    },
    "harness": {
        "data.rulebook",
        "services.kit",
        "services.registry",
        "services.saving",
        "services.words",
        "data.contracts",
    },
}
"""What a layer below the services may know of them: how one is described, found, run and shown.
Never a service itself. The strategy tester also uses the charges and session counts of
`services.risk`, so that a test and the page for charges can never disagree, and the day and the
plain rows of `services.saving`, by which every record is kept.
A ticket of the practice account asks for a yes: `harness.approvals`.
The tools of a question run a few services by their name in the registry, at the moment of the
question, and read the official texts in `data.rulebook`. The Gym asks `services.data_rule` which
service answers a question about a rule."""


def imported(code: str, contract: Collection[str] = ()) -> set[str]:
    """The modules a file imports, by first name. What the contract names is left out."""
    nodes = list(ast.walk(ast.parse(code)))
    froms = [n for n in nodes if isinstance(n, ast.ImportFrom) and n.module]
    names = [f"{n.module}.{a.name}" for n in froms for a in n.names]
    names += [a.name for n in nodes if isinstance(n, ast.Import) for a in n.names]
    parts = [m.split(".")[1:3] for m in names if m.startswith("finbuzz.")]
    return {p[0] for p in parts if ".".join(p) not in contract}


@pytest.mark.parametrize("module", ALLOWED)
def test_a_module_imports_only_what_it_may(module: str) -> None:
    contract = CONTRACT.get(module, ())
    files = (SRC / module).rglob("*.py")
    broken = {p.name: imported(p.read_text(), contract) - ALLOWED[module] for p in files}

    assert {k: v for k, v in broken.items() if v} == {}


@pytest.mark.parametrize(
    "code",
    ["from finbuzz.services.sums import loan", "from finbuzz.services import sums",
     "from finbuzz.web import app", "from finbuzz import web", "import finbuzz.services.sums"],
)  # fmt: skip
def test_the_gym_reaches_a_service_only_through_the_contract(code: str) -> None:
    assert imported(code, CONTRACT["gym"]) - ALLOWED["gym"]
    assert not imported("from finbuzz.services import run", CONTRACT["gym"])


def run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
        env={"PYTHONPATH": str(ROOT / "src")}, check=False,
    )  # fmt: skip


@pytest.mark.parametrize(
    "call",
    ["socket.create_connection(('1.1.1.1', 443), 2)",
     "socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('1.1.1.1', 53))",
     "socket.getaddrinfo('example.com', 443)",
     "socket.gethostbyname('example.com')",
     "socket.gethostbyname_ex('example.com')",
     "socket.gethostbyaddr('1.1.1.1')",
     "socket.getnameinfo(('1.1.1.1', 443), 0)",
     "urllib.request.urlopen('http://example.com', timeout=2)",
     "subprocess.run(['true'])"],
)  # fmt: skip
def test_an_outside_call_is_stopped_by_default(call: str) -> None:
    code = (
        "import socket, subprocess, urllib.request\n"
        "from finbuzz.core.network import block_outside\n"
        f"block_outside()\n{call}\n"
    )

    assert "OutsideCallBlocked" in run(code).stderr


def test_only_the_named_host_and_program_are_let_through() -> None:
    code = (
        "import socket, subprocess\n"
        "real = socket.getaddrinfo\n"
        "socket.getaddrinfo = lambda h, *a, **k: [(2, 1, 6, '', ('192.0.2.7', 443))]\n"
        "from finbuzz.core.network import OutsideCallBlocked, block_outside\n"
        "block_outside({'allowed.test'}, {'/bin/echo'})\n"
        "block_outside({'late.test'}, {'/bin/ls'})\n"
        "def outcome(call):\n"
        "    try:\n"
        "        call()\n"
        "    except OutsideCallBlocked:\n"
        "        return 'blocked'\n"
        "    except OSError:\n"
        "        return 'tried'\n"
        "    return 'done'\n"
        "def connect(ip):\n"
        "    s = socket.socket()\n"
        "    s.settimeout(0.2)\n"
        "    s.connect((ip, 443))\n"
        "print(outcome(lambda: connect('192.0.2.7')))\n"
        "socket.getaddrinfo('allowed.test', 443)\n"
        "print(outcome(lambda: connect('192.0.2.7')), outcome(lambda: connect('192.0.2.8')))\n"
        "print(outcome(lambda: real('late.test', 443)))\n"
        "print(outcome(lambda: subprocess.run(['/bin/echo'], stdout=-3)))\n"
        "print(outcome(lambda: subprocess.run(['/bin/ls'])))\n"
    )

    assert run(code).stdout.split() == [
        "blocked", "tried", "blocked", "blocked", "done", "blocked",
    ]  # fmt: skip


def test_the_blocker_lets_this_computer_through() -> None:
    code = (
        "import socket\nfrom finbuzz.core.network import block_outside\nblock_outside()\n"
        "s = socket.create_server(('127.0.0.1', 0))\n"
        "socket.create_connection(s.getsockname(), 2)\nprint('ok')\n"
    )

    assert run(code).stdout == "ok\n"


def test_migrations_run_once_and_notice_an_edited_file(settings: Settings, tmp_path: Path) -> None:
    assert migrate(settings.owner_url) == []
    name = "0001_foundation.sql"
    for file in (ROOT / "migrations").glob("*.sql"):
        (tmp_path / file.name).write_text(file.read_text())
    (tmp_path / name).write_text("SELECT 1;")

    with pytest.raises(MigrationChanged, match=name):
        migrate(settings.owner_url, tmp_path)


def test_a_missing_migration_is_noticed(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(MigrationChanged, match="missing"):
        migrate(settings.owner_url, tmp_path)


def test_the_environment_cannot_move_the_database_elsewhere(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.1")
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "2")

    for address in (settings.owner_url, settings.app_url, settings.worker_url):
        with psycopg.connect(address) as conn:
            assert conn.info.host == str(settings.cluster.socket_dir)


def test_the_app_and_the_worker_are_bound_by_the_rules(settings: Settings) -> None:
    with psycopg.connect(settings.owner_url) as conn:
        rows = conn.execute(
            "SELECT rolname, rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb "
            "FROM pg_roles WHERE rolname IN ('finbuzz_app', 'finbuzz_worker')"
        ).fetchall()

    assert dict(rows) == {"finbuzz_app": False, "finbuzz_worker": False}


def test_a_failed_migration_leaves_nothing_behind(settings: Settings, tmp_path: Path) -> None:
    for file in (ROOT / "migrations").glob("*.sql"):
        (tmp_path / file.name).write_text(file.read_text())
    (tmp_path / "9999_bad.sql").write_text("CREATE TABLE half_done (); SELECT broken;")

    with pytest.raises(psycopg.Error):
        migrate(settings.owner_url, tmp_path)
    with psycopg.connect(settings.owner_url) as conn:
        assert conn.execute("SELECT to_regclass('half_done')").fetchone() == (None,)

"""Finbuzz's own PostgreSQL server.

Homebrew's server lets every local program in without a password. This one has no network port,
asks for a password on every connection, and keeps its files where only this account can look.
A program that runs as you and reads the password file could still get in; so could it read `.env`.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import tempfile
from functools import cached_property
from pathlib import Path
from urllib.parse import quote

OWNER, APP, WORKER = "finbuzz_owner", "finbuzz_app", "finbuzz_worker"
FETCHER = "finbuzz_fetcher"
ROLES = (OWNER, APP, WORKER, FETCHER)
_PLACES = ("/opt/homebrew/opt/postgresql@17/bin", "/usr/local/opt/postgresql@17/bin")
_LINUX = Path("/usr/lib/postgresql")
# An error names what was refused, not the row or the statement it was in: those hold what you
# wrote, and the log is a plain file. Given at each start, so it holds for older databases too.
_QUIET = "-c log_error_verbosity=terse -c log_min_error_statement=panic"
_CONFIG = """
# Finbuzz
listen_addresses = ''
unix_socket_directories = '{socket}'
unix_socket_permissions = 0700
shared_buffers = 64MB
max_connections = 40
"""


def _program(name: str) -> str:
    versions = sorted(_LINUX.glob("*/bin"), key=lambda p: int(p.parent.name), reverse=True)
    for folder in (*_PLACES, *versions):
        if (found := Path(folder) / name).exists():
            return str(found)
    if found := shutil.which(name):
        return found
    raise RuntimeError("PostgreSQL 17 is not installed. Run: brew install postgresql@17")


def _run(*command: str) -> subprocess.CompletedProcess:
    # Without this variable a Mac may refuse to start the server ("became multithreaded").
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "en_US.UTF-8"}
    return subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, check=False
    )


class Cluster:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.data = self.folder / "data"
        self.socket_dir = self.folder / "run"
        self.passwords_file = self.folder / "passwords.json"
        self.log = self.folder / "server.log"

    @property
    def made(self) -> bool:
        return (self.data / "PG_VERSION").exists() and self.passwords_file.exists()

    @cached_property
    def passwords(self) -> dict[str, str]:
        if not self.passwords_file.exists():
            raise RuntimeError("the database is not set up yet. Run: python -m finbuzz setup")
        return json.loads(self.passwords_file.read_text())

    def add_passwords(self) -> None:
        """For a program that is newer than this database. The passwords there are stay."""
        if missing := [role for role in ROLES if role not in self.passwords]:
            made = {role: secrets.token_urlsafe(32) for role in missing}
            self._save_passwords({**self.passwords, **made})

    def _save_passwords(self, held: dict[str, str]) -> None:
        """In one move, so a crash leaves the old file or the new one."""
        new = self.passwords_file.with_suffix(".new")
        new.unlink(missing_ok=True)
        handle = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w") as file:
            json.dump(held, file)
        new.replace(self.passwords_file)
        self.__dict__["passwords"] = held

    def url(self, role: str, database: str) -> str:
        if role not in self.passwords:
            raise RuntimeError("the database is older than Finbuzz. Run: python -m finbuzz setup")
        place = quote(str(self.socket_dir), safe="/")
        # The empty hostaddr stops PGHOSTADDR in the environment from sending us elsewhere.
        return f"postgresql://{role}:{self.passwords[role]}@/{database}?host={place}&hostaddr="

    def running(self) -> bool:
        return _run(_program("pg_ctl"), "-D", str(self.data), "status").returncode == 0

    def start(self) -> bool:
        """Makes the server if there is none. Returns whether this call started it."""
        if not self.made:
            self._create()
        if self.running():
            return False
        result = _run(
            _program("pg_ctl"), "-D", str(self.data), "-l", str(self.log), "-o", _QUIET, "-w",
            "start",
        )  # fmt: skip
        if result.returncode:
            raise RuntimeError(f"PostgreSQL did not start. Its own report is in {self.log}")
        return True

    def stop(self) -> None:
        _run(_program("pg_ctl"), "-D", str(self.data), "-m", "fast", "-w", "stop")

    def _create(self) -> None:
        if self.data.exists() and any(self.data.iterdir()):
            raise RuntimeError(f"an earlier setup was not finished. Look at {self.data} first")
        for folder in (self.folder, self.socket_dir):
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(0o700)
        made = {role: secrets.token_urlsafe(32) for role in ROLES}
        with tempfile.NamedTemporaryFile("w", dir=self.folder) as password:
            password.write(made[OWNER])
            password.flush()
            result = _run(
                _program("initdb"), "-D", str(self.data), "-U", OWNER, "-E", "UTF8",
                "--auth=scram-sha-256", f"--pwfile={password.name}",
            )  # fmt: skip
        if result.returncode:
            raise RuntimeError(f"PostgreSQL could not be set up:\n{result.stdout}")
        with (self.data / "postgresql.conf").open("a") as config:
            config.write(_CONFIG.format(socket=self.socket_dir))
        self._save_passwords(made)

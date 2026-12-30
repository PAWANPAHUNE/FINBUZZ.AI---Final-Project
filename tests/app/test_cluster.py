"""Finbuzz's own database server: closed to every other program and account (B-106)."""

from __future__ import annotations

import stat

import psycopg
import pytest

from finbuzz.core.cluster import Cluster
from finbuzz.core.config import Settings


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize("role", ["finbuzz_owner", "finbuzz_app", "finbuzz_worker"])
def test_a_program_without_the_password_is_refused(settings: Settings, role: str) -> None:
    socket = settings.cluster.socket_dir

    for password in ("", "guess"):
        with pytest.raises(psycopg.OperationalError, match="password"):
            psycopg.connect(host=str(socket), user=role, dbname="postgres", password=password)


def test_the_server_has_no_network_port(settings: Settings) -> None:
    with psycopg.connect(settings.owner_url) as conn:
        assert conn.execute("SHOW listen_addresses").fetchone() == ("",)


def test_other_accounts_on_this_computer_cannot_reach_the_files(settings: Settings) -> None:
    cluster = settings.cluster

    assert mode(cluster.folder) == mode(cluster.socket_dir) == mode(cluster.data) == 0o700
    assert mode(cluster.passwords_file) == 0o600


def test_no_rule_lets_anyone_in_without_a_password(settings: Settings) -> None:
    rules = [
        line.split()
        for line in (settings.cluster.data / "pg_hba.conf").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]

    assert rules
    assert {rule[-1] for rule in rules} == {"scram-sha-256"}


def test_starting_twice_is_safe_and_keeps_the_passwords(settings: Settings) -> None:
    before = settings.cluster.passwords_file.read_bytes()

    assert Cluster(settings.cluster.folder).start() is False
    assert settings.cluster.passwords_file.read_bytes() == before


def test_a_half_made_server_is_not_used(tmp_path) -> None:
    folder = tmp_path / "db"
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "leftover").write_text("x")

    with pytest.raises(RuntimeError, match="not finished"):
        Cluster(folder).start()
    assert (folder / "data" / "leftover").exists()


def test_the_log_names_no_value_that_you_wrote(settings: Settings) -> None:
    """An error of PostgreSQL otherwise repeats the row, such as an email, in a plain file."""
    with psycopg.connect(settings.owner_url, autocommit=True) as conn:
        conn.execute("CREATE TEMP TABLE t (email text UNIQUE)")
        conn.execute("INSERT INTO t VALUES ('wombat@example.com')")
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute("INSERT INTO t VALUES ('wombat@example.com')")
        shown = [conn.execute(f"SHOW {n}").fetchone()[0]
                 for n in ("log_error_verbosity", "log_min_error_statement")]  # fmt: skip
    assert shown == ["terse", "panic"]
    log = settings.cluster.log.read_text()
    assert "duplicate key" in log and "wombat" not in log

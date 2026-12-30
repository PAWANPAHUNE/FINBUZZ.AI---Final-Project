"""A separate test database, never the founder's own."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from finbuzz.core.cluster import Cluster
from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User, create_user
from finbuzz.core.setup import prepare
from finbuzz.files import store
from finbuzz.web.app import create_app

PASSWORD = "correct horse battery staple"
HOME = "http://127.0.0.1:8000"


RUN = "test-run.pid"


def sweep(where: Path = Path("/tmp")) -> None:
    """Stops and removes the databases of test runs that were killed before they could do it."""
    for mark in where.glob(f"fb-*/{RUN}"):
        try:
            os.kill(int(mark.read_text()), 0)
        except ProcessLookupError:
            Cluster(mark.parent / "db").stop()
            shutil.rmtree(mark.parent, ignore_errors=True)
        except (OSError, ValueError):
            continue  # It runs, or it is not ours to touch.


def _hurry(made: Settings) -> None:
    """This database is thrown away, so it need not survive a power cut."""
    with psycopg.connect(made.cluster.url("finbuzz_owner", "postgres"), autocommit=True) as conn:
        for name in ("fsync", "synchronous_commit", "full_page_writes"):
            conn.execute(f"ALTER SYSTEM SET {name} = off")
        conn.execute("SELECT pg_reload_conf()")


@pytest.fixture(scope="session")
def settings() -> Iterator[Settings]:
    """A database server of its own in a new folder, removed afterwards."""
    # A short path: a socket's full name may hold about 100 characters.
    sweep()
    folder = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    (folder / RUN).write_text(str(os.getpid()))
    made = Settings(_env_file=None, finbuzz_data_dir=folder)
    try:
        prepare(made)
        _hurry(made)
        yield made
    finally:
        made.cluster.stop()
        shutil.rmtree(folder)


@pytest.fixture
def owner(settings: Settings) -> Iterator[psycopg.Connection]:
    """The database owner, used to prepare data and to look behind the app's back."""
    with psycopg.connect(settings.owner_url, autocommit=True) as conn:
        conn.execute("TRUNCATE auth.tenants, auth.sign_in_attempts CASCADE")
        yield conn


@pytest.fixture
def client(settings: Settings, owner: psycopg.Connection) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=HOME, follow_redirects=False) as made:
        yield made


def signed_in(client: TestClient, settings: Settings, email: str) -> TestClient:
    """A second browser on the same running app, signed in as a new user with their own space."""
    create_user(settings.owner_url, email, PASSWORD)
    browser = TestClient(client.app, base_url=HOME, follow_redirects=False)
    reply = browser.post(
        "/sign-in", data={"email": email, "password": PASSWORD}, headers={"Origin": HOME}
    )
    assert reply.status_code == 303, reply.text
    return browser


@pytest.fixture
def asha(client: TestClient, settings: Settings) -> TestClient:
    return signed_in(client, settings, "asha@example.com")


@pytest.fixture
def ravi(client: TestClient, settings: Settings) -> TestClient:
    return signed_in(client, settings, "ravi@example.com")


@pytest.fixture
def db(settings: Settings, owner: psycopg.Connection):
    owner.execute("TRUNCATE provider_state")
    # As the worker does when it starts: saved holdings open with the key of the files.
    store.use(settings.finbuzz_data_dir)
    made = Database(settings.worker_url)
    made.open()
    yield made
    made.close()


def member(settings: Settings, owner: psycopg.Connection, email: str) -> User:
    create_user(settings.owner_url, email, PASSWORD)
    row = owner.execute(
        "SELECT id, tenant_id, email, user_class FROM auth.users WHERE email = %s", (email,)
    ).fetchone()
    return User(*row)


@pytest.fixture
def founder(settings: Settings, owner: psycopg.Connection) -> User:
    return member(settings, owner, "founder@example.com")

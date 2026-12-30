"""The real program, started the way the founder starts it."""

from __future__ import annotations

import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx2
import psycopg
import pytest

from finbuzz import __main__ as main
from finbuzz.core.config import Settings
from finbuzz.core.identity import IdentityError, create_user

from .conftest import PASSWORD

ROOT = Path(__file__).resolve().parents[2]
EMAIL = "asha@example.com"


def finbuzz(folder: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "finbuzz", *args],
        env=environment(folder), capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def environment(folder: Path) -> dict[str, str]:
    keys = {"GROQ_API_KEY": "not-a-key", "PYTHONPATH": str(ROOT / "src"),
            "FINBUZZ_DAILY_ARCHIVE": "false"}  # fmt: skip
    return {**os.environ, **keys, "FINBUZZ_DATA_DIR": str(folder)}


@pytest.fixture(scope="module")
def folder() -> Iterator[Path]:
    made = Path(tempfile.mkdtemp(prefix="fb-", dir="/tmp"))
    yield made
    Settings(_env_file=None, finbuzz_data_dir=made).cluster.stop()
    shutil.rmtree(made)


@pytest.fixture(scope="module")
def ready(folder: Path) -> Settings:
    result = finbuzz(folder, "setup")
    assert "0002_models.sql" in result.stdout, result.stderr
    made = Settings(_env_file=None, finbuzz_data_dir=folder)
    with main.database(made):
        create_user(made.owner_url, EMAIL, PASSWORD)
    return made


@pytest.fixture(scope="module")
def address(ready: Settings, folder: Path) -> Iterator[str]:
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "finbuzz", "serve", "--port", str(port)],
        env=environment(folder), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        home = f"http://127.0.0.1:{port}"
        for _ in range(300):
            try:
                httpx2.get(f"{home}/health")
                break
            except httpx2.ConnectError:
                time.sleep(0.1)
        yield home
    finally:
        server.send_signal(signal.SIGTERM)
        server.wait(30)
    assert not ready.cluster.running(), "stopping Finbuzz must stop its database"


def test_serving_before_setup_says_what_to_do(tmp_path: Path) -> None:
    result = finbuzz(tmp_path, "serve")

    assert result.returncode == 1
    assert "finbuzz setup" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_new_computer_reaches_all_items_from_two_commands(address: str) -> None:
    # The first page of a new server, on a computer that may run other tests beside it.
    with httpx2.Client(base_url=address, follow_redirects=True, timeout=30) as browser:
        form = {"email": EMAIL, "password": PASSWORD}
        assert browser.post("/sign-in", data=form, headers={"Origin": address}).is_success
        page = browser.get("/items")

    assert len(re.findall(r'<tr data-item="', page.text)) == 333


def test_setup_can_run_again_while_finbuzz_runs(address: str, folder: Path) -> None:
    assert "nothing new" in finbuzz(folder, "setup").stdout
    assert httpx2.get(f"{address}/health").status_code == 200


def test_the_web_app_blocks_outside_calls_before_it_starts(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    import uvicorn

    from finbuzz.core import network

    order: list[str] = []
    monkeypatch.setattr(network, "block_outside", lambda: order.append("block"))
    monkeypatch.setattr(uvicorn, "run", lambda *_, **kw: order.append(kw["host"]))

    assert main.web(settings, 8000) == 0
    assert order == ["block", "127.0.0.1"]


def test_two_different_passwords_make_no_account(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    typed = iter([PASSWORD, PASSWORD + "x"])
    monkeypatch.setattr(main.getpass, "getpass", lambda _: next(typed))

    with pytest.raises(IdentityError, match="differ"):
        main.add_user(settings, EMAIL)


def test_a_second_copy_does_not_start(address: str, folder: Path) -> None:
    second = finbuzz(folder, "serve", "--port", "1")

    assert second.returncode == 1
    assert "already running" in second.stderr


def test_making_an_account_does_not_stop_a_finbuzz_that_started_meanwhile(tmp_path: Path) -> None:
    done = []
    cluster = SimpleNamespace(start=lambda: True, stop=lambda: done.append("stopped"))
    held = SimpleNamespace(cluster=cluster, finbuzz_data_dir=tmp_path)

    making_an_account = main.database(held)
    making_an_account.__enter__()
    with main.only_one(held):
        making_an_account.__exit__(None, None, None)
        assert done == []

    with main.database(held):
        pass
    assert done == ["stopped"]


def test_a_test_run_asks_no_outside_source(address: str, ready: Settings) -> None:
    """The fetch program runs here with its real addresses, so its queue must stay empty."""
    with psycopg.connect(ready.owner_url) as conn:
        for _ in range(100):
            if conn.execute("SELECT count(*) FROM market.fetch_beat").fetchone() == (1,):
                break
            conn.rollback()
            time.sleep(0.1)
        time.sleep(1)
        assert conn.execute("SELECT count(*) FROM market.fetch_beat").fetchone() == (1,)
        assert conn.execute("SELECT source FROM market.requests").fetchall() == []


def test_a_second_stop_does_not_cut_the_end_short() -> None:
    import signal

    from finbuzz import __main__ as program

    before = signal.signal(signal.SIGTERM, program._stop_once)
    try:
        with pytest.raises(SystemExit):
            signal.raise_signal(signal.SIGTERM)
        signal.raise_signal(signal.SIGTERM)  # Nothing is raised.
        signal.raise_signal(signal.SIGINT)
    finally:
        signal.signal(signal.SIGTERM, before)
        signal.signal(signal.SIGINT, signal.default_int_handler)

"""One user can never read or change another user's data, even if the app's own code is wrong."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from finbuzz.core.config import Settings
from finbuzz.core.db import Database, UnsafeRole

from .conftest import HOME

CANARY = "canary-7431"
ORIGIN = {"Origin": HOME}


def save(browser: TestClient, note: str) -> None:
    reply = browser.post("/items/N-01", data={"note": note, "starred": "on"}, headers=ORIGIN)
    assert reply.status_code == 303


def test_a_note_is_kept_for_its_owner(asha: TestClient) -> None:
    save(asha, CANARY)

    assert CANARY in asha.get("/items/N-01").text
    assert asha.get("/api/items/N-01").json()["mine"] == {"note": CANARY, "starred": True}


@pytest.mark.parametrize(
    "path",
    ["/items", "/items?starred=on", "/items/N-01", "/activity", "/api/items", "/api/items/N-01",
     "/api/activity"],
)  # fmt: skip
def test_another_user_never_sees_it(asha: TestClient, ravi: TestClient, path: str) -> None:
    save(asha, CANARY)
    page = ravi.get(path)

    assert page.status_code == 200
    assert CANARY not in page.text and "asha@example.com" not in page.text


def test_another_user_sees_only_their_own_activity_and_stars(
    asha: TestClient, ravi: TestClient
) -> None:
    save(asha, CANARY)

    def seen(browser: TestClient) -> tuple[list[str], int]:
        events = browser.get("/api/activity").json()["events"]
        return [e["action"] for e in events], browser.get("/items?starred=on").text.count(
            "<tr data-item"
        )

    assert seen(asha) == (["note.save", "sign_in"], 1)
    assert seen(ravi) == (["sign_in"], 0)


def test_another_users_save_does_not_touch_it(asha: TestClient, ravi: TestClient) -> None:
    save(asha, CANARY)
    save(ravi, "mine")

    assert asha.get("/api/items/N-01").json()["mine"]["note"] == CANARY


def test_the_database_itself_hides_other_spaces(
    asha: TestClient, ravi: TestClient, settings: Settings, owner: psycopg.Connection
) -> None:
    save(asha, CANARY)
    tenants = dict(owner.execute("SELECT email, tenant_id FROM auth.users").fetchall())
    count = "SELECT count(*) FROM item_notes"

    with psycopg.connect(settings.app_url) as app:
        assert app.execute(count).fetchone() == (0,)
        app.execute(
            "SELECT set_config('app.tenant_id', %s, true)", (str(tenants["ravi@example.com"]),)
        )
        assert app.execute(count).fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "INSERT INTO item_notes (tenant_id, item_key, note) VALUES (%s, 'N-02', 'x')",
                (tenants["asha@example.com"],),
            )


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log",
     "SELECT * FROM auth.users", "SELECT * FROM auth.sessions"],
)  # fmt: skip
def test_the_app_cannot_rewrite_history_or_read_sign_in_tables(
    settings: Settings, owner: psycopg.Connection, statement: str
) -> None:
    with (
        psycopg.connect(settings.app_url) as app,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        app.execute(statement)


def test_every_table_with_an_owner_column_is_protected(owner: psycopg.Connection) -> None:
    open_tables = owner.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind = 'r' AND n.nspname = 'public' "
        "AND c.relname NOT IN ('schema_migrations', 'provider_state', 'worker_beat') "
        "AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
    ).fetchall()

    assert open_tables == []


def test_the_app_refuses_to_run_as_an_all_powerful_user(settings: Settings) -> None:
    with pytest.raises(UnsafeRole):
        Database(settings.owner_url).open()

"""The stop page works with only the web app running: no worker, no run, no model."""

from __future__ import annotations

import psycopg
import pytest

from finbuzz.core.db import Database

from .conftest import HOME
from .test_pages_work import user_of

FROM_US = {"Origin": HOME}


def rows(owner: psycopg.Connection, email: str) -> list[dict]:
    return owner.execute(
        "SELECT stopped, reason, set_by FROM risk_switch WHERE tenant_id = %s ORDER BY version",
        (user_of(owner, email).tenant_id,),
    ).fetchall()


def test_one_press_stops_all_orders(asha, owner) -> None:
    assert "nobody has allowed orders yet" in asha.get("/stop").text
    reply = asha.post("/stop", data={"reason": "Strange fills"}, headers=FROM_US)
    assert reply.status_code == 303 and reply.headers["location"] == "/stop"
    page = asha.get("/stop").text
    assert "Orders are stopped" in page and "Strange fills" in page
    assert rows(owner, "asha@example.com") == [(True, "Strange fills", "finbuzz_app")]


@pytest.mark.parametrize("reason", ["", "   ", "x" * 2000, "null\0byte"])
def test_no_reason_is_too_poor_to_stop(asha, owner, reason) -> None:
    assert asha.post("/stop", data={"reason": reason}, headers=FROM_US).status_code == 303
    [(stopped, said, _)] = rows(owner, "asha@example.com")
    assert stopped and 0 < len(said) <= 500


def test_it_stops_again_after_orders_were_allowed(asha, owner) -> None:
    asha.post("/stop", headers=FROM_US)
    # The owner of the database stands for a person who allowed orders in between.
    owner.execute(
        "INSERT INTO risk_switch (tenant_id, key, stopped, reason) VALUES (%s, 'a', false, 'ok')",
        (user_of(owner, "asha@example.com").tenant_id,),
    )
    assert "Orders are allowed" in asha.get("/stop").text
    asha.post("/stop", headers=FROM_US)
    assert [r[0] for r in rows(owner, "asha@example.com")] == [True, False, True]


def test_only_from_our_own_page_and_only_for_yourself(asha, ravi, client, owner) -> None:
    assert asha.post("/stop", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/stop", headers=FROM_US).headers["location"] == "/sign-in"
    ravi.post("/stop", headers=FROM_US)
    assert rows(owner, "asha@example.com") == [] and len(rows(owner, "ravi@example.com")) == 1


def test_the_page_is_one_click_away_and_never_says_stopped_when_it_is_not(
    asha, monkeypatch
) -> None:
    assert 'href="/stop"' in asha.get("/services").text
    real = Database.space

    def broken(self, tenant_id):
        raise psycopg.OperationalError("the database is gone")

    monkeypatch.setattr(Database, "space", broken)
    reply = asha.post("/stop", headers=FROM_US)
    assert reply.status_code == 503 and "NOT stopped" in reply.text
    monkeypatch.setattr(Database, "space", real)

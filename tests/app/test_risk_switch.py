"""The kill switch: anyone may stop, only a person may allow."""

from __future__ import annotations

from threading import Thread
from time import monotonic

import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.harness import approvals, runs
from finbuzz.services.risk import switch

from .conftest import member
from .fake_data import FakeData
from .service_help import go_on, run_capability

WHY = {"reason": "Checked, all is well"}


@pytest.fixture
def person(settings: Settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def state(db, user) -> tuple[bool, str]:
    with db.space(user.tenant_id) as conn:
        return switch.orders_allowed(conn)


def ask(db, user, person, yes=True) -> dict:
    run = run_capability(db, user, "risk.allow_orders", WHY, data=FakeData())
    assert run["status"] == "paused"
    with person.space(user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert approvals.decide(person, user, asked["id"], yes)
    return run


def test_never_set_means_stopped(db, founder) -> None:
    assert state(db, founder) == (False, "nobody has allowed orders yet")


def test_a_program_stops_and_a_person_allows(db, founder, person) -> None:
    run_capability(db, founder, "risk.stop_orders", {"reason": "Strange fills"}, data=FakeData())
    assert state(db, founder) == (False, "Strange fills")

    run = ask(db, founder, person)
    assert state(db, founder)[0] is False
    done = go_on(db, founder, run["id"], data=FakeData())
    assert done["result"]["payload"]["headline"] == "Orders are allowed again."
    assert state(db, founder) == (True, "")

    run_capability(db, founder, "risk.stop_orders", {"reason": "Again"}, data=FakeData())
    assert state(db, founder) == (False, "Again")


def test_a_no_keeps_it_stopped(db, founder, person) -> None:
    run = ask(db, founder, person, yes=False)
    done = go_on(db, founder, run["id"], data=FakeData())
    assert done["reason"] == "orders stay stopped: you said no" and not state(db, founder)[0]


def test_a_yes_does_not_cover_a_later_stop(db, founder, person) -> None:
    run = ask(db, founder, person)
    with db.space(founder.tenant_id) as conn:
        switch.stop(conn, "New problem", "k1")
    done = go_on(db, founder, run["id"], data=FakeData())
    assert "used again" in done["reason"] and state(db, founder) == (False, "New problem")


def test_the_database_itself_refuses_a_program_that_allows(db, founder, person) -> None:
    text = (
        "INSERT INTO risk_switch (tenant_id, key, stopped, reason, approval_id) "
        "VALUES (current_tenant(), 'x', false, 'me', %s)"
    )
    with pytest.raises(psycopg.errors.RaiseException), db.space(founder.tenant_id) as conn:
        conn.execute(text, (None,))
    with db.space(founder.tenant_id) as conn:
        other = approvals.request(conn, founder.tenant_id, "something.else", "x", {"version": 0})
    assert approvals.decide(person, founder, other, True)
    with pytest.raises(psycopg.errors.RaiseException), db.space(founder.tenant_id) as conn:
        approvals.use(conn, other, "something.else", {"version": 0})
        conn.execute(text, (other,))
    for change in ("UPDATE risk_switch SET stopped = false", "DELETE FROM risk_switch"):
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            db.space(founder.tenant_id) as conn,
        ):
            conn.execute(change)


def test_a_person_can_stop_without_the_worker_and_others_are_not_touched(
    db, founder, person, settings: Settings, owner
) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    with person.space(ravi.tenant_id) as conn:
        switch.stop(conn, "Mine", "k")
    assert state(db, ravi) == (False, "Mine")
    assert state(db, founder)[1] == "nobody has allowed orders yet"


def test_a_run_that_starts_again_allows_once(db, founder, person) -> None:
    run = ask(db, founder, person)
    go_on(db, founder, run["id"], data=FakeData())
    with db.space(founder.tenant_id) as conn:
        count = conn.execute("SELECT count(*) AS n FROM risk_switch").fetchone()["n"]
    assert count == 1 and runs.read(db, founder, run["id"])["status"] == "done"


def test_a_stop_that_is_being_saved_counts_before_an_order_is_allowed(
    db, founder, person, settings
) -> None:
    """Without the lock the order would go out on the answer from before the stop."""
    run = ask(db, founder, person)
    go_on(db, founder, run["id"], data=FakeData())
    said = []

    def order() -> None:
        with db.space(founder.tenant_id) as conn:
            said.append(switch.orders_allowed(conn))

    with person.space(founder.tenant_id) as conn:
        switch.stop(conn, "Strange fills", "race")
        waiting = Thread(target=order)
        waiting.start()
        waiting.join(0.5)
        assert not said, "it answered while a stop was being saved"
    waiting.join(10)
    assert said == [(False, "Strange fills")]


# A stop never waits for ever, and needs no worker


def test_a_stop_gets_through_while_an_order_check_hangs(db, founder, person, monkeypatch) -> None:
    monkeypatch.setattr(switch, "LONGEST_CHECK_MS", 700)
    with pytest.raises(psycopg.Error), db.space(founder.tenant_id) as sender:
        switch.orders_allowed(sender)
        began = monotonic()
        with person.space(founder.tenant_id) as conn:
            switch.stop(conn, "Now", "hang")
        assert monotonic() - began < 5
        # The check that hung is over: whatever it goes on to save is not saved.
        switch.stop(sender, "This stands for an order that is saved too late", "late")
    with db.space(founder.tenant_id) as conn:
        assert [r["key"] for r in conn.execute("SELECT key FROM risk_switch")] == ["hang"]
    assert state(db, founder) == (False, "Now")


def test_a_usual_order_check_is_not_disturbed(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        switch.orders_allowed(conn)
        assert conn.execute("SHOW transaction_timeout").fetchone()["transaction_timeout"] == "5s"
        switch.stop(conn, "Saved in the same transaction", "k")
    with db.space(founder.tenant_id) as conn:
        # The limit was only for that one transaction.
        assert conn.execute("SHOW transaction_timeout").fetchone()["transaction_timeout"] == "0"
        assert switch.newest(conn)["key"] == "k"

"""The emergency stop and practice orders. No order is ever filled after a stop."""

from __future__ import annotations

from datetime import timedelta
from threading import Barrier, Thread
from uuid import uuid4

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.quant.practice import account
from finbuzz.services.risk import switch

from .practice_help import DAYS, FREE, allow, flat, market, opened, order, put, set_clock, work

FAKE = {"ONE": flat(100)}


@pytest.fixture
def person(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def mine(db, founder, settings, monkeypatch):
    set_clock(monkeypatch, DAYS[0])
    allow(settings, founder.tenant_id)
    with db.space(founder.tenant_id) as conn:
        return opened(conn)


def kept(db, founder) -> list[dict]:
    with db.space(founder.tenant_id) as conn:
        return conn.execute("SELECT * FROM practice_orders ORDER BY placed_at").fetchall()


def test_a_stop_refuses_new_orders_and_cancels_old_ones(
    db, founder, person, mine, monkeypatch
) -> None:
    with db.space(founder.tenant_id) as conn:
        put(conn, mine, order(last=5))
    with person.space(founder.tenant_id) as conn:
        switch.stop(conn, "Strange fills", "s")
    with db.space(founder.tenant_id) as conn:
        late = put(conn, mine, order())
        assert (late["state"], late["reason"]) == (
            "refused", "all orders are stopped: Strange fills")  # fmt: skip
    set_clock(monkeypatch, DAYS[1])
    row = work(db, founder.tenant_id, mine, market(FAKE), 1)
    old, _ = kept(db, founder)
    assert (old["state"], old["reason"]) == ("cancelled", "all orders were stopped: Strange fills")
    assert row["value"] == 100_000, "the day itself is finished all the same"


def test_an_order_from_before_a_stop_never_comes_back(
    db, founder, person, mine, settings, monkeypatch
) -> None:
    """Stopped and allowed again before the account was brought up to date."""
    with db.space(founder.tenant_id) as conn:
        put(conn, mine, order())
    with person.space(founder.tenant_id) as conn:
        switch.stop(conn, "Wait", "s")
    allow(settings, founder.tenant_id)
    with db.space(founder.tenant_id) as conn:
        assert put(conn, mine, order(key="new"))["state"] == "open"
    set_clock(monkeypatch, DAYS[1])
    work(db, founder.tenant_id, mine, market(FAKE), 1)
    old, new = kept(db, founder)
    assert old["state"] == "cancelled" and new["state"] == "filled"


def test_a_stop_that_is_being_saved_wins_against_an_order(db, founder, person, mine) -> None:
    said = []

    def send() -> None:
        with db.space(founder.tenant_id) as conn:
            said.append(put(conn, mine, order()))

    with person.space(founder.tenant_id) as conn:
        switch.stop(conn, "Now", "s")
        waiting = Thread(target=send)
        waiting.start()
        waiting.join(0.5)
        assert not said, "the order was saved while a stop was being saved"
    waiting.join(10)
    assert said[0]["state"] == "refused"


def test_a_stop_waits_for_an_order_that_is_being_saved_and_then_cancels_it(
    db, founder, person, mine, monkeypatch
) -> None:
    done = []

    def stop() -> None:
        with person.space(founder.tenant_id) as conn:
            switch.stop(conn, "Now", "s")
        done.append(True)

    with db.space(founder.tenant_id) as conn:
        assert put(conn, mine, order())["state"] == "open"
        waiting = Thread(target=stop)
        waiting.start()
        waiting.join(0.5)
        assert not done
    waiting.join(10)
    set_clock(monkeypatch, DAYS[1])
    work(db, founder.tenant_id, mine, market(FAKE), 1)
    assert [o["state"] for o in kept(db, founder)] == ["cancelled"]


def test_at_the_same_moment_an_order_is_refused_or_cancelled_and_never_filled(
    db, founder, person, settings, monkeypatch
) -> None:
    set_clock(monkeypatch, DAYS[0])
    ends = set()
    for n in range(12):
        allow(settings, founder.tenant_id)
        with db.space(founder.tenant_id) as conn:
            mine = opened(conn, name=f"Try {n}")
        start = Barrier(2)

        def send(mine=mine, start=start) -> None:
            start.wait()
            with db.space(founder.tenant_id) as conn:
                put(conn, mine, order())

        def stop(n=n, start=start) -> None:
            start.wait()
            with person.space(founder.tenant_id) as conn:
                switch.stop(conn, "Now", f"race {n}")

        both = [Thread(target=send), Thread(target=stop)]
        for one in both:
            one.start()
        for one in both:
            one.join(20)
        # Allowed again before the day is worked: that does not wake the order either.
        allow(settings, founder.tenant_id)
        set_clock(monkeypatch, DAYS[1])
        work(db, founder.tenant_id, mine, market(FAKE), 1)
        set_clock(monkeypatch, DAYS[0])
        with db.space(founder.tenant_id) as conn:
            [row] = conn.execute(
                "SELECT state FROM practice_orders WHERE account_id = %s", (mine,)
            ).fetchall()
            assert account.held(conn, mine) == {}
        ends.add(row["state"])
    assert ends <= {"refused", "cancelled"}


def test_the_switch_that_breaks_refuses_the_order(db, founder, mine, monkeypatch) -> None:
    def broken(conn):
        raise psycopg.OperationalError("gone")

    monkeypatch.setattr(switch, "orders_allowed", broken)
    with pytest.raises(psycopg.OperationalError), db.space(founder.tenant_id) as conn:
        put(conn, mine, order(), gate=FREE)
    assert kept(db, founder) == []


def test_two_programs_that_bring_an_account_up_to_date_fill_once(
    db, founder, mine, monkeypatch
) -> None:
    with db.space(founder.tenant_id) as conn:
        put(conn, mine, order(key=uuid4().hex))
    set_clock(monkeypatch, DAYS[1])
    start, rows, wrong = Barrier(2), [], []

    def both() -> None:
        try:
            start.wait()
            rows.append(work(db, founder.tenant_id, mine, market(FAKE), 1))
        except Exception as problem:  # noqa: BLE001
            wrong.append(problem)

    threads = [Thread(target=both) for _ in range(2)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(20)
    assert not wrong and rows[0]["value"] == rows[1]["value"]
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM practice_fills").fetchone()["n"] == 1
        assert account.cash(conn, mine, DAYS[1] + timedelta(9))[0] == 99_000

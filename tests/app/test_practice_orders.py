"""Practice accounts and their orders: once, refused with a reason, cancelled in time."""

from __future__ import annotations

from datetime import time
from decimal import Decimal as D
from uuid import uuid4

import psycopg
import pytest

from finbuzz.quant.practice import account, orders
from finbuzz.services.kit import CannotDo

from .conftest import member
from .practice_help import (
    DAYS,
    FREE,
    MORNING,
    allow,
    flat,
    market,
    opened,
    order,
    put,
    set_clock,
    work,
)  # fmt: skip


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    set_clock(monkeypatch, DAYS[0])


@pytest.fixture
def space(db, founder, settings):
    allow(settings, founder.tenant_id)
    return lambda: db.space(founder.tenant_id)


def one(conn, query: str, *given) -> dict:
    return conn.execute(query, given).fetchone()


# The account


def test_an_account_opens_once_with_its_money(space) -> None:
    with space() as conn:
        first = account.open_account(conn, "k", " Main  one ", "IN", "own", "500000")
        assert account.open_account(conn, "k", "Other", "US", "own", 1) == first
        assert (first["name"], first["opened_on"]) == ("Main one", DAYS[0])
        assert account.cash(conn, first["id"], DAYS[0]) == (D(500000), D(500000))
        assert account.held(conn, first["id"]) == {}
        assert account.value(conn, first["id"], DAYS[0], {}) == D(500000)
        with pytest.raises(CannotDo, match="already have"):
            account.open_account(conn, "k2", "MAIN ONE", "IN", "own", 1)


@pytest.mark.parametrize("cash", [0, -5, "0.001", "Infinity", "NaN"])
def test_an_account_without_money_is_refused(space, cash) -> None:
    with space() as conn, pytest.raises(CannotDo):
        account.open_account(conn, "k", "Main", "IN", "own", cash)


def test_another_person_sees_nothing_of_it(db, settings, owner, space) -> None:
    with space() as conn:
        mine = opened(conn)
        kept = put(conn, mine, order())
    ravi = member(settings, owner, "ravi@example.com")
    allow(settings, ravi.tenant_id)
    with db.space(ravi.tenant_id) as conn:
        assert account.listed(conn) == [] and account.named(conn, "Main") is None
        for ask in (lambda: put(conn, mine, order()), lambda: orders.cancel(conn, kept["id"])):
            with pytest.raises(CannotDo, match="there is no such"):
                ask()


# Placing


def test_the_same_key_twice_is_one_order(space) -> None:
    with space() as conn:
        mine = opened(conn)
        first = put(conn, mine, order(key="a", quantity=10))
        assert first["state"] == "open" and first["reason"] == ""
        assert put(conn, mine, order(key="a", quantity=99)) == first
        assert one(conn, "SELECT count(*) AS n FROM practice_orders")["n"] == 1


def test_nothing_is_placed_before_a_person_has_allowed_orders(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        made = put(conn, opened(conn), order())
        assert made["state"] == "refused"
        assert made["reason"] == "all orders are stopped: nobody has allowed orders yet"


def test_a_no_of_the_check_is_kept_with_its_reasons(space) -> None:
    no = FREE | {"decision": "NO_GO", "why": ["there is no stop", "the posture is REDUCE_ONLY"]}
    with space() as conn:
        made = put(conn, opened(conn), order(), gate=no)
        assert made["state"] == "refused" and "there is no stop; the posture" in made["reason"]
        assert made["gate"]["decision"] == "NO_GO"


def test_shares_are_never_sold_short(space, db, founder, monkeypatch) -> None:
    fake = market({"ONE": flat(100)})
    with space() as conn:
        mine = opened(conn)
        assert "never sold short" in put(conn, mine, order(side="sell"))["reason"]
        put(conn, mine, order(quantity=10))
    set_clock(monkeypatch, DAYS[1])
    work(db, founder.tenant_id, mine, fake, 1)
    with space() as conn:
        assert put(conn, mine, order(side="sell", quantity=11, first=2))["state"] == "refused"
        assert put(conn, mine, order(side="sell", quantity=10, first=2))["state"] == "open"


def test_a_person_cannot_order_for_a_day_that_has_opened(space, monkeypatch) -> None:
    with space() as conn:
        mine = opened(conn)
        set_clock(monkeypatch, DAYS[1], time(8, 59))
        assert put(conn, mine, order(first=1))["state"] == "open"
        set_clock(monkeypatch, DAYS[1], time(9, 0))
        with pytest.raises(CannotDo, match="already opened"):
            put(conn, mine, order(first=1))


def test_a_finished_day_takes_no_more_orders(space, db, founder) -> None:
    with space() as conn:
        mine = opened(conn)
    work(db, founder.tenant_id, mine, market({}), 0)
    with space() as conn, pytest.raises(CannotDo, match="already finished"):
        put(conn, mine, order(first=0))


def test_books_of_a_person_and_of_a_strategy_are_not_mixed(space) -> None:
    with space() as conn:
        mine, rule = opened(conn), opened(conn, name="Rule", kind="forward")
        with pytest.raises(CannotDo, match="your own account"):
            put(conn, mine, order(), version_id=uuid4())
        with pytest.raises(CannotDo, match="under its mandate"):
            put(conn, rule, order())
        with pytest.raises(CannotDo, match="futures cannot be practised"):
            orders.place(conn, mine, order(), segment="future", gate=FREE)


def test_an_order_without_a_mandate_does_not_get_past_the_database(space) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="mandate"), space() as conn:
        put(conn, opened(conn, kind="forward"), order(), version_id=uuid4())


# Cancelling


def test_what_is_cancelled_stays_so(space) -> None:
    with space() as conn:
        mine = opened(conn)
        made = put(conn, mine, order())
        gone = orders.cancel(conn, made["id"], DAYS[0])
        assert (gone["state"], gone["reason"]) == ("cancelled", "you cancelled it")
        assert orders.cancel(conn, made["id"]) == gone
        assert orders.waiting(conn, mine) == []


def test_nobody_cancels_with_the_price_in_sight(space, db, founder, monkeypatch) -> None:
    with space() as conn:
        mine = opened(conn)
        made = put(conn, mine, order(quantity=60_000, last=3))
        with pytest.raises(CannotDo, match="has opened"):
            orders.cancel(conn, made["id"], DAYS[1])
    set_clock(monkeypatch, DAYS[2], MORNING)
    work(db, founder.tenant_id, mine, market({"ONE": flat(1)}), 1)
    with space() as conn:
        # Day 1 is finished and day 2 has not opened: the rest can be taken back.
        assert orders.cancel(conn, made["id"], DAYS[1])["state"] == "cancelled"
        with pytest.raises(CannotDo, match="no such"):
            orders.cancel(conn, uuid4())


def test_a_filled_order_cannot_be_cancelled(space, db, founder, monkeypatch) -> None:
    with space() as conn:
        mine = opened(conn)
        made = put(conn, mine, order())
    set_clock(monkeypatch, DAYS[1])
    work(db, founder.tenant_id, mine, market({"ONE": flat(100)}), 1)
    with space() as conn, pytest.raises(CannotDo, match="already filled"):
        orders.cancel(conn, made["id"], DAYS[1])

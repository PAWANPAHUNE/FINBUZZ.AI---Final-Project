"""Orders with a condition: asked once, on the first close on which it holds. Only a yes counts."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest

from finbuzz.core.db import Database
from finbuzz.data.contracts import DataGap
from finbuzz.harness import approvals
from finbuzz.quant.formula import BadFormula
from finbuzz.quant.practice import ticket
from finbuzz.services.kit import CannotDo
from finbuzz.services.risk import switch

from .fake_data import ALL_RIGHTS
from .practice_help import DAYS, FREE, allow, flat, market, opened, order, set_clock
from .quant_help import context

ABOVE = "close > sma(close, 3)"


def rising(day: int, days: int = 12) -> list:
    """100 for ever, and 110 from that day on."""
    return flat(100, day) + flat(110, days - day)


def looked(rows, *numbers: int, condition: str = ABOVE, **more) -> ticket.Look:
    ctx = context(market({"ONE": rows}, **more))
    return ticket.look(ctx, "IN", "ONE", condition, [DAYS[n] for n in numbers])


# Does it hold?


def test_the_first_close_on_which_it_holds_is_found() -> None:
    found = looked(rising(6), 4, 5, 6, 7)
    assert (found.first, found.now, found.unsure) == (DAYS[6], True, "")


def test_one_that_held_and_holds_no_more_says_both() -> None:
    found = looked(flat(100, 6) + flat(110, 1) + flat(90, 3), 5, 6, 7, 8)
    assert (found.first, found.now) == (DAYS[6], False)


def test_a_later_price_is_never_looked_at() -> None:
    assert looked(rising(6), 4, 5).first is None
    assert looked(rising(6)[:6], 4, 5) == looked(rising(6), 4, 5)


def test_a_short_history_is_no_answer() -> None:
    found = looked(flat(100, 4), 3, condition="close > sma(close, 50)")
    assert found.first is None and "fewer than" in found.unsure


def test_a_day_whose_price_is_missing_is_no_answer() -> None:
    found = looked([*flat(100, 5), None], 4, 5)
    assert found.first is None and found.unsure.startswith("there is no price of ONE")


def test_a_source_without_the_right_is_not_used() -> None:
    with pytest.raises(CannotDo, match="do not allow"):
        looked(rising(6), 6, rights=ALL_RIGHTS.model_copy(update={"paper_trading": False}))


def test_a_share_that_nobody_knows_gives_a_reason() -> None:
    with pytest.raises((CannotDo, DataGap)):
        ticket.look(context(market({"ONE": flat(1)})), "IN", "GONE", ABOVE, [DAYS[5]])


@pytest.mark.parametrize("text", ["close", "close >", "rank(close) == 1", "clse > 5", "import os"])
def test_what_is_no_condition_is_refused(text) -> None:
    with pytest.raises(BadFormula):
        ticket.readable(text)


# Asking, and what the answer does


class Desk:
    def __init__(self, db, founder, settings, monkeypatch) -> None:
        self.db, self.founder, self.settings, self.patch = db, founder, settings, monkeypatch
        set_clock(monkeypatch, DAYS[0])
        with self.space() as conn:
            self.id = opened(conn)

    def space(self):
        return self.db.space(self.founder.tenant_id)

    def write(self, side="buy", last: date = date.max, **more) -> dict:
        wish = replace(order(side=side, **more), last_day=last)
        with self.space() as conn:
            return ticket.save(conn, self.id, uuid4().hex, ABOVE, wish)

    def ask(self, row: dict, n: int = 2) -> dict | None:
        with self.space() as conn:
            return ticket.ask(conn, row["id"], DAYS[n], "Place it?", None)

    def answer(self, row: dict, yes: bool = True) -> None:
        web = Database(self.settings.app_url)
        web.open()
        try:
            assert approvals.decide(web, self.founder, row["approval_id"], yes)
        finally:
            web.close()

    def settle(self, row: dict, n: int = 3) -> dict:
        with self.space() as conn:
            return ticket.settle(conn, row["id"], DAYS[n], DAYS[n], FREE)

    def orders(self) -> list[dict]:
        with self.space() as conn:
            return conn.execute("SELECT * FROM practice_orders").fetchall()


@pytest.fixture
def desk(db, founder, settings, monkeypatch) -> Desk:
    allow(settings, founder.tenant_id)
    return Desk(db, founder, settings, monkeypatch)


def test_a_yes_places_one_order_and_never_a_second(desk) -> None:
    row = desk.write()
    asked = desk.ask(row)
    assert (asked["state"], asked["held_on"]) == ("asked", DAYS[2])
    assert desk.ask(row) is None and desk.settle(row)["state"] == "asked"
    assert desk.orders() == []
    desk.answer(asked)
    done = desk.settle(row)
    again = desk.settle(row, 5)
    assert done["state"] == again["state"] == "placed"
    [made] = desk.orders()
    assert made["id"] == done["order_id"] and made["first_day"] == DAYS[3]
    assert (made["side"], made["quantity"], made["state"]) == ("buy", 10, "open")


def test_a_no_places_nothing(desk) -> None:
    asked = desk.ask(desk.write())
    desk.answer(asked, yes=False)
    assert desk.settle(asked)["state"] == "refused" and desk.orders() == []


def test_a_question_that_got_too_old_places_nothing(desk, owner) -> None:
    asked = desk.ask(desk.write())
    desk.answer(asked)
    owner.execute("ALTER TABLE approvals DISABLE TRIGGER guard_approval")
    owner.execute("UPDATE approvals SET expires_at = now() - interval '1 minute'")
    owner.execute("ALTER TABLE approvals ENABLE TRIGGER guard_approval")
    owner.commit() if not owner.autocommit else None
    assert desk.settle(asked)["state"] == "lapsed" and desk.orders() == []


def test_after_an_emergency_stop_a_yes_places_nothing(desk) -> None:
    asked = desk.ask(desk.write())
    desk.answer(asked)
    with desk.space() as conn:
        switch.stop(conn, "Wait", "s")
    done = desk.settle(asked)
    assert done["state"] == "refused" and "Wait" in done["reason"]
    assert [o["state"] for o in desk.orders()] == ["refused"]


def test_a_sale_of_shares_that_are_not_held_is_refused(desk) -> None:
    asked = desk.ask(desk.write(side="sell"))
    desk.answer(asked)
    assert "holds 0 shares" in desk.settle(asked)["reason"]


def test_a_cancelled_ticket_asks_and_places_nothing(desk) -> None:
    row = desk.write()
    asked = desk.ask(row)
    with desk.space() as conn:
        ticket.cancel(conn, row["id"])
    desk.answer(asked)
    assert desk.settle(row)["state"] == "cancelled" and desk.orders() == []
    assert desk.ask(row) is None


def test_the_yes_covers_these_values_only(desk, owner) -> None:
    asked = desk.ask(desk.write())
    desk.answer(asked)
    owner.execute("UPDATE practice_tickets SET quantity = 1000")
    owner.commit() if not owner.autocommit else None
    with pytest.raises(approvals.NotApproved):
        desk.settle(asked)
    assert desk.orders() == []


def test_one_that_never_held_ends_on_its_day(desk) -> None:
    row = desk.write(last=DAYS[4])
    with desk.space() as conn:
        assert ticket.lapse(conn, row["id"], DAYS[3])["state"] == "waiting"
        done = ticket.lapse(conn, row["id"], DAYS[4])
    assert done["state"] == "lapsed" and "held on no close up to 05 Jun 2026" in done["reason"]


def test_the_same_key_saves_one_ticket(desk) -> None:
    wish = order(kind="limit", limit=95)
    with desk.space() as conn:
        first = ticket.save(conn, desk.id, "k", "close>sma(close,3)", wish)
        assert ticket.save(conn, desk.id, "k", "close>sma(close,3)", wish) == first
        assert first["limit_price"] == D(95)

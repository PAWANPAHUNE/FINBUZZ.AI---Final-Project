"""One market day of a practice account: every rupee and every share, worked out by hand."""

from __future__ import annotations

import random
from datetime import time, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.quant import engine
from finbuzz.quant.practice import account, day, orders, seen
from finbuzz.quant.spec import plain
from finbuzz.services.kit import CannotDo

from .conftest import member
from .fake_data import FakeData, weekdays
from .practice_help import (
    DAYS,
    FREE,
    Breaks,
    allow,
    flat,
    market,
    opened,
    order,
    put,
    records,
    set_clock,
    work,
)  # fmt: skip
from .quant_help import charges, context, prices, rules_of, walk


class Desk:
    """An account whose days the test works one by one."""

    def __init__(self, db, tenant_id, monkeypatch, cash=100_000, land="IN") -> None:
        self.db, self.tenant_id, self._patch = db, tenant_id, monkeypatch
        set_clock(monkeypatch, DAYS[0])
        with self.space() as conn:
            self.id = opened(conn, cash, land=land)

    def space(self):
        return self.db.space(self.tenant_id)

    def place(self, *wishes, gate=FREE) -> list[dict]:
        """On the evening before the first of their days."""
        set_clock(self._patch, min(w.first_day for w in wishes) - timedelta(1))
        with self.space() as conn:
            return [put(conn, self.id, w, gate=gate) for w in wishes]

    def work(self, fake: FakeData, *numbers: int) -> dict:
        for n in numbers:
            set_clock(self._patch, DAYS[n])
            row = work(self.db, self.tenant_id, self.id, fake, n)
        return row

    def cash(self, n: int) -> tuple[D, D]:
        with self.space() as conn:
            return account.cash(conn, self.id, DAYS[n])

    def held(self) -> dict[str, D]:
        with self.space() as conn:
            return account.held(conn, self.id)

    def order(self, key: str) -> dict:
        with self.space() as conn:
            return conn.execute("SELECT * FROM practice_orders WHERE key = %s", (key,)).fetchone()

    def fills(self) -> list[dict]:
        with self.space() as conn:
            return conn.execute("SELECT * FROM practice_fills ORDER BY id").fetchall()


@pytest.fixture
def desk(db, founder, settings, monkeypatch) -> Desk:
    allow(settings, founder.tenant_id)
    return Desk(db, founder.tenant_id, monkeypatch)


# Money


def test_a_purchase_costs_its_price_and_its_charges(db, founder, settings, monkeypatch) -> None:
    allow(settings, founder.tenant_id)
    held = Desk(db, founder.tenant_id, monkeypatch, cash=500_000)
    fake = market({"INFY": [(1490, 1500, 1480, 1495), (1500, 1520, 1490, 1510)]}, free=False)
    held.place(order("INFY", key="a"), gate={"decision": "GO", "costs": {"broker": {"flat": 20}}})
    row = held.work(fake, 0, 1)
    [got] = held.fills()
    # 1500 and 5 hundredths of a percent, and that is a whole step of 0.05.
    assert (got["quantity"], got["price"]) == (10, D("1500.75"))
    assert got["charges"] == {
        "Brokerage": "20.00",
        "STT": "15",
        "Exchange charge": "0.45",
        "SEBI fee": "0.02",
        "Stamp duty": "2.25",
        "Depository charge": "0",
        "GST": "3.68",
    }
    assert got["charges_total"] == D("41.40")
    cash = D(500_000) - D("15007.50") - D("41.40")
    assert held.cash(1) == (cash, cash) and row["cash"] == cash
    assert row["value"] == cash + 10 * D(1510)
    assert held.order("a")["state"] == "filled"
    assert got["about"]["source"]["provider"] == "synthetic" and got["about"]["open"] == "1500.00"


def test_a_finished_day_is_never_worked_again(desk) -> None:
    fake = market({"ONE": flat(100)})
    desk.place(order(key="a"))
    first = desk.work(fake, 0, 1)
    with desk.space() as conn:
        before = records(conn)
    # The source changes its price afterwards. The fill keeps what it saw.
    again = desk.work(market({"ONE": flat(90)}), 1)
    with desk.space() as conn:
        assert records(conn) == before
    assert {**again, "told": 0} == {**first, "told": 0} and again["value"] == D(100_000)


def test_the_money_of_a_sale_buys_nothing_on_the_same_day(desk) -> None:
    fake = market({"ONE": flat(100), "TWO": flat(100)})
    desk.place(order(quantity=1000, key="all"))
    desk.work(fake, 0, 1)
    assert desk.cash(1) == (0, 0)
    desk.place(order(side="sell", quantity=1000, first=2),
               order("TWO", quantity=500, first=2, last=3, key="next"))  # fmt: skip
    desk.work(fake, 2)
    assert desk.cash(2) == (100_000, 0) and desk.held() == {}
    kept = desk.order("next")
    assert kept["state"] == "open" and "money that can be used did not reach" in kept["reason"]
    assert desk.cash(3) == (100_000, 100_000)
    desk.work(fake, 3)
    assert desk.order("next")["state"] == "filled" and desk.held() == {"TWO": 500}


def test_money_of_a_friday_arrives_on_monday(desk) -> None:
    fake = market({"ONE": flat(100)})
    desk.place(order(quantity=1000, first=3))
    desk.work(fake, 0, 1, 2, 3)
    desk.place(order(side="sell", quantity=1000, first=4))
    desk.work(fake, 4)
    with desk.space() as conn:
        assert account.cash(conn, desk.id, DAYS[4] + timedelta(2)) == (100_000, 0)
        assert account.cash(conn, desk.id, DAYS[5]) == (100_000, 100_000)


def test_fewer_shares_are_bought_when_the_opening_is_dearer(desk) -> None:
    fake = market({"ONE": [(100, 101, 99, 100), (110, 112, 109, 111)]})
    desk.place(order(quantity=1000, key="a"))
    desk.work(fake, 0, 1)
    assert desk.held() == {"ONE": 909} and desk.cash(1)[0] == D(10)
    kept = desk.order("a")
    assert kept["state"] == "lapsed" and kept["reason"].startswith("909 of 1,000 were filled.")


# Parts, days and prices


def test_a_large_order_is_filled_in_parts_over_two_days(desk) -> None:
    fake = market({"ONE": flat(100, volume=1000)})
    desk.place(order(quantity=80, last=2, key="a"))
    desk.work(fake, 0, 1)
    kept = desk.order("a")
    assert kept["state"] == "partly" and desk.held() == {"ONE": 50}
    assert kept["reason"].startswith("50 of 80 were filled. The rest: at most 5%")
    desk.work(fake, 2)
    assert desk.order("a")["state"] == "filled" and desk.held() == {"ONE": 80}
    assert [f["quantity"] for f in desk.fills()] == [50, 30]


def test_what_is_left_lapses_on_the_last_day(desk) -> None:
    desk.place(order(quantity=100, key="a"))
    desk.work(market({"ONE": flat(100, volume=1000)}), 0, 1)
    kept = desk.order("a")
    assert kept["state"] == "lapsed" and "50 of 100 were filled" in kept["reason"]


def test_a_cancel_between_two_days_ends_the_rest(desk) -> None:
    fake = market({"ONE": flat(100, volume=1000)})
    [made] = desk.place(order(quantity=80, last=3, key="a"))
    desk.work(fake, 0, 1)
    with desk.space() as conn:
        orders.cancel(conn, made["id"], DAYS[1])
    desk.work(fake, 2, 3)
    assert desk.order("a")["state"] == "cancelled" and desk.held() == {"ONE": 50}


def test_several_orders_share_the_part_of_the_volume(desk) -> None:
    """Else ten orders of one share would get half of what the whole market traded."""
    desk.place(order(quantity=40, key="a"), order(quantity=40, key="b"))
    desk.work(market({"ONE": flat(100, volume=1000)}), 0, 1)
    assert desk.held() == {"ONE": 50}
    assert desk.order("a")["state"] == "filled" and "10 of 40" in desk.order("b")["reason"]


@pytest.mark.parametrize(
    ("row", "why"),
    [((110, 110, 110, 110), "upper price limit all day"), (None, "did not trade"),
     ((100, 101, 99, 100, 10), "at most 5% of the shares traded")],
)  # fmt: skip
def test_what_cannot_be_bought_is_refused_with_its_reason(desk, row, why) -> None:
    rows = [(100, 101, 99, 100), row, (100, 101, 99, 100)]
    desk.place(order(key="a"))
    desk.work(market({"ONE": rows}), 0, 1)
    kept = desk.order("a")
    assert kept["state"] == "lapsed" and why in kept["reason"] and desk.held() == {}


def test_a_limit_waits_until_its_price_is_reached(desk) -> None:
    fake = market({"ONE": [(100, 101, 99, 100), (100, 101, 99, 100), (97, 98, 94, 95)]})
    desk.place(order(kind="limit", limit=96, last=2, key="a"))
    desk.work(fake, 0, 1)
    assert desk.order("a")["reason"] == "the price did not reach the limit"
    desk.work(fake, 2)
    assert desk.fills()[0]["price"] == D(96)


def test_of_a_stop_and_a_target_only_one_sells(desk) -> None:
    fake = market({"ONE": [(100, 101, 99, 100), (100, 101, 99, 100), (100, 111, 89, 100)]})
    desk.place(order(key="buy"))
    desk.work(fake, 0, 1)
    desk.place(order(side="sell", kind="limit", limit=110, first=2, key="target"),
               order(side="sell", kind="stop", stop=90, first=2, key="stop"))  # fmt: skip
    desk.work(fake, 2)
    # Nobody knows which came first, so the worse one counts.
    assert desk.order("stop")["state"] == "filled" and desk.fills()[1]["price"] == D(90)
    assert desk.order("target")["state"] == "lapsed"
    assert "not there any more" in desk.order("target")["reason"] and desk.held() == {}


def test_a_gap_through_the_stop_sells_at_the_opening(desk) -> None:
    fake = market({"ONE": [(100, 101, 99, 100), (100, 101, 99, 100), (85, 88, 84, 86)]})
    desk.place(order(key="buy"))
    desk.work(fake, 0, 1)
    desk.place(order(side="sell", kind="stop", stop=95, first=2, key="stop"))
    desk.work(fake, 2)
    assert desk.fills()[1]["price"] == D(85)
    assert "already beyond the stop" in desk.order("stop")["reason"]


def test_a_day_without_a_price_still_ends(desk) -> None:
    fake = market({"ONE": [(100, 101, 99, 100), (100, 105, 99, 104), None, (103, 104, 102, 103)]})
    desk.place(order())
    desk.work(fake, 0, 1)
    row = desk.work(fake, 2)
    assert row["value"] == D(99_000) + 10 * D(104)


# Splits, bonuses, dividends


def acted(fake: FakeData, kind: str, symbol: str, n: int, value: float) -> FakeData:
    fake._act(kind, symbol, DAYS[n], value, "IN")
    return fake


def test_a_split_changes_the_shares_and_not_the_money(desk) -> None:
    rows = [(100, 101, 99, 100)] * 2 + [(50, 51, 49, 50)] * 2
    fake = acted(market({"ONE": rows}), "split", "ONE", 2, 2)
    desk.place(order(quantity=10))
    desk.work(fake, 0, 1)
    desk.place(order(side="sell", quantity=10, first=2, last=3, kind="limit", limit=130, key="old"))
    row = desk.work(fake, 2)
    assert desk.held() == {"ONE": 20} and row["value"] == D(100_000)
    kept = desk.order("old")
    assert kept["state"] == "lapsed" and "split or bonus" in kept["reason"]


def test_a_demerger_ends_a_stop_and_is_told_and_no_share_is_made(desk) -> None:
    """A quarter of the company leaves. A stop at 90 must not sell because of it."""
    rows = [(100, 101, 99, 100)] * 2 + [(80, 81, 79, 80)] * 2
    fake = acted(market({"ONE": rows}), "demerger", "ONE", 2, 1.25)
    desk.place(order(quantity=10))
    desk.work(fake, 0, 1)
    desk.place(order(side="sell", quantity=10, first=2, last=3, kind="stop", stop=90, key="old"))
    row = desk.work(fake, 2)
    assert desk.held() == {"ONE": 10} and row["value"] == D(99_800)
    kept = desk.order("old")
    assert kept["state"] == "lapsed" and "went to its holders" in kept["reason"]
    assert "had a demerger" in row["told"][0] and "20.0% of its price" in row["told"][0]


def test_a_share_that_left_the_exchange_is_told(desk) -> None:
    fake = acted(market({"ONE": flat(100)}), "end", "ONE", 2, 100)
    desk.place(order(quantity=10))
    row = desk.work(fake, 0, 1, 2)
    assert "not traded any more" in row["told"][0] and "buyback" not in row["told"][0]


def test_that_a_share_was_gone_is_known_only_many_days_later(desk) -> None:
    fake = market({"ONE": [*flat(100)[:2], None, None]})
    desk.place(order(quantity=10))
    desk.work(fake, 0, 1, 2)
    desk.place(order(side="sell", quantity=10, first=3, last=3, key="late"))
    row = desk.work(acted(fake, "end", "ONE", 2, 100), 3)
    assert "still holds it at its last price, 100" in row["told"][0]
    assert desk.order("late")["state"] == "lapsed"


def test_a_part_of_a_share_is_paid_out(desk) -> None:
    rows = [(90, 91, 89, 90)] * 2 + [(60, 61, 59, 60)] * 2
    fake = acted(market({"ONE": rows}), "bonus", "ONE", 2, 1.5)
    desk.place(order(quantity=15))
    row = desk.work(fake, 0, 1, 2)
    # 22.5 shares: 22 stay, and half of one at 90 / 1.5.
    assert desk.held() == {"ONE": 22} and desk.cash(2)[0] == D(100_000) - 15 * 90 + 30
    assert row["value"] == D(100_000)


def test_a_dividend_is_for_those_who_held_it_the_evening_before(desk) -> None:
    fake = acted(market({"ONE": flat(100), "TWO": flat(100)}), "dividend", "ONE", 3, 2.5)
    acted(fake, "dividend", "TWO", 3, 7)
    desk.place(order(quantity=10, first=2))
    desk.work(fake, 0, 1, 2)
    desk.place(order(side="sell", quantity=10, first=3), order("TWO", quantity=10, first=3))
    desk.work(fake, 3)
    # Sold on the ex-day: it is paid. Bought on the ex-day: it is not.
    assert desk.cash(3)[0] == D(100_000) + 25 - 1000
    with desk.space() as conn:
        assert conn.execute("SELECT amount FROM practice_cash WHERE kind = 'dividend'").fetchall()\
            == [{"amount": D(25)}]  # fmt: skip


def test_a_dividend_and_a_bonus_on_one_day_count_the_old_shares(desk) -> None:
    rows = [(100, 101, 99, 100)] * 2 + [(50, 51, 49, 50)]
    fake = acted(market({"ONE": rows}), "bonus", "ONE", 2, 2)
    acted(fake, "dividend", "ONE", 2, 3)
    desk.place(order(quantity=10))
    row = desk.work(fake, 0, 1, 2)
    assert desk.held() == {"ONE": 20} and row["value"] == D(100_000) + 30


def test_what_falls_on_a_closed_day_counts_on_the_next_one(desk) -> None:
    fake = market({"ONE": flat(100)})
    fake._act("dividend", "ONE", DAYS[4] + timedelta(1), 4, "IN")
    desk.place(order(quantity=10))
    desk.work(fake, 0, 1, 2, 3, 4)
    assert desk.cash(4)[0] == D(99_000)
    desk.work(fake, 5)
    assert desk.cash(5)[0] == D(99_040)


def test_a_split_that_is_named_late_is_booked_once(desk) -> None:
    rows = [(100, 101, 99, 100)] * 2 + [(50, 51, 49, 50)] * 5
    silent = market({"ONE": rows})
    desk.place(order(quantity=10))
    row = desk.work(silent, 0, 1, 2)
    assert row["value"] == D(99_500)
    told = acted(market({"ONE": rows}), "split", "ONE", 2, 2)
    row = desk.work(told, 3)
    assert desk.held() == {"ONE": 20} and row["value"] == D(100_000)
    assert "became known only now" in row["told"][0]
    assert desk.work(told, 4, 5)["value"] == D(100_000)


def test_one_split_under_two_days_counts_once(desk) -> None:
    """A source that corrects the day by one must not double the shares again."""
    rows = [(100, 101, 99, 100)] * 2 + [(110, 111, 109, 110)] * 5
    first = acted(market({"ONE": rows}), "bonus", "ONE", 2, 1.1)
    desk.place(order(quantity=10))
    desk.work(first, 0, 1, 2)
    assert desk.held() == {"ONE": 11}
    moved = acted(market({"ONE": rows}), "bonus", "ONE", 3, 1.1)
    desk.work(moved, 3, 4)
    assert desk.held() == {"ONE": 11}


def test_a_split_named_after_a_later_dividend_does_not_stop_the_account(desk) -> None:
    rows = [(150, 151, 149, 150)] * 3 + [(100, 101, 99, 100)] * 7
    late = acted(market({"ONE": rows}), "dividend", "ONE", 5, 4)
    desk.place(order(quantity=10))
    desk.work(late, 0, 1, 2, 3, 4, 5)
    assert desk.cash(5)[0] == D(98_540), "4 for each of the 10 shares that were known"
    row = desk.work(acted(late, "bonus", "ONE", 3, 1.5), 6)
    assert desk.held() == {"ONE": 15} and row["value"] == D(98_540) + 1500
    assert desk.work(late, 7)["value"] == row["value"]


def test_a_late_dividend_beside_another_one_is_told_and_not_lost(desk) -> None:
    fake = acted(market({"ONE": flat(100)}), "dividend", "ONE", 2, 10)
    desk.place(order(quantity=10))
    desk.work(fake, 0, 1, 2, 3)
    row = desk.work(acted(fake, "dividend", "ONE", 3, 5), 4)
    assert "different value" in row["told"][0] and desk.cash(4)[0] == D(99_100)


def test_two_dividends_on_days_side_by_side_both_count(desk) -> None:
    fake = acted(market({"ONE": flat(100)}), "dividend", "ONE", 2, 10)
    acted(fake, "dividend", "ONE", 3, 5)
    desk.place(order(quantity=10))
    row = desk.work(fake, 0, 1, 2, 3, 4)
    assert desk.cash(4)[0] == D(99_150) and row["told"] == []


# When something goes wrong


def busy(settings, db, tenant_id, monkeypatch) -> tuple[Desk, FakeData]:
    """An account with a day on which everything happens at once: DAYS[3]."""
    allow(settings, tenant_id)
    made = Desk(db, tenant_id, monkeypatch, cash=50_000)
    rows = {
        "ONE": flat(100, 3) + flat(200 / 3, 5), "TWO": flat(50), "SIX": flat(20, volume=1000),
        "ANT": flat(10), "BEE": flat(70),
    }  # fmt: skip
    fake = market(rows, free=False)
    acted(fake, "split", "ONE", 3, 1.5)
    acted(fake, "dividend", "ONE", 3, 2)
    acted(fake, "dividend", "TWO", 3, 1.25)
    broker = {"decision": "GO", "costs": {"broker": {"flat": 20}}}
    made.place(order("ONE", quantity=33, key="1"), order("TWO", quantity=100, key="2"), gate=broker)
    made.work(fake, 0, 1, 2)
    made.place(
        order("TWO", "sell", 60, first=3, key="3"),
        order("SIX", quantity=90, first=3, last=5, key="4"),
        order("ANT", quantity=100_000, first=3, key="5"), order("ONE", "sell", 5, first=3, key="6"),
        order("BEE", kind="limit", limit=60, first=3, key="7"), gate=broker,
    )  # fmt: skip
    set_clock(monkeypatch, DAYS[3])
    return made, fake


def test_a_stop_after_any_statement_leaves_nothing_half_done(
    db, founder, settings, owner, monkeypatch
) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    whole, fake = busy(settings, db, ravi.tenant_id, monkeypatch)
    whole.work(fake, 3)
    with whole.space() as conn:
        wanted = records(conn)
    broken, fake = busy(settings, db, founder.tenant_id, monkeypatch)
    with broken.space() as conn:
        before = records(conn)
    ctx = context(fake)
    with broken.space() as conn:
        found = seen.read(ctx, "IN", day.needed(conn, broken.id, DAYS[3]), [DAYS[3]], DAYS[3])
    for after in range(1, 1000):
        try:
            with broken.space() as conn:
                day.work(ctx, Breaks(conn, after), broken.id, DAYS[3], found[DAYS[3]])
            break
        except Breaks.Off:
            with broken.space() as conn:
                assert records(conn) == before, after
    assert after > 40, "the day has more statements than that"
    with broken.space() as conn:
        assert records(conn) == wanted
    assert {o[1] for o in wanted["orders"]} == {"filled", "partly", "lapsed"}
    assert wanted["actions"] and len(wanted["cash"]) > 12


def test_a_day_that_is_not_over_is_not_worked(desk, monkeypatch) -> None:
    fake = market({"ONE": flat(100)})
    desk.place(order())
    set_clock(monkeypatch, DAYS[1])
    ctx = context(fake)
    found = seen.read(ctx, "IN", ["ONE"], [DAYS[0], DAYS[1]], DAYS[1])
    set_clock(monkeypatch, DAYS[1], time(15, 0))
    with desk.space() as conn, pytest.raises(CannotDo, match="not over yet"):
        day.work(ctx, conn, desk.id, DAYS[1], found[DAYS[1]])
    with desk.space() as conn, pytest.raises(ValueError, match="these are the prices of"):
        day.work(ctx, conn, desk.id, DAYS[0], found[DAYS[1]])


def test_days_are_worked_forwards_only(desk) -> None:
    fake = market({"ONE": flat(100)})
    desk.work(fake, 2)
    with pytest.raises(CannotDo, match="lies before"):
        desk.work(fake, 1)
    with desk.space() as conn:
        assert day.missed(conn, desk.id, DAYS[:5]) == DAYS[3:5]


def test_an_order_that_came_while_the_prices_were_read_is_not_overlooked(desk) -> None:
    fake = market({"ONE": flat(100)})
    ctx = context(fake)
    found = seen.read(ctx, "IN", [], [DAYS[1]], DAYS[1])
    desk.place(order())
    desk.work(fake, 0)
    set_clock(desk._patch, DAYS[1])
    with desk.space() as conn, pytest.raises(CannotDo, match="ONE came new"):
        day.work(ctx, conn, desk.id, DAYS[1], found[DAYS[1]])


# Which days are there


def reads(monkeypatch, fake: FakeData, n: int, until: int, *symbols: str) -> seen.Seen:
    set_clock(monkeypatch, DAYS[until])
    return seen.read(context(fake), "IN", symbols, [DAYS[n]], DAYS[until])[DAYS[n]]


def test_a_price_that_has_not_come_yet_is_waited_for(monkeypatch) -> None:
    rows = {"ONE": flat(100, 3), "TWO": flat(100, 5)}
    there = reads(monkeypatch, market(rows, today=DAYS[3]), 3, 3, "ONE", "TWO")
    assert list(there.waits) == ["ONE"] and "03 Jun 2026" in there.waits["ONE"]
    # One market day later the source has answered again and still has none: it did not trade.
    later = reads(monkeypatch, market(rows, today=DAYS[4]), 3, 4, "ONE", "TWO")
    assert not later.waits and list(later.bars) == ["TWO"] and later.last["ONE"] == D(100)
    # A source that has not answered since proves nothing.
    old = reads(monkeypatch, market(rows, today=DAYS[3]), 3, 4, "ONE")
    assert list(old.waits) == ["ONE"]


def test_a_hole_between_two_prices_is_a_day_without_trade(monkeypatch) -> None:
    fake = market({"ONE": [*flat(100, 2), None, *flat(100, 1)]}, today=DAYS[3])
    assert not reads(monkeypatch, fake, 2, 3, "ONE").waits


def test_no_answer_is_never_a_day_without_trade(monkeypatch) -> None:
    """A source that is down today would else end old orders and price shares at what they cost."""
    fake = market({"ONE": flat(100)})
    assert reads(monkeypatch, fake, 3, 4, "GONE").waits["GONE"]
    assert reads(monkeypatch, fake, 3, 20, "GONE").waits["GONE"]


def test_a_fall_like_a_split_that_no_source_names_is_a_doubt(monkeypatch) -> None:
    rows = [(100, 101, 99, 100)] * 2 + [(50, 51, 49, 50)] * 2
    assert "no source named" in reads(monkeypatch, market({"ONE": rows}), 2, 3, "ONE").doubts["ONE"]
    known = acted(market({"ONE": rows}), "split", "ONE", 2, 2)
    assert not reads(monkeypatch, known, 2, 3, "ONE").doubts
    third = [(150, 151, 149, 150)] * 2 + [(100, 101, 99, 100)] * 2
    assert reads(monkeypatch, market({"ONE": third}), 2, 3, "ONE").doubts["ONE"]
    fell = [(100, 101, 99, 100)] * 2 + [(98, 99, 49, 50)] * 2
    assert not reads(monkeypatch, market({"ONE": fell}), 2, 3, "ONE").doubts


def test_a_source_without_the_right_fills_nothing(monkeypatch) -> None:
    from .fake_data import ALL_RIGHTS

    barred = ALL_RIGHTS.model_copy(update={"paper_trading": False})
    with pytest.raises(CannotDo, match="synthetic do not allow.*practice trades"):
        reads(monkeypatch, market({"ONE": flat(100)}, rights=barred), 1, 1, "ONE")


def test_the_end_of_the_known_calendar_lends_no_money(monkeypatch) -> None:
    fake = market({"ONE": flat(100)})
    real = fake.trading_days

    def known(start, end, *, market="IN"):
        if end > DAYS[4]:
            raise DataGap("no_holiday_list", "next year is not known")
        return real(start, end, market=market)

    fake.trading_days = known
    # DAYS[4] is a Friday. No market day lies between it and the day after.
    assert reads(monkeypatch, fake, 4, 4, "ONE").paid_on == DAYS[4] + timedelta(1)


# The other market, and the test itself


def test_an_account_in_the_united_states(db, founder, settings, monkeypatch) -> None:
    allow(settings, founder.tenant_id)
    held = Desk(db, founder.tenant_id, monkeypatch, cash=10_000, land="US")
    fake = market({"AAPL": [(200, 201, 199, 200), (200.01, 203, 199, 202), (210, 212, 209, 211)]},
                  land="US")  # fmt: skip
    held.place(order("AAPL"), gate={"decision": "GO", "costs": {"slippage_bps": 0}})
    row = held.work(fake, 0, 1)
    assert row["cash"] == D("7999.90") and row["value"] == D("7999.90") + 2020
    held.place(order("AAPL", "sell", first=2), gate={"decision": "GO", "costs": {}})
    held.work(fake, 2)
    assert held.held() == {} and held.fills()[1]["charges_total"] > 0
    assert held.cash(2)[1] == D("7999.90"), "the money of the sale comes on the next day"


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_same_orders_give_the_same_money_as_in_a_test(
    db, founder, settings, monkeypatch, seed
) -> None:
    """The rules of a test, followed day by day through the tables of the account."""
    rules = rules_of(
        universe={"symbols": ["ONE", "TWO"]}, size={"weight_percent": 45},
        exit={"when": "close < lag(close, 2)", "stop_percent": 1.5, "target_percent": 2},
        limits={"positions": 2, "most_in_one_percent": 100},
    )  # fmt: skip
    count = 45
    days = weekdays(DAYS[0], count)
    rows = {"ONE": walk(seed, count, 300), "TWO": walk(seed + 50, count, 80)}
    chance = random.Random(seed)
    split, paid = chance.randrange(12, 30), chance.randrange(5, 40)
    rows["ONE"] = [r if n < split else (*(round(p / 2, 2) for p in r[:4]), r[4] * 2)
                   for n, r in enumerate(rows["ONE"])]  # fmt: skip
    test = prices(rows, start=days[0], splits={"ONE": {split: 2}}, dividends={"TWO": {paid: 1.35}})
    tested = engine.run(rules, test, cash=D(200_000), bill=charges(rules))
    assert len(tested.fills) > 15, "this must be a busy test"

    monkeypatch.setattr("tests.app.practice_help.DAYS", days)
    fake = market(rows, free=False, today=days[-1])
    fake._act("split", "ONE", days[split], 2, "IN")
    fake._act("dividend", "TWO", days[paid], 1.35, "IN")
    allow(settings, founder.tenant_id)
    set_clock(monkeypatch, days[0])
    with db.space(founder.tenant_id) as conn:
        mine = opened(conn, 200_000)
    gate = {"decision": "GO", "costs": plain(rules)["costs"]}
    values = []
    for n, on in enumerate(days):
        set_clock(monkeypatch, on)
        values.append(work(db, founder.tenant_id, mine, fake, n)["value"])
        if n + 1 == count:
            break
        with db.space(founder.tenant_id) as conn:
            book = account.book(conn, mine)
            for symbol, held in book.held.items():
                held.last = D(str(rows[symbol][n][3]))
            for wish in engine.decide(rules, test.view(n, book.held), book, days[n + 1],
                                      charges(rules)):  # fmt: skip
                assert put(conn, mine, wish, gate=gate)["state"] == "open"
    assert values == tested.value
    with db.space(founder.tenant_id) as conn:
        filled = conn.execute("SELECT o.symbol, f.day, f.quantity, f.price, f.charges_total "
                              "FROM practice_fills f JOIN practice_orders o ON o.id = f.order_id "
                              "ORDER BY f.id").fetchall()  # fmt: skip
        assert account.book(conn, mine).cash == tested.cash
    # Which of two shares is sold first on one day changes no money, so their order is left out.
    assert sorted(tuple(f.values()) for f in filled) == sorted(
        (f.order.symbol, f.day, f.quantity, f.price, f.bill.total) for f in tested.fills
    )

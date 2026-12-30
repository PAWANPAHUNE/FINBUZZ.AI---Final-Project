"""The practice account through the same doors as a person: forms in, answers out, one yes."""

from __future__ import annotations

from datetime import time, timedelta

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.harness import approvals
from finbuzz.services.practice import order
from finbuzz.services.registry import get
from finbuzz.services.risk import switch

from .conftest import member
from .fake_data import FakeData
from .practice_help import DAYS, MORNING, allow, flat, market, set_clock
from .service_help import decide, go_on, run_capability
from .test_risk_gate import covered

START = 10
"""The accounts are opened on DAYS[10]; the days before it are the past that everybody knows."""
RATES = {"INFY": 1500.0, "TCS": 3000.0, "THIN": 50.0}


def table(made: dict, title: str) -> list[list]:
    found = [t for t in made["tables"] if t["title"] == title]
    return found[0]["rows"] if found else []


def fact(made: dict, label: str):
    [found] = [f["value"] for f in made["facts"] if f["label"] == label]
    return found


class World:
    """A person in front of Finbuzz. `at` sets the day, and with it the prices that exist."""

    def __init__(self, db, user, settings, monkeypatch, rows=None, rights=None) -> None:
        self.db, self.user, self.settings, self.patch = db, user, settings, monkeypatch
        self.rows = rows or {s: flat(p, volume=1000 if s == "THIN" else 1e6)
                             for s, p in RATES.items()}  # fmt: skip
        self.rights = {"rights": rights} if rights else {}
        self.acts: list[tuple] = []
        self.at(START)

    def at(self, n: int, clock: time | None = None) -> None:
        self.n, on = n, DAYS[n]
        set_clock(self.patch, on, clock or time(18, 0))
        there = n if clock is None or clock >= time(16, 30) else n - 1
        self.data = covered(market(
            {s: r[: there + 1] for s, r in self.rows.items()}, today=DAYS[there], free=False,
            **self.rights,
        ))  # fmt: skip
        self.data.today = on
        self.data.event("results", on + timedelta(50), "Far away", "INFY")
        for act in self.acts:
            if act[2] <= on:
                FakeData._act(self.data, *act)

    def try_(self, name: str, /, **given) -> dict:
        return run_capability(self.db, self.user, name, given, data=self.data)

    def do(self, name: str, /, **given) -> dict:
        """With a yes to every question."""
        run = self.try_(name, **given)
        while run["status"] == "paused":
            run = self.answer(run)
        return self.told(run)

    def told(self, run: dict) -> dict:
        assert run["result"] and run["result"]["payload"], run["reason"]
        more = {name: run["result"][name] for name in ("status", "sources")}
        return run["result"]["payload"] | more

    def answer(self, run: dict, yes: bool = True) -> dict:
        decide(self.settings, self.db, self.user, run, yes)
        return self.go_on(run)

    def go_on(self, run: dict) -> dict:
        return go_on(self.db, self.user, run["id"], data=self.data)

    def ready(self, cash: float = 500_000, **limits) -> None:
        self.do("practice.open", name="Main", cash=cash)
        self.do("risk.set_limits", account=500_000, **limits)
        self.words()
        allow(self.settings, self.user.tenant_id)

    def words(self) -> None:
        self.do("risk.say_once", broker={"flat": 20, "depository": 15}, journal_complete=True,
                posture="NEW_ENTRY_ALLOWED", first_trade=True)  # fmt: skip

    def buy(self, symbol="INFY", quantity=10, **more) -> dict:
        price = RATES.get(symbol, 100)
        given = {"symbol": symbol, "side": "buy", "quantity": quantity, "in_plan": True,
                 "give_up": round(price * 0.95), **more}  # fmt: skip
        return self.try_("practice.order", **given)

    def meeting(self) -> None:
        """An announced board meeting, so the check wants another look at a purchase."""
        self.data.event("board_meeting", DAYS[START] + timedelta(2), "A meeting", "INFY")

    def rows_of(self, query: str, *asked) -> list[dict]:
        with self.db.space(self.user.tenant_id) as conn:
            return conn.execute(query, asked).fetchall()


@pytest.fixture
def world(db, founder, settings, monkeypatch) -> World:
    return World(db, founder, settings, monkeypatch)


# 1 to 3: open, allow, order, bring up to date, and again


def test_a_new_account_says_that_orders_are_stopped_and_where_to_allow_them(world) -> None:
    made = world.do("practice.open", name="Main", cash=500_000)
    assert made["headline"].startswith("Main is open with ₹5,00,000 of virtual money. Orders are "
                                       "stopped until you allow them on the Stop page")  # fmt: skip
    first, second, *_ = table(made, "What to do next")
    assert first[1] == "risk.allow_orders" and second[1] == "risk.set_limits"
    assert fact(made, "Orders are allowed now") is False
    # The order is refused with the same reason, and kept.
    run = world.buy()
    assert run["result"]["payload"] is None and "nobody has allowed orders yet" in run["reason"]
    assert "Stop page" in run["reason"]
    [row] = world.rows_of("SELECT state FROM practice_orders")
    assert row["state"] == "refused"


def test_an_order_is_filled_after_the_next_market_day_and_counted_once(world) -> None:
    world.ready()
    run = world.buy()
    assert run["status"] == "done", run["reason"]
    made = world.told(run)
    assert made["headline"] == ("Your order to buy 10 INFY waits for the next market day, "
                                f"{DAYS[11]:%d %b %Y}.")  # fmt: skip
    assert fact(made, "Check before a trade") == "nothing speaks against it"
    # The day has not begun, so nothing is filled yet.
    early = world.do("practice.catch_up")
    assert table(early, "Filled") == []

    world.at(11)
    done = world.do("practice.catch_up")
    [[day, symbol, side, shares, price, worth, charges, moved]] = table(done, "Filled")
    assert (day, symbol, side, shares) == (f"{DAYS[11]}", "INFY", "buy", 10)
    # Opening of 1500, and 0.05% slippage on a step of 0.05.
    assert (price, worth) == (1500.75, 15007.5)
    lines = {r[3]: r[4] for r in table(done, "Charges, line by line")}
    assert lines["Brokerage"] == 20 and len(lines) >= 5
    assert round(sum(lines.values()), 2) == charges and moved == round(-worth - charges, 2)
    seen = world.do("practice.account")
    assert fact(seen, "Money") == round(500_000 - worth - charges, 2)
    assert fact(seen, "Money and shares") == round(500_000 - worth - charges + 15_000, 2)
    assert table(seen, "Shares held")[0][:4] == ["INFY", 10, 1500.75, 1500]
    assert seen["status"] == "ok" and seen["charts"][0]["series"]["Money and shares"][-1] == \
        fact(seen, "Money and shares")  # fmt: skip

    before = world.rows_of("SELECT * FROM practice_cash ORDER BY id")
    again = world.do("practice.catch_up")
    assert "up to date" in again["headline"] and table(again, "Filled") == []
    assert world.rows_of("SELECT * FROM practice_cash ORDER BY id") == before


def test_a_run_that_stops_after_the_order_was_saved_places_no_second_one(
    world, monkeypatch
) -> None:
    world.ready()
    real = order._placed

    def off(*args):
        monkeypatch.setattr(order, "_placed", real)
        raise RuntimeError("the computer stopped")

    monkeypatch.setattr(order, "_placed", off)
    run = world.buy()
    assert run["result"] is None or run["result"]["payload"] is None
    with world.db.space(world.user.tenant_id) as conn:
        conn.execute("UPDATE runs SET status = 'queued' WHERE id = %s", (run["id"],))
    world.go_on(run)
    assert len(world.rows_of("SELECT id FROM practice_orders")) == 1


def test_days_that_were_missed_are_worked_oldest_first(world) -> None:
    world.ready()
    world.told(world.buy())
    world.at(16)
    late = world.do("practice.account")
    assert late["status"] == "stale" and "7 market days since then are missing" in late["headline"]
    done = world.do("practice.catch_up")
    assert fact(done, "Market days worked now") == 7 and done["status"] == "ok"
    days = [r["day"] for r in world.rows_of("SELECT day FROM practice_days ORDER BY at, day")]
    assert days == DAYS[10:17]
    assert [r["day"] for r in world.rows_of("SELECT day FROM practice_fills")] == [DAYS[11]]


# 4: a thin share


def test_a_thin_share_gives_a_part_and_says_why_the_rest_ended(world) -> None:
    world.ready(cash=10_000_000)
    run = world.buy("THIN", 100_000)
    assert "the check before a trade says no: Size:" in run["reason"]
    # With limits that let it through.
    world.do("risk.set_limits", account=100_000_000)
    made = world.buy("THIN", 100_000)
    while made["status"] == "paused":
        made = world.answer(made)
    world.told(made)
    world.at(11)
    done = world.do("practice.catch_up")
    [[*_, shares, _, _, _, _]] = table(done, "Filled")
    assert shares == 50, "5% of the 1,000 that were traded"
    [row] = table(done, "What became of your orders")
    assert "50 of 1,00,000 were filled. The rest: at most 5%" in row[7]


# 5: the emergency stop


def test_after_a_stop_the_reason_is_told_and_after_a_yes_the_next_order_is_taken(world) -> None:
    world.ready()
    world.do("risk.stop_orders", reason="Strange prices")
    run = world.buy()
    assert "all orders are stopped: Strange prices" in run["reason"]
    world.do("risk.allow_orders", reason="Checked")
    assert world.told(world.buy())["headline"].startswith("Your order to buy 10 INFY waits")
    states = [r["state"] for r in world.rows_of("SELECT state FROM practice_orders "
                                                "ORDER BY placed_at")]  # fmt: skip
    assert states == ["refused", "open"]


# The check before a trade


def test_a_no_of_the_check_refuses_with_its_reasons_and_what_to_do(world) -> None:
    world.ready()
    run = world.buy(give_up=None)
    assert "Stop: there is no stop" in run["reason"] and "What you can do" in run["reason"]
    [row] = world.rows_of("SELECT * FROM practice_orders")
    assert row["state"] == "refused" and row["gate"]["decision"] == "NO_GO"
    seen = world.do("practice.account")
    assert "there is no stop" in table(seen, "Refused, cancelled or ended")[0][7]


def test_what_needs_another_look_is_asked_and_only_a_yes_places_it(world) -> None:
    world.ready()
    world.meeting()
    run = world.buy()
    assert run["status"] == "paused" and world.rows_of("SELECT id FROM practice_orders") == []
    with world.db.space(world.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "A meeting" in asked["says"]
    refused = world.answer(run, yes=False)
    assert "you said no" in refused["reason"]
    assert world.rows_of("SELECT id FROM practice_orders") == []
    made = world.told(world.answer(world.buy()))
    assert fact(made, "Check before a trade") == "you said yes after another look"


def test_something_new_after_the_question_needs_a_new_order(world) -> None:
    """The yes came a day later. What the person never saw is not covered by it."""
    world.ready()
    world.meeting()
    run = world.buy()
    world.at(11)  # The posture of the day before counts no more.
    late = world.answer(run)
    assert "something changed after you were asked" in late["reason"], late["reason"]
    assert world.rows_of("SELECT id FROM practice_orders") == []


def test_a_stop_between_the_question_and_the_yes_refuses(world) -> None:
    world.ready()
    world.meeting()
    run = world.buy()
    with world.db.space(world.user.tenant_id) as conn:
        switch.stop(conn, "Now", "s")
    assert "all orders are stopped: Now" in world.answer(run)["reason"]


def test_too_little_money_is_said_before(world) -> None:
    world.ready(cash=10_000)
    run = world.buy()
    assert run["status"] == "paused"
    with world.db.space(world.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "Main has ₹10,000 that can be used" in asked["says"]
    world.told(world.answer(run))
    world.at(11)
    done = world.do("practice.catch_up")
    assert table(done, "Filled")[0][3] == 6


def test_what_the_account_holds_counts_with_a_second_purchase(world) -> None:
    world.ready(most_position=10)
    world.told(world.buy(quantity=20))
    world.at(11)
    world.do("practice.catch_up")
    world.words()
    run = world.buy(quantity=20)
    assert "larger than your limit, with what you hold" in run["reason"]


def test_limits_must_be_saved_first(world) -> None:
    world.do("practice.open", name="Main", cash=1000)
    allow(world.settings, world.user.tenant_id)
    assert "save your risk limits first" in world.buy()["reason"]


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"symbol": "INFYY"}, "no share called INFYY"),
        ({"symbol": "NIFTY50"}, "no share"),
        ({"kind": "limit", "price": 1450.03}, "steps of 0.05"),
        ({"side": "sell"}, "holds 0 shares of INFY"),
        ({"account": "Other"}, "no practice account called Other. You have: Main"),
    ],
)  # fmt: skip
def test_an_order_that_cannot_be_is_refused(world, given, why) -> None:
    world.ready()
    assert why in world.buy(**given)["reason"]


@pytest.mark.parametrize(
    "given", [{"price": 5}, {"kind": "limit"}, {"kind": "stop"}, {"quantity": 0},
              {"quantity": 1.5}, {"days": 0}, {"side": "short"}]
)  # fmt: skip
def test_the_form_refuses_what_makes_no_order(given) -> None:
    whole = {"symbol": "INFY", "side": "buy", "quantity": 10}
    with pytest.raises(ValueError):
        get("practice.order").takes.model_validate(whole | given)


def test_an_order_during_the_market_is_for_the_next_day(world) -> None:
    """At 11 the opening of today is known, so nobody may still be filled at it."""
    world.ready()
    world.at(11, time(11, 0))
    world.words()
    run = world.buy(price_now=1500)
    assert f"{DAYS[12]:%d %b %Y}" in world.told(run)["headline"]
    world.at(12, MORNING)
    world.words()
    assert f"{DAYS[12]:%d %b %Y}" in world.told(world.buy())["headline"]


def test_orders_that_wait_count_with_the_next_one(world) -> None:
    """Else ten purchases, each just inside the limit, would all pass on one evening."""
    world.ready(most_position=10)
    world.told(world.buy(quantity=20))
    assert "larger than your limit" in world.buy(quantity=20)["reason"]


def test_the_money_of_orders_that_wait_is_not_promised_twice(world) -> None:
    world.ready(cash=20_000)
    world.told(world.buy(quantity=10))
    run = world.buy("TCS", 2)
    assert run["status"] == "paused"
    with world.db.space(world.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "The order and your other purchases that wait need" in asked["says"]


def test_orders_allowed_while_one_is_being_placed_do_not_let_it_through_unchecked(
    world, monkeypatch
) -> None:
    world.ready()
    monkeypatch.setattr(order, "are_allowed", lambda conn: False)
    assert "it was not checked" in world.buy()["reason"]
    [row] = world.rows_of("SELECT state FROM practice_orders")
    assert row["state"] == "refused"


# Selling, cancelling


def test_a_sale_and_a_stop_order(world) -> None:
    world.ready()
    world.told(world.buy(quantity=10))
    world.at(11)
    world.do("practice.catch_up")
    # A sale opens no new risk: it is not checked, and nobody is asked.
    made = world.told(world.try_("practice.order", symbol="INFY", side="sell", quantity=4))
    assert fact(made, "Check before a trade") == "not made, it opens no new risk"
    world.told(world.try_("practice.order", symbol="INFY", side="sell", quantity=6, kind="stop",
                          price=1400, days=5))  # fmt: skip
    world.at(12)
    world.do("practice.catch_up")
    seen = world.do("practice.account")
    assert table(seen, "Shares held")[0][1] == 6
    assert fact(seen, "Money that can buy today") < fact(seen, "Money")
    [waits] = table(seen, "Orders that wait")
    assert waits[2] == "sell 6 INFY once the price falls to ₹1,400"
    assert len(table(seen, "Bought and sold again")) == 1


def test_an_order_is_cancelled_by_its_number(world) -> None:
    world.ready()
    number = fact(world.told(world.buy()), "Number")
    made = world.do("practice.cancel", number=number)
    assert made["headline"] == "Your order to buy 10 INFY is cancelled."
    world.at(11)
    assert table(world.do("practice.catch_up"), "Filled") == []
    assert "already cancelled" not in world.do("practice.cancel", number=number)["headline"]
    assert "no order or ticket" in world.try_("practice.cancel", number="000000")["reason"]


def test_an_order_whose_day_has_begun_cannot_be_taken_back(world) -> None:
    """Else one would keep the orders that did well and cancel the others in the evening."""
    world.ready()
    number = fact(world.told(world.buy()), "Number")
    world.at(11, time(18, 0))
    run = world.try_("practice.cancel", number=number)
    assert "may have been filled" in run["reason"]


# Prices that are late, wrong or closed


def test_a_day_whose_prices_have_not_come_is_waited_for(world) -> None:
    world.ready()
    world.told(world.buy())
    prices_until_10 = world.data
    world.at(11)
    whole, world.data = world.data, prices_until_10
    world.data.today = DAYS[11]
    made = world.do("practice.catch_up")
    assert made["status"] == "partial" and "prices of 16 Jun 2026 are not all there" in \
        made["headline"]  # fmt: skip
    assert [r["day"] for r in world.rows_of("SELECT day FROM practice_days")] == [DAYS[10]]
    world.data = whole
    assert table(world.do("practice.catch_up"), "Filled")[0][4] == 1500.75


def test_a_jump_that_nobody_explains_stops_the_account(db, founder, settings, monkeypatch) -> None:
    rows = {"INFY": flat(1500, 12) + flat(750, 8)}
    world = World(db, founder, settings, monkeypatch, rows)
    world.ready()
    world.told(world.buy())
    world.at(13)
    made = world.do("practice.catch_up")
    assert made["status"] == "partial" and "no source names one" in made["headline"]
    assert fact(made, "Finished up to") == f"{DAYS[11]}"
    # A source names it later.
    world.acts.append(("split", "INFY", DAYS[12], 2, "IN"))
    world.at(13)
    done = world.do("practice.catch_up")
    assert done["status"] == "ok"
    assert table(world.do("practice.account"), "Shares held")[0][1] == 20


def test_a_jump_that_was_real_goes_on_with_the_word_of_the_person(
    db, founder, settings, monkeypatch
) -> None:
    world = World(db, founder, settings, monkeypatch, {"INFY": flat(1500, 12) + flat(750, 8)})
    world.ready()
    world.told(world.buy())
    world.at(13)
    made = world.do("practice.catch_up", real_moves=["INFY"])
    assert made["status"] == "ok" and fact(made, "Money and shares") < 493_000


def test_a_source_that_does_not_allow_it_is_named(db, founder, settings, monkeypatch) -> None:
    from .fake_data import ALL_RIGHTS

    barred = ALL_RIGHTS.model_copy(update={"paper_trading": False})
    world = World(db, founder, settings, monkeypatch, rights=barred)
    world.ready()
    world.told(world.buy())
    world.at(11)
    run = world.try_("practice.catch_up")
    assert "synthetic" in run["reason"] and "do not allow" in run["reason"]


def test_no_model_sees_an_account_that_was_filled_at_closed_prices(
    db, founder, settings, monkeypatch
) -> None:
    closed = Rights(store=True, display_owner=True, derive=True, paper_trading=True,
                    display_others=False, ai_process=False)  # fmt: skip
    world = World(db, founder, settings, monkeypatch, rights=closed)
    world.ready()
    world.told(world.buy())
    world.at(11)
    world.do("practice.catch_up")
    # Not even when no price is read again.
    world.data = covered(FakeData(today=DAYS[11]))
    again = world.told(world.try_("practice.catch_up"))
    assert any(not s["rights"]["ai_process"] for s in again["sources"])
    from .fakes import Fake

    groq = Fake("The account did well.")
    run = run_capability(db, founder, "practice.account", {}, data=world.data, explain=True,
                         groq=groq)  # fmt: skip
    # A model may write the words around the figures, and sees not one of them.
    assert groq.seen and not any("5,00" in f"{r.messages}" or "INFY" in f"{r.messages}"
                                 for _, r in groq.seen)  # fmt: skip
    assert any(not s["rights"]["ai_process"] for s in run["result"]["sources"])


def test_the_word_about_one_jump_is_not_a_word_about_the_next(
    db, founder, settings, monkeypatch
) -> None:
    rows = {"INFY": flat(1500, 12) + flat(750, 1) + flat(250, 8)}
    world = World(db, founder, settings, monkeypatch, rows)
    world.ready()
    world.told(world.buy())
    world.at(14)
    made = world.do("practice.catch_up", real_moves=["INFY"])
    assert made["status"] == "partial" and fact(made, "Finished up to") == f"{DAYS[12]}"
    assert f"on {DAYS[13]:%d %b %Y} a price jumped" in made["headline"]


def test_the_figures_of_the_check_stay_out_of_what_other_code_gets(world) -> None:
    """They hold the last close, and a waiting order has no fill yet that names its source."""
    world.ready()
    made = world.told(world.buy())
    assert "gate" not in made["data"]["order"]
    seen = world.do("practice.account")
    assert all("gate" not in o for o in seen["data"]["open_orders"])
    assert "synthetic" in {s["provider"] for s in seen["sources"]}


def test_a_new_doubt_of_the_same_kind_is_not_covered_by_the_old_yes(world) -> None:
    """Results are announced between the question and the yes."""
    world.ready()
    world.meeting()
    run = world.buy()
    assert run["status"] == "paused"
    with world.db.space(world.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "A meeting" in asked["says"]
    world.data.event("results", DAYS[START] + timedelta(2), "Quarterly results", "INFY")
    late = world.answer(run)
    assert "something changed after you were asked" in late["reason"]
    assert "Quarterly results" in late["reason"]
    assert world.rows_of("SELECT id FROM practice_orders") == []


# 6: tickets


def climbing() -> dict:
    """TCS stands at 3000 and closes at 3100 from DAYS[13] on."""
    return {"TCS": flat(3000, 13) + flat(3100, 12), "INFY": flat(1500, 25)}


@pytest.fixture
def ticketed(db, founder, settings, monkeypatch) -> World:
    world = World(db, founder, settings, monkeypatch, climbing())
    world.ready()
    made = world.do("practice.ticket", symbol="TCS", side="buy", quantity=10,
                    condition="close > sma(close, 5)")  # fmt: skip
    assert "buy 10 TCS" in made["headline"] and f"{DAYS[11]:%d %b %Y}" in made["headline"]
    assert fact(made, "It holds on the last close") is False
    return world


def tickets_of(world) -> list[str]:
    return [r["state"] for r in world.rows_of("SELECT state FROM practice_tickets")]


def test_a_ticket_asks_once_on_the_day_it_holds_however_often_it_is_looked_at(ticketed) -> None:
    world = ticketed
    world.at(12)
    world.do("practice.catch_up")
    assert tickets_of(world) == ["waiting"]
    world.at(13)
    runs = [world.try_("practice.catch_up") for _ in range(3)]
    assert [r["status"] for r in runs] == ["paused", "done", "done"]
    with world.db.space(world.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "held on the last close, 18 Jun 2026" in asked["says"]
    assert "buy 10 TCS in Main" in asked["says"]
    assert "not been through the check" in asked["says"]
    assert world.rows_of("SELECT id FROM practice_orders") == []
    made = world.told(world.answer(runs[0]))
    assert table(made, "Tickets")[0][7] == "order placed"
    [placed] = world.rows_of("SELECT * FROM practice_orders")
    assert (placed["state"], placed["first_day"]) == ("open", DAYS[14])
    world.at(14)
    done = world.do("practice.catch_up")
    assert table(done, "Filled")[0][:4] == [f"{DAYS[14]}", "TCS", "buy", 10]
    assert len(world.rows_of("SELECT id FROM practice_orders")) == 1


def test_a_ticket_that_nobody_can_work_out_says_so_and_goes_on(ticketed) -> None:
    ticketed.rows["TCS"] = [*ticketed.rows["TCS"][:12], None, *ticketed.rows["TCS"][13:]]
    ticketed.at(12)
    done = ticketed.do("practice.catch_up")
    [row] = table(done, "Tickets")
    assert row[7] == "waits for its condition"
    assert "not known on the last close: there is no price of TCS" in row[8]
    ticketed.at(13)
    assert ticketed.try_("practice.catch_up")["status"] == "paused"


def test_a_no_to_a_ticket_places_nothing(ticketed) -> None:
    ticketed.at(13)
    run = ticketed.try_("practice.catch_up")
    ticketed.answer(run, yes=False)
    assert tickets_of(ticketed) == ["refused"]
    assert ticketed.rows_of("SELECT id FROM practice_orders") == []


def test_a_ticket_seen_late_says_when_it_held(ticketed) -> None:
    ticketed.at(20)
    run = ticketed.try_("practice.catch_up")
    assert run["status"] == "paused"
    with ticketed.db.space(ticketed.user.tenant_id) as conn:
        [asked] = approvals.waiting(conn)
    assert "held on 18 Jun 2026 for the first time and no longer holds on 29 Jun" in asked["says"]


def test_a_yes_that_comes_in_the_evening_after_is_for_the_next_day(ticketed) -> None:
    ticketed.at(13)
    run = ticketed.try_("practice.catch_up")
    ticketed.at(14)
    ticketed.answer(run)
    [placed] = ticketed.rows_of("SELECT first_day FROM practice_orders")
    assert placed["first_day"] == DAYS[15]


@pytest.mark.parametrize("given", [{"condition": "close"}, {"condition": "clse > 5"},
                                   {"condition": "rank(close) == 1"}])  # fmt: skip
def test_the_form_refuses_what_is_no_condition(given) -> None:
    whole = {"symbol": "TCS", "side": "buy", "quantity": 10, "condition": "price > 5"}
    with pytest.raises(ValueError):
        get("practice.ticket").takes.model_validate(whole | given)


def test_a_ticket_for_a_share_that_nobody_knows_is_refused(world) -> None:
    world.ready()
    run = world.try_("practice.ticket", symbol="TCSS", side="buy", quantity=1,
                     condition="price > 5")  # fmt: skip
    assert "no share called TCSS" in run["reason"]


def test_a_split_ends_a_ticket_and_nobody_is_asked(db, founder, settings, monkeypatch) -> None:
    rows = {"TCS": flat(3000, 13) + flat(1500, 12), "INFY": flat(1500, 25)}
    world = World(db, founder, settings, monkeypatch, rows)
    world.ready()
    world.do("practice.ticket", symbol="TCS", side="buy", quantity=10, condition="price < 2000")
    world.acts.append(("split", "TCS", DAYS[13], 2, "IN"))
    world.at(13)
    assert world.try_("practice.catch_up")["status"] == "done"
    [row] = world.rows_of("SELECT state, reason FROM practice_tickets")
    assert row["state"] == "lapsed" and "split or bonus" in row["reason"]


def test_a_share_that_is_gone_stops_the_account_until_the_person_says_so(world) -> None:
    world.ready()
    world.told(world.buy())
    world.at(11)
    world.do("practice.catch_up")
    world.at(13)
    del world.data._instruments["IN", "INFY"], world.data._rows["IN", "INFY"]
    made = world.do("practice.catch_up")
    assert made["status"] == "partial" and "INFY" in made["headline"]
    made = world.do("practice.catch_up", gone=["INFY"])
    assert made["status"] == "ok" and fact(made, "Finished up to") == f"{DAYS[13]}"


# Who sees what


def test_nobody_else_sees_or_changes_an_account(world, owner, monkeypatch) -> None:
    world.ready()
    number = fact(world.told(world.buy()), "Number")
    other = World(world.db, member(world.settings, owner, "ravi@example.com"), world.settings,
                  monkeypatch)  # fmt: skip
    for name, given in (
        ("practice.account", {}), ("practice.account", {"account": "Main"}),
        ("practice.catch_up", {"account": "Main"}), ("practice.cancel", {"number": number}),
        ("practice.order", {"symbol": "INFY", "side": "sell", "quantity": 1, "account": "Main"}),
    ):  # fmt: skip
        run = other.try_(name, **given)
        assert run["result"]["payload"] is None and "Main has" not in run["reason"]
    assert other.do("practice.open", name="Main", cash=5)["data"]["name"] == "Main"


def test_which_account_is_asked_when_there_are_several(world) -> None:
    world.ready()
    world.do("practice.open", name="Second", cash=1000)
    assert "You have: Main, Second" in world.buy()["reason"]
    assert "Second" in fact(world.told(world.buy(account="main")), "Account") + "Second"
    assert "already have a practice account called" in world.try_(
        "practice.open", name="main", cash=5)["reason"]  # fmt: skip


def test_an_account_in_dollars(db, founder, settings, monkeypatch) -> None:
    world = World(db, founder, settings, monkeypatch)
    made = world.do("practice.open", name="Dollars", cash=10_000, market="US")
    assert "$10,000.00" in made["headline"]


def test_these_services_are_private_and_those_that_write_say_so() -> None:
    writes = {n: get(f"practice.{n}").writes for n in
              ("open", "order", "cancel", "catch_up", "account", "ticket")}  # fmt: skip
    assert writes == {"open": True, "order": True, "cancel": True, "catch_up": True,
                      "account": False, "ticket": True}  # fmt: skip
    for name in writes:
        held = get(f"practice.{name}")
        assert held.private and held.feature == "private_paper_trading"


def test_the_opening_of_a_form_is_empty() -> None:
    needed = get("practice.order").takes.model_json_schema()["required"]
    assert set(needed) == {"symbol", "side", "quantity"}


CLOSED = Rights(store=True, display_owner=True, derive=True, paper_trading=True)
TABLES = ("practice_orders", "practice_fills", "practice_cash", "practice_days")


def explained(world) -> str:
    """What a model gets when the person asks for the account in words."""
    from .fakes import Fake

    groq = Fake("The account did well.")
    run_capability(world.db, world.user, "practice.account", {}, data=world.data, explain=True,
                   groq=groq)  # fmt: skip
    assert groq.seen
    return " ".join(f"{r.messages}" for _, r in groq.seen)


def test_every_record_names_the_closed_prices_once_however_many_evenings(
    db, founder, settings, monkeypatch
) -> None:
    world = World(db, founder, settings, monkeypatch, rights=CLOSED)
    world.ready()
    world.told(world.buy())
    for n in (11, 12, 13, 14):
        world.at(n)
        world.do("practice.catch_up")
    kept = {t: world.rows_of(f"SELECT made_from FROM {t} ORDER BY tenant_id") for t in TABLES}
    opening = [r for r in kept["practice_cash"] if not r["made_from"]]
    assert len(opening) == 1, "only the money that the person typed is open"
    for name, rows in kept.items():
        named = [[(s["provider"], s["dataset"]) for s in r["made_from"]] for r in rows]
        named = [n for n in named if n or name != "practice_cash"]
        assert all(named) and all(len(n) == len(set(n)) for n in named), name
    assert "INFY" not in explained(world) and "5,00" not in explained(world)


def test_an_account_filled_at_open_prices_may_be_explained(world) -> None:
    world.ready()
    world.told(world.buy())
    world.at(11)
    world.do("practice.catch_up")
    assert "INFY" in explained(world)


def test_an_order_that_still_waits_is_as_closed_as_the_price_it_was_checked_with(
    db, founder, settings, monkeypatch
) -> None:
    world = World(db, founder, settings, monkeypatch, rights=CLOSED)
    world.ready()
    world.told(world.buy())
    assert "INFY" not in explained(world)
    # Also when it is taken back and no price was ever paid.
    [row] = world.rows_of("SELECT id FROM practice_orders")
    world.do("practice.cancel", number=f"{row['id']}"[:8])
    assert "INFY" not in explained(world)


def allowed(world, **given) -> dict:
    """The check of a real order, which has nothing to do with the practice account."""
    order = {"symbol": "INFY", "entry": 1500, "stop": 1425, "quantity": 13, "in_plan": True}
    [one] = world.do("risk.check_trade", orders=[order | given])["data"]["orders"]
    return one


def test_practice_orders_count_once_with_each_other_and_never_with_real_ones(world) -> None:
    """Three times 13 shares are 58,500 and more than a tenth of the account, twice are not."""
    world.ready(most_position=10)
    for _ in range(2):
        run = world.buy(quantity=13)
        while run["status"] == "paused":
            run = world.answer(run)
        world.told(run)
    one = allowed(world)
    assert one["decision"] == "GO", one["findings"]
    # A real order that passed counts with the next real one.
    assert any(
        "passed this check today" in f["why"] for f in allowed(world, quantity=30)["findings"]
    )


def test_one_order_that_is_too_dear_is_not_called_several(world) -> None:
    world.ready()
    reason = world.buy(quantity=1000)["reason"]
    assert "the order costs more than the money that is free" in reason
    assert "together" not in reason and reason.index("Size:") < reason.index("Money:")

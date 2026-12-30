"""Orders are judged together: with each other, with what passed today and with what you hold.

Limits: ₹5,00,000, 1% a trade, 2% a day, 8% a month, 20% in one share. Made-up prices, no charges.
"""

from __future__ import annotations

import threading
from uuid import uuid4

import pytest

from finbuzz.services import saving
from finbuzz.services.risk import limits
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .service_help import run_capability
from .test_risk_gate import OPEN, buy, prices, sold

FREE = {**OPEN, "rates": dict.fromkeys(OPEN["rates"], 0), "broker": {"flat": 0, "depository": 0}}
SHARES = [f"S{n:02d}" for n in range(8)]


def enter(db, founder, symbol: str, quantity: int, stop: float | None = 990, **more) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        idea = store.Idea(symbol=symbol, statement=uuid4().hex, stop=stop)
        row = store.create(conn, idea, uuid4().hex, today)
        deal = store.Deal(quantity=quantity, price=1000, day=today)
        store.open_position(conn, row["id"], uuid4().hex, deal, today, **more)


def order(symbol: str, quantity: int = 90, stop: float = 990) -> dict:
    """₹90,000 with ₹900 at the stop."""
    return {"symbol": symbol, "in_plan": True, "entry": 1000, "stop": stop, "quantity": quantity}


@pytest.fixture
def ask(db, founder):
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=500000))
        sold(conn, 101, 35)
    data = prices(**dict.fromkeys(["TCS", "INFY", *SHARES], 1000))

    def do(*orders, **given) -> dict:
        run = run_capability(
            db, founder, "risk.check_trade", {**FREE, "orders": list(orders), **given}, data=data
        )
        assert run["result"]["payload"], run["reason"]
        made = run["result"]["payload"]
        why = {f["why"] for o in made["data"]["orders"] for f in o["findings"]}
        return {**made["data"], "why": why, "notes": made["notes"]}

    return do


def test_five_fit_the_account_and_six_do_not(ask):
    """5 x 90,000 = 4,50,000 and 6 x 90,000 = 5,40,000 of 5,00,000."""
    assert ask(*[order(s) for s in SHARES[:5]])["decision"] == "GO"
    made = ask(*[order(s) for s in SHARES[:6]], not_placed=SHARES)
    assert made["decision"] == "NO_GO"
    assert "together the orders cost more than the money that is free" in made["why"]


def test_what_passed_earlier_today_counts(ask):
    for symbol in SHARES[:5]:
        assert ask(order(symbol))["decision"] == "GO"
    made = ask(order(SHARES[5]))
    assert made["decision"] == "NO_GO" and any("passed this check today" in w for w in made["why"])
    assert any("5 orders passed" in n for n in made["notes"])
    assert any(SHARES[0] in n and SHARES[4] in n for n in made["notes"])
    assert ask(order(SHARES[5]), not_placed=SHARES[:1])["decision"] == "GO"
    # What was not placed is forgotten for good, and the four others and the last one count.
    assert ask(order(SHARES[6]))["decision"] == "NO_GO"


def test_the_same_share_again_counts_against_its_own_limit(ask):
    """Two times 60,000 is 1,20,000: more than 20% of 5,00,000."""
    assert ask(order("INFY", 60))["decision"] == "GO"
    made = ask(order("INFY", 60))
    assert made["decision"] == "NO_GO"
    assert any("larger than your limit" in w and "passed" in w for w in made["why"])


def test_an_order_that_did_not_pass_does_not_count(ask):
    assert ask(order("INFY", 200))["decision"] == "NO_GO"
    assert ask(order("INFY", 60))["decision"] == "GO"


def test_what_is_in_the_journal_counts_once(ask, db, founder):
    """It passed for 60, and 40 of them are entered: 20 still wait and 40 are held."""
    assert ask(order("INFY", 60))["decision"] == "GO"
    enter(db, founder, "INFY", 40)
    assert ask(order("INFY", 40))["decision"] == "GO", "40 + 20 + 40 = 1,00,000, the limit"
    assert ask(order("INFY", 1))["decision"] == "NO_GO"


def test_what_you_bought_before_the_check_does_not_cancel_it(ask, db, founder):
    """40 are bought and entered, then 60 more pass: 1,00,000 in all, the limit for one share."""
    enter(db, founder, "INFY", 40)
    assert ask(order("INFY", 60))["decision"] == "GO"
    assert ask(order("INFY", 1))["decision"] == "NO_GO"


def test_a_statement_read_today_does_not_cancel_it_either(ask, db, founder):
    assert ask(order("INFY", 60))["decision"] == "GO"
    enter(db, founder, "INFY", 40, about={"stated_on": str(saving.local_day("IN"))})
    assert ask(order("INFY", 1))["decision"] == "NO_GO", "40 held, 60 on the way"


@pytest.mark.parametrize("stop", [950, None])
def test_what_was_bought_today_still_counts_for_the_day(ask, db, founder, stop):
    """₹4,500 each. Two passed and are in the journal, the second without its stop perhaps."""
    risky = [order(s, 90, 950) for s in SHARES]
    assert ask(*risky[:2])["decision"] == "GO"
    enter(db, founder, SHARES[0], 90, stop=950)
    enter(db, founder, SHARES[1], 90, stop=stop)
    made = ask(risky[2])
    assert made["decision"] == "REVIEW_REQUIRED"
    assert any("limit for a day" in w for w in made["why"])


def test_an_order_that_needed_a_look_is_named_and_can_be_too_much(ask):
    """5 x 90,000 passed with a look: nobody knows whether they were placed."""
    for symbol in SHARES[:5]:
        assert ask(order(symbol), posture="not known")["decision"] == "REVIEW_REQUIRED"
    assert ask(order(SHARES[4]))["decision"] == "GO", "looked at again, it is no second order"
    made = ask(order(SHARES[5]))
    assert made["decision"] == "REVIEW_REQUIRED"
    assert any("if you placed the orders that needed a look" in w for w in made["why"])
    assert any("4 orders needed a look" in n and SHARES[0] in n for n in made["notes"])


def test_an_order_of_the_evening_counts_on_the_next_day(ask, owner):
    for symbol in SHARES[:5]:
        ask(order(symbol))
    owner.execute("UPDATE risk_checks SET day = day - 1, at = at - interval '1 minute'")
    assert ask(order(SHARES[5]))["decision"] == "NO_GO"


def test_open_trades_take_money(ask, db, founder):
    """4 x 90,000 held, so 1,40,000 is free."""
    with db.space(founder.tenant_id) as conn:
        for symbol in SHARES[:4]:
            buy(conn, symbol, 90, 1000, 990)
    assert ask(order("INFY", 90), order("TCS", 50))["decision"] == "GO"
    both, gone = [order("INFY", 90), order("TCS", 51)], {"not_placed": ["INFY", "TCS"]}
    made = ask(*both, **gone)
    assert "together the orders cost more than the money that is free" in made["why"]
    assert ask(*both, **gone, cash=141000)["decision"] == "GO"
    assert ask(*both, **gone, cash=140999)["decision"] == "NO_GO"


def test_typed_money_may_be_without_the_earlier_orders_already(ask):
    """The broker shows 1,00,000 left. Nobody knows whether the first order is taken off there."""
    assert ask(order("INFY", 90))["decision"] == "GO"
    made = ask(order("TCS", 90), cash=100000)
    assert made["decision"] == "REVIEW_REQUIRED"
    assert any("money you typed" in w for w in made["why"])
    assert ask(order("TCS", 90), cash=180000)["decision"] == "GO"


def test_all_stops_of_a_day_stay_inside_the_limit_of_a_day(ask):
    """₹4,500 each. Two are 9,000 of 10,000, three are 13,500."""
    risky = [order(s, 90, 950) for s in SHARES]
    assert ask(*risky[:2])["decision"] == "GO"
    made = ask(risky[2])
    assert made["decision"] == "REVIEW_REQUIRED"
    assert any("limit for a day" in w for w in made["why"])


def test_all_open_stops_stay_inside_the_limit_of_a_month(ask, db, founder):
    """5 x 9,000 at the stops of the journal, more than 40,000."""
    with db.space(founder.tenant_id) as conn:
        for symbol in SHARES[:5]:
            buy(conn, symbol, 60, 1000, 850)
    made = ask(order("INFY", 60))
    assert any("limit for a month" in w for w in made["why"])


def test_a_fall_on_the_way_to_the_stop_counts_once(ask, db, founder):
    """Bought at 1,040, now 1,000: 3,600 of the 38,700 at the stop are lost already. With 900 more
    that is 39,600 of 40,000, and with another 1,350 too much."""
    with db.space(founder.tenant_id) as conn:
        buy(conn, SHARES[0], 90, 1040, 610)
    made = ask(order("INFY", 90))
    assert not any("for a month" in w for w in made["why"]), made["why"]
    assert any("for a month" in w for w in ask(order("TCS", 90, 985))["why"])


def test_a_day_later_nothing_of_it_counts(ask, monkeypatch, db, founder, owner):
    for symbol in SHARES[:5]:
        ask(order(symbol))
    owner.execute("UPDATE risk_checks SET day = day - 9, at = at - interval '9 days'")
    assert ask(order(SHARES[5]))["decision"] == "GO"


def test_several_at_the_same_moment_do_not_all_pass(ask):
    """Eight checks start together. Five fit into the account."""
    ends, gate = [], threading.Barrier(len(SHARES))

    def check(symbol: str) -> None:
        gate.wait()
        ends.append(ask(order(symbol))["decision"])

    all_ = [threading.Thread(target=check, args=(s,)) for s in SHARES]
    [t.start() for t in all_]
    [t.join() for t in all_]
    assert sorted(ends) == ["GO"] * 5 + ["NO_GO"] * 3


def test_a_future_is_not_compared_with_your_money(ask):
    made = ask(order("INFY", 60), segment="future")
    assert not any("money that is free" in w for w in made["why"])

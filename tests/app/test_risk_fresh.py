# ruff: noqa: F401, F811
"""When the last close is the price now, and what a price typed by the user settles."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.services import saving

from .service_help import run_capability
from .test_risk_gate import RATES, buy, key, prices, why
from .test_risk_words import ALL, WED, at, me

TUE, THU, SAT = date(2026, 3, 10), date(2026, 3, 12), date(2026, 3, 14)
ZERO = {"day": 0, "week": 0, "month": 0}


@pytest.fixture
def holding(me, db, founder):
    """One older holding, bought a week ago at 1500, and everything said that is said once."""
    me.say(**ALL)
    with db.space(founder.tenant_id) as conn:
        buy(conn, "TCS", 10, 1500, 1425)
    return me


def data(until: date, tcs: float = 1500, infy: float = 1500):
    """Closing prices up to and including that day."""
    fake = prices(until=(saving.local_day("IN") - until).days, INFY=1500, TCS=1500)
    for symbol, close in (("INFY", infy), ("TCS", tcs)):
        rows = fake._rows["IN", symbol]
        last = rows[-1].model_copy(update=dict.fromkeys(("open", "high", "low", "close"), close))
        fake.bars_of(symbol, [*rows[:-1], last])
    return fake


# The clock


@pytest.mark.parametrize(
    ("day", "hour", "minute", "close", "decision"),
    [
        (WED, 20, 0, WED, "GO"),  # the evening, today's close is there
        (WED, 20, 0, TUE, "REVIEW_REQUIRED"),  # the evening, it has not come yet
        (WED, 9, 14, TUE, "GO"),  # before the market opens
        (WED, 9, 15, TUE, "REVIEW_REQUIRED"),  # it is open
        (WED, 9, 14, date(2026, 3, 9), "REVIEW_REQUIRED"),  # yesterday's close is missing
        (THU, 0, 5, WED, "GO"),  # after midnight
        (SAT, 11, 0, date(2026, 3, 13), "GO"),  # no market on a Saturday
        (SAT, 11, 0, THU, "REVIEW_REQUIRED"),
    ],
)
def test_the_last_close_is_the_price_now_until_the_market_opens_again(
    holding, at, day, hour, minute, close, decision
) -> None:
    at(day, hour, minute)
    holding.say(posture="NEW_ENTRY_ALLOWED")
    made = holding.check(data=data(close))["data"]
    assert made["decision"] == decision, why(made)
    if decision != "GO":
        assert made["prices_needed"] == ["INFY", "TCS"]
        assert "price now of TCS" in why(made) and "price now of INFY" in why(made)


# While the market is open


def test_typed_prices_settle_it_and_only_the_missing_ones_are_asked_for(holding, at) -> None:
    at(WED, 11)
    typed = [{"symbol": "INFY", "price": 1500}, {"symbol": "TCS", "price": 1495}]
    made = holding.check(data=data(TUE), prices_now=typed)["data"]
    assert made["decision"] == "GO" and made["prices_needed"] == [], why(made)
    made = holding.check(data=data(TUE), prices_now=typed[:1])["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and made["prices_needed"] == ["TCS"]


def test_a_typed_change_settles_the_holdings_but_not_the_price_of_the_order(holding, at) -> None:
    at(WED, 11)
    made = holding.check(data=data(TUE), open_change=ZERO)["data"]
    assert made["prices_needed"] == ["INFY"]
    typed = [{"symbol": "INFY", "price": 1500}]
    made = holding.check(data=data(TUE), open_change=ZERO, prices_now=typed)["data"]
    assert made["decision"] == "GO", why(made)


def loss(db, founder, fake, **given) -> dict:
    run = run_capability(db, founder, "risk.loss_stop", given, data=fake)
    return run["result"]["payload"]["data"]


def test_the_worse_of_typed_and_computed_counts(holding, at, db, founder) -> None:
    at(WED, 11)
    # 40 shares lost 250 each since yesterday, says the user: 10,000 is 2% of the account.
    fall = [{"symbol": "TCS", "price": 1250}]
    with db.space(founder.tenant_id) as conn:
        buy(conn, "TCS", 30, 1500, 1200)
    made = loss(db, founder, data(TUE), prices_now=fall)
    assert made["decision"] == "HALTED" and made["losses"]["day"] == 10000
    # It rests on a typed value, so it is not kept.
    assert (
        loss(db, founder, data(TUE), prices_now=[{"symbol": "TCS", "price": 1500}])["decision"]
        == "TRADING_ALLOWED"
    )
    # The prices show the fall; a kind word does not hide it.
    at(WED, 20)
    made = loss(db, founder, data(WED, tcs=1250), prices_now=[{"symbol": "TCS", "price": 1500}])
    assert made["decision"] == "HALTED" and made["losses"]["day"] == 10000


@pytest.mark.parametrize("price", [150, 15000, 1900])
def test_a_typed_price_that_looks_like_a_slip_needs_a_look(holding, at, price) -> None:
    at(WED, 11)
    typed = [{"symbol": "INFY", "price": 1500}, {"symbol": "TCS", "price": price}]
    made = holding.check(data=data(TUE), prices_now=typed)["data"]
    assert made["decision"] != "GO" and "typed for TCS" in why(made)
    typed = [{"symbol": "INFY", "price": price}, {"symbol": "TCS", "price": 1500}]
    made = holding.check(data=data(TUE), prices_now=typed)["data"]
    assert made["decision"] != "GO" and "typed for INFY" in why(made)


def test_the_stop_is_compared_with_the_price_typed_now(holding, at) -> None:
    at(WED, 11)
    typed = [{"symbol": "INFY", "price": 1400}, {"symbol": "TCS", "price": 1500}]
    made = holding.check(data=data(TUE), prices_now=typed)["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and "beyond your stop" in why(made)


def test_a_share_typed_twice_is_refused(me, db, founder) -> None:
    twice = [{"symbol": "INFY", "price": 1500}, {"symbol": "INFY.NS", "price": 1400}]
    run = run_capability(db, founder, "risk.loss_stop", {"prices_now": twice}, data=prices())
    assert run["result"]["payload"] is None and "INFY is typed twice" in run["reason"]


# A holding without a price


@pytest.fixture
def bare(holding, db, founder):
    with db.space(founder.tenant_id) as conn:
        buy(conn, "SMALLCO", 10, 100, 90)
    return holding


def test_one_holding_without_a_price_is_named_and_does_not_halt_everything(bare) -> None:
    made = bare.check(data=data(WED))["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and made["loss_stop"] == "REVIEW_REQUIRED"
    assert made["prices_needed"] == ["SMALLCO"] and "SMALLCO" in why(made)
    typed = [{"symbol": "SMALLCO", "price": 99}]
    made = bare.check(data=data(WED), prices_now=typed)
    assert made["data"]["decision"] == "GO", why(made["data"])
    assert "SMALLCO counts from what you paid" in " ".join(made["notes"])


def test_a_typed_change_does_not_stand_in_for_a_price_that_nobody_has(bare) -> None:
    made = bare.check(data=data(WED), open_change=ZERO)["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and made["prices_needed"] == ["SMALLCO"]


def test_a_fall_of_the_other_holdings_still_halts_but_is_not_kept(bare, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, "TCS", 30, 1500, 1200)
    made = loss(db, founder, data(WED, tcs=1250))
    assert made["decision"] == "HALTED" and made["losses"]["day"] is None
    assert made["at_least"]["day"] == 10000
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM risk_trips").fetchone()["n"] == 0


def test_a_typed_fall_of_a_holding_without_prices_halts(bare, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, "SMALLCO", 1000, 100, 50)
    typed = [{"symbol": "SMALLCO", "price": 85}]
    assert loss(db, founder, data(WED), prices_now=typed)["decision"] == "HALTED"


def test_a_typed_price_does_not_settle_a_split_that_is_not_recorded(holding) -> None:
    fake = data(WED)
    fake.split("TCS", TUE, 2)
    typed = [{"symbol": "TCS", "price": 750}]
    made = holding.check(data=fake, prices_now=typed)["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and "split or bonus of TCS" in why(made)

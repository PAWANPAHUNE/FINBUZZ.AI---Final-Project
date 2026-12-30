"""Orders and holdings that looked fine and were not. Each of these once got a GO."""

# ruff: noqa: F401, F811
from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.services import saving
from finbuzz.services.theses import store

from .service_help import run_capability
from .test_risk_gate import GOOD, ask, buy, covered, key, prices, why

SMALL = GOOD | {"quantity": 26, "planned_risk": 3000}
HELD = {"symbol": "INFY", "quantity": 40, "average_cost": 1500}


# A stop of something you hold


def test_a_stop_of_a_holding_beyond_the_price_is_not_known(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        row = buy(conn, quantity=40)
    assert ask(SMALL)["decision"] == "NO_GO"
    with db.space(founder.tenant_id) as conn:
        # 14250 for 1425: such a stop would have sold the shares long ago.
        store.change_plan(conn, row["id"], key(), saving.local_day("IN"), stop=14250)
    made = ask(GOOD | {"quantity": 10})
    assert made["decision"] == "REVIEW_REQUIRED"
    assert "14250" in why(made) and "beyond the price" in why(made)


@pytest.mark.parametrize(
    ("stop", "decision"), [(1425, "GO"), (1500, "REVIEW_REQUIRED"), (14250, "REVIEW_REQUIRED")]
)
def test_the_same_for_shares_held_elsewhere(ask, stop, decision) -> None:
    made = ask(GOOD | {"quantity": 10}, held_elsewhere=[HELD | {"quantity": 5, "stop": stop}])
    assert made["decision"] == decision, why(made)


@pytest.mark.parametrize(
    ("stop", "decision"), [(1575, "GO"), (1500, "REVIEW_REQUIRED"), (157.5, "REVIEW_REQUIRED")]
)
def test_the_same_the_other_way_round_for_a_sold_share(ask, db, founder, stop, decision) -> None:
    with db.space(founder.tenant_id) as conn:
        row = buy(conn, quantity=5, stop=1575, short=True)
        store.change_plan(conn, row["id"], key(), saving.local_day("IN"), stop=stop)
    made = ask(GOOD | {"quantity": 10})
    assert made["decision"] == decision, why(made)


def test_a_stop_above_what_was_paid_is_fine_while_it_is_below_the_price(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=5, price=1200, stop=1100)
        row = buy(conn, quantity=5, price=1200, stop=1100)
        store.change_plan(conn, row["id"], key(), saving.local_day("IN"), stop=1400)
    assert ask(GOOD | {"quantity": 10})["decision"] == "GO"


# The stop of the order against the market


@pytest.mark.parametrize(
    ("order", "last", "decision"),
    [
        ({}, 1400, "REVIEW_REQUIRED"),
        ({}, 1425, "REVIEW_REQUIRED"),
        ({}, 1430, "GO"),
        ({"short": True, "stop": 1575}, 1600, "REVIEW_REQUIRED"),
        ({"short": True, "stop": 1575}, 1570, "GO"),
    ],
)
def test_a_market_already_beyond_the_stop_needs_a_look(ask, order, last, decision) -> None:
    segment = "intraday" if order.get("short") else "delivery"
    made = ask(GOOD | {"quantity": 10} | order, data=prices(INFY=last, TCS=1500), segment=segment)
    assert made["decision"] == decision, why(made)
    if decision != "GO":
        assert "already at or beyond your stop" in why(made)


# Orders the exchange would refuse


@pytest.mark.parametrize(
    ("order", "segment", "decision", "says"),
    [
        ({"short": True, "stop": 1575}, "delivery", "NO_GO", "sold short only within the day"),
        ({"quantity": 0.5}, "delivery", "NO_GO", "whole number"),
        ({"quantity": 7.5}, "intraday", "NO_GO", "whole number"),
        ({"entry": 1500.013}, "delivery", "REVIEW_REQUIRED", "price step"),
        ({"stop": 1425.05}, "delivery", "REVIEW_REQUIRED", "price step"),
        ({"entry": 1500.10, "stop": 1425.20}, "delivery", "GO", ""),
        ({"quantity": 7}, "future", "REVIEW_REQUIRED", "lot size"),
    ],
)
def test_an_order_the_exchange_refuses(ask, order, segment, decision, says) -> None:
    made = ask(GOOD | {"quantity": 10} | order, segment=segment)
    assert made["decision"] == decision and says in why(made), why(made)


@pytest.mark.parametrize(
    ("quantity", "days", "decision"),
    [(25, 1, "GO"), (50, 1, "GO"), (30, 1, "NO_GO"), (25, 60, "REVIEW_REQUIRED")],
)
def test_a_known_lot_size_is_kept(ask, quantity, days, decision) -> None:
    """The lot of a file of 60 days ago may have changed since, so it is not known."""
    fake, today = prices(TCS=1500, INFY=1500), saving.local_day("IN")
    fake.options("INFY", today - timedelta(days), 1500, today + timedelta(20), [1500.0],
                 lot_size=25)  # fmt: skip
    made = ask(GOOD | {"quantity": quantity}, data=fake, segment="future")
    assert made["decision"] == decision, why(made)


def test_a_part_of_a_share_is_possible_in_the_united_states(db, founder) -> None:
    from finbuzz.services.risk import limits
    from finbuzz.services.risk.limits import RiskLimits

    from .test_risk_gate import sold

    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=100000, market="US"))
        sold(conn, 101, 35, market="US")
    given = {"posture": "NEW_ENTRY_ALLOWED", "only_in_journal": True, "market": "US",
             "broker": {"per_share": 0}, "us_rates": {"sec_percent": 0.003, "taf": 0.0002},
             "orders": [GOOD | {"symbol": "AAPL", "quantity": 0.5}]}  # fmt: skip
    data = prices("US", AAPL=1500, TCS=1500)
    made = run_capability(db, founder, "risk.check_trade", given, data=data)
    assert made["result"]["payload"]["data"]["decision"] == "GO"


# A list of company dates that does not reach far enough


def test_an_engine_that_does_not_say_how_far_its_list_reaches_needs_a_look(ask) -> None:
    fake = prices(INFY=1500, TCS=1500)
    # A plain list without notes: empty, and nobody knows why.
    fake.events = lambda *args, **more: list(type(fake).events(fake, *args, **more))
    made = ask(data=fake)
    assert made["decision"] == "REVIEW_REQUIRED"
    assert "how far its list of company dates reaches" in why(made)


def test_what_the_engine_says_about_its_list_is_repeated(ask) -> None:
    said = "The saved lists of company dates reach from 1 Jan 2025 to 31 Jan 2025"
    made = ask(data=covered(prices(INFY=1500, TCS=1500), notes=(f"{said}.",)))
    assert made["decision"] == "REVIEW_REQUIRED" and said in why(made)


def test_a_known_event_is_shown_beside_what_is_not_covered(ask) -> None:
    fake = covered(prices(INFY=1500), notes=("Some days are missing.",))
    fake.event("results", date.today() + timedelta(1), "Quarterly results", "INFY")
    said = why(ask(data=fake))
    assert "Quarterly results" in said and "Some days are missing" in said


# Options, futures and part exits


@pytest.mark.parametrize(
    ("symbol", "share"),
    [
        ("INFY24DEC1500CE", "INFY"), ("INFY24DECFUT", "INFY"), ("NIFTY2410321500PE", "NIFTY"),
        ("M&M26JAN3000CE", "M&M"), ("360ONE26JAN1000PE", "360ONE"), ("NIFTY24O0321500PE", "NIFTY"),
        ("AAPL241220C00150000", "AAPL"), ("INFY", None), ("3MINDIA", None), ("20MICRONS", None),
        ("NIFTY50", None), ("RELIANCE", None), ("FACT", None), ("INFY26", None),
    ],
)  # fmt: skip
def test_the_share_behind_an_option_or_future(symbol, share) -> None:
    from finbuzz.services.risk.totals import underlying

    assert underlying(symbol) == share


def contract(db, founder, symbol, quantity, price, stop, **more) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, symbol, quantity, price, stop, **more)


def test_a_bought_option_counts_with_all_that_was_paid(ask, db, founder) -> None:
    contract(db, founder, "INFY24DEC1500CE", 100, 40, 35)
    data = prices(INFY=1500, TCS=1500, INFY24DEC1500CE=40)
    # 4,000 can be lost here, and 750 on the order: together under 5,000 without the charges.
    assert ask(GOOD | {"quantity": 10}, data=data)["decision"] == "GO"
    made = ask(GOOD | {"quantity": 20}, data=data)
    assert made["decision"] == "NO_GO" and "above your limit, with what you hold" in why(made)


def test_a_future_counts_with_its_whole_value(ask, db, founder) -> None:
    contract(db, founder, "INFY24DECFUT", 50, 1500, 1490)
    data = prices(INFY=1500, TCS=1500, INFY24DECFUT=1500)
    assert ask(GOOD | {"quantity": 10}, data=data)["decision"] == "GO"
    made = ask(GOOD | {"quantity": 20}, data=data)
    assert made["decision"] == "NO_GO" and "larger than your limit" in why(made)


def test_a_sold_option_or_a_contract_nobody_can_read_needs_a_look(ask, db, founder) -> None:
    data = prices(INFY=1500, TCS=1500, INFY24DEC1500CE=40)
    contract(db, founder, "INFY24DEC1500CE", 100, 40, 50, short=True)
    made = ask(GOOD | {"quantity": 10}, data=data)
    assert made["decision"] == "REVIEW_REQUIRED" and "sold option" in why(made)


def test_a_holding_that_only_looks_like_the_share_is_named(ask) -> None:
    odd = {"symbol": "INFY-DEC-1500", "quantity": 10, "average_cost": 40, "stop": 30}
    made = ask(GOOD | {"quantity": 10}, held_elsewhere=[odd])
    assert made["decision"] == "REVIEW_REQUIRED" and "INFY-DEC-1500" in why(made)


def test_part_sales_at_a_loss_are_said_not_to_count_in_the_row(ask, db, founder) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        row = buy(conn, "TCS", 30, 1500, 1400)
        for ago in (3, 2):
            deal = store.Deal(quantity=5, price=1490, day=today - timedelta(ago))
            store.reduce(conn, row["id"], key(), deal, today)
    run = run_capability(db, founder, "risk.loss_stop", {}, data=prices(INFY=1500, TCS=1500))
    notes = " ".join(run["result"]["payload"]["notes"])
    assert "2 part sales at a loss" in notes and "do not count in the row" in notes

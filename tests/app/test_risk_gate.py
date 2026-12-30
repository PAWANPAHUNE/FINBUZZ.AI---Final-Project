"""The check before a trade. Unknown is never a pass, and every answer is kept."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.harness.engine import advance
from finbuzz.services import run as service_run
from finbuzz.services import saving
from finbuzz.services.registry import get
from finbuzz.services.risk import gate, limits, rules
from finbuzz.services.risk.gate import Order, after_loss
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .fake_data import FakeData, weekdays
from .service_help import run_capability

GOOD = {"symbol": "INFY", "in_plan": True, "entry": 1500, "stop": 1425, "quantity": 60,
        "planned_risk": 5000}  # fmt: skip
RATES = {"stt_buy": 0.1, "stt_sell": 0.1, "exchange": 0.00297, "sebi": 0.0001, "stamp_buy": 0.015,
         "gst": 18}  # fmt: skip
OPEN = {"posture": "NEW_ENTRY_ALLOWED", "only_in_journal": True, "rates": RATES,
        "broker": {"flat": 20, "depository": 15}}  # fmt: skip
ALONE = {"not_placed": ["INFY", "TCS"]}
"""What passed earlier in the same test does not count. test_risk_together.py is about that."""


def key() -> str:
    return uuid4().hex


def deal(price, days_ago) -> store.Deal:
    day = saving.local_day("IN") - timedelta(days_ago)
    return store.Deal(quantity=10, price=price, day=day)


def sold(conn, price, days_ago, symbol="TCS", market="IN") -> None:
    today = saving.local_day(market)
    idea = store.Idea(symbol=symbol, statement=key(), market=market)
    row = store.create(conn, idea, key(), today)
    store.open_position(conn, row["id"], key(), deal(100, 40), today)
    store.reduce(conn, row["id"], key(), deal(price, days_ago), today)


def prices(market="IN", until=0, **closes) -> FakeData:
    """The last close of each share, on the last weekday, and a calendar with a far event."""
    today = saving.local_day(market)
    fake = FakeData(today=today)
    last = today - timedelta(until)
    days = [d for d in weekdays(last - timedelta(60), 70) if d <= last]
    for symbol, close in closes.items():
        fake.share(symbol, start=days[0], closes=[close] * len(days), market=market)
    fake.event("results", today + timedelta(60), "Far away", "INFY", market=market)
    return covered(fake)


def covered(fake: FakeData, notes: tuple[str, ...] = ()) -> FakeData:
    """The list of events answers for all days asked, as the real engine says with `.notes`."""

    class Listed(list):
        pass

    def events(*args, **more):
        found = Listed(FakeData.events(fake, *args, **more))
        found.notes = notes
        return found

    fake.events = events
    return fake


def not_corrected(fake: FakeData, *symbols: str) -> FakeData:
    """As the real engine answers when nobody can say whether these shares had a split."""
    real, many = fake.bars, fake.many_bars

    def told(symbol: str, bars):
        return bars.model_copy(update={"adjusted": False}) if symbol in symbols else bars

    def many_bars(*args, **more):
        found, gaps = many(*args, **more)
        return {s: told(s, b) for s, b in found.items()}, gaps

    fake.bars = lambda symbol, *args, **more: told(symbol, real(symbol, *args, **more))
    fake.many_bars = many_bars
    return fake


def buy(conn, symbol="INFY", quantity=20, price=1500, stop=1425, **more) -> dict:
    today = saving.local_day("IN")
    idea = store.Idea(symbol=symbol, statement=key(), stop=stop, **more)
    row = store.create(conn, idea, key(), today)
    done = store.Deal(quantity=quantity, price=price, day=today - timedelta(7))
    return store.open_position(conn, row["id"], key(), done, today)


@pytest.fixture
def ask(db, founder):
    """Limits are set, the journal has one gain of last month, the calendar is known."""
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=500000))
        sold(conn, 101, 35)
    fake = prices(INFY=1500, TCS=1500)

    def do(*orders, data=fake, **given) -> dict:
        given = {**OPEN, **ALONE, "orders": list(orders) or [GOOD], **given}
        run = run_capability(db, founder, "risk.check_trade", given, data=data)
        assert run["result"]["payload"], run["reason"]
        return run["result"]["payload"]["data"]

    return do


def why(made: dict) -> str:
    return "; ".join(f"{f['check']}: {f['why']}" for o in made["orders"] for f in o["findings"])


def test_a_planned_trade_within_all_limits_may_go(ask) -> None:
    made = ask()
    assert made["decision"] == "GO", why(made)


@pytest.mark.parametrize(
    ("change", "decision", "says"),
    [
        ({"in_plan": False}, "NO_GO", "not in a written plan"),
        ({"stop": None}, "NO_GO", "there is no stop"),
        ({"stop": 1575}, "NO_GO", "wrong side"),
        ({"quantity": 67}, "NO_GO", "larger than your limit"),
        ({"quantity": 66, "stop": 1400}, "NO_GO", "above your limit"),
        ({"planned_risk": 4000}, "NO_GO", "more than you planned"),
        ({"quantity": None}, "REVIEW_REQUIRED", "quantity is missing"),
        ({"action": "watch"}, "NO_ACTIONABLE_ORDERS", ""),
    ],
)
def test_each_check_of_an_order(ask, change, decision, says) -> None:
    made = ask(GOOD | change)
    assert made["decision"] == decision and says in why(made)


@pytest.mark.parametrize("planned", [4500, 4600, None])
def test_the_loss_you_planned_is_compared_without_charges_and_shown_with_them(ask, planned) -> None:
    # 4,500 at the stop, and about 260 of charges.
    made = ask(GOOD | {"planned_risk": planned})
    [order] = made["orders"]
    assert made["decision"] == "GO", why(made)
    assert order["loss"] == 4500 and 4700 < order["loss_with_charges"] < 4800


@pytest.mark.parametrize(
    ("posture", "decision"),
    [("not known", "REVIEW_REQUIRED"), ("REDUCE_ONLY", "NO_GO"), ("CASH_PRIORITY", "NO_GO")],
)
def test_the_market_posture(ask, posture, decision) -> None:
    assert ask(posture=posture)["decision"] == decision


def test_results_soon_or_no_calendar_need_a_look(ask) -> None:
    fake = prices(INFY=1500)
    fake.event("results", date.today() + timedelta(1), "Quarterly results", "INFY")
    for written in ("INFY", "infy.ns", "INFY.BO"):
        made = ask(GOOD | {"symbol": written}, data=fake)
        assert made["decision"] == "REVIEW_REQUIRED" and "Quarterly results" in why(made)
    fake._events = None
    assert "no event calendar" in why(ask(data=fake))


def test_a_loss_a_moment_ago_says_no_and_a_part_sale_counts(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        sold(conn, 99, 0)
    made = ask()
    assert made["decision"] == "NO_GO" and "a loss in TCS" in why(made)


def test_a_loss_with_only_a_day_counts_to_the_end_of_that_day() -> None:
    zone = saving.ZONES["IN"]
    end = datetime(2026, 3, 10, 23, 59, 59, tzinfo=zone)
    assert after_loss([("A", end)], datetime(2026, 3, 11, 15, 0, tzinfo=zone), 24)
    assert not after_loss([("A", end)], datetime(2026, 3, 12, 9, 15, tzinfo=zone), 24)


def test_own_rules_must_be_answered_and_an_exception_is_never_a_go(ask, db, founder) -> None:
    rule = {"rule_id": "no-averaging-down", "text": "I never add to a losing trade"}
    run_capability(db, founder, "risk.set_rule", rule)

    def said(answer, note=""):
        return ask(GOOD | {"rules": [{"rule": rule["rule_id"], "answer": answer, "note": note}]})

    assert ask()["decision"] == "REVIEW_REQUIRED"
    assert said("followed")["decision"] == said("not_applicable")["decision"] == "GO"
    assert said("exception")["decision"] == "REVIEW_REQUIRED"
    assert "exception to" in why(said("exception", "small size"))

    run = run_capability(db, founder, "risk.rules", {})
    assert run["result"]["payload"]["tables"][0]["rows"][0][2:] == ["in force", 1, 2, 1]
    run_capability(db, founder, "risk.stop_rule", {"rule_id": rule["rule_id"]})
    assert ask()["decision"] == "GO"


def test_a_rule_past_its_review_day_still_applies_and_an_ended_one_does_not() -> None:
    row = {"stopped": False, "from_day": date(2026, 1, 5), "review_after": date(2026, 1, 31),
           "ends_on": date(2026, 3, 1)}  # fmt: skip
    days = [date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 1), date(2026, 3, 2)]
    assert [rules.state_of(row, d, d) for d in days] == [
        "not yet in force", "in force", "review due", "ended"
    ]  # fmt: skip


def test_the_worst_order_decides_and_the_log_keeps_every_answer(ask, db, founder) -> None:
    made = ask(GOOD, GOOD | {"symbol": "TCS", "in_plan": False}, GOOD | {"action": "watch"})
    assert [o["decision"] for o in made["orders"]] == ["GO", "NO_GO", "NO_ACTIONABLE_ORDERS"]
    assert made["decision"] == "NO_GO"
    ask()
    log = run_capability(db, founder, "risk.check_log", {})["result"]["payload"]["data"]
    assert log["counts"]["NO_GO"] == 1 and log["counts"]["GO"] == 1


def test_an_order_without_a_state_of_the_loss_stop_is_never_a_go() -> None:
    assert gate.verdict(gate.of_market("NEW_ENTRY_ALLOWED", "ANYTHING", ())) == "REVIEW_REQUIRED"
    assert Order(symbol="A").in_plan is False


# One share as a whole


def test_what_is_held_and_every_other_order_of_the_share_count(ask, db, founder) -> None:
    # The limit is 100,000 in one share and 5,000 at the stop.
    assert ask(GOOD | {"quantity": 30}, GOOD | {"quantity": 30})["decision"] == "GO"
    both = ask(GOOD | {"quantity": 40}, GOOD | {"quantity": 40, "symbol": "INFY.NS"})
    assert [o["decision"] for o in both["orders"]] == ["NO_GO", "NO_GO"]
    assert "with your other order of INFY" in why(both)
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=20)
    made = ask()  # 30,000 held and 90,000 more.
    assert made["decision"] == "NO_GO"
    assert "larger than your limit" in why(made) and "what you hold" in why(made)
    small = ask(GOOD | {"quantity": 40})  # 90,000 in all, and 4,500 at the stop.
    assert small["decision"] == "GO", why(small)


def test_the_risk_of_the_share_adds_up_with_charges(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=10, stop=1200)
    made = ask(GOOD | {"quantity": 28})  # 3,000 and 2,100 at the two stops.
    assert made["decision"] == "NO_GO" and "above your limit" in why(made)
    assert ask(GOOD | {"quantity": 20})["decision"] == "GO"


def test_charges_alone_can_break_a_limit(ask) -> None:
    exact = {"quantity": 50, "entry": 1500, "stop": 1400, "planned_risk": 9000}
    made = ask(GOOD | exact)  # 5,000 without charges, which is the limit.
    assert made["decision"] == "NO_GO" and "above your limit" in why(made)


def test_a_sold_share_is_not_set_against_a_bought_one(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=30, stop=1575, short=True)
    assert ask()["decision"] == "NO_GO"


def test_something_not_known_about_what_is_held_needs_a_look(ask, db, founder) -> None:
    made = ask(only_in_journal=False)
    assert made["decision"] == "REVIEW_REQUIRED" and "outside your journal" in why(made)
    elsewhere = {"symbol": "INFY", "quantity": 20, "average_cost": 1500}
    made = ask(held_elsewhere=[elsewhere | {"stop": 1425}])
    assert made["decision"] == "NO_GO" and "larger than your limit" in why(made)
    made = ask(GOOD | {"quantity": 20}, held_elsewhere=[elsewhere])
    assert made["decision"] == "REVIEW_REQUIRED" and "no stop" in why(made)
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=5, stop=None)
    made = ask(GOOD | {"quantity": 20})
    assert made["decision"] == "REVIEW_REQUIRED" and "no stop" in why(made)


def test_another_order_without_a_size_needs_a_look(ask) -> None:
    made = ask(GOOD, GOOD | {"quantity": None})
    assert [o["decision"] for o in made["orders"]] == ["REVIEW_REQUIRED"] * 2


def test_without_the_charges_the_size_is_not_known(ask) -> None:
    made = ask(broker=None)
    assert made["decision"] == "REVIEW_REQUIRED" and "brokerage" in why(made)
    fake = prices(INFY=1500)
    fake.rule = lambda name, on=None: (_ for _ in ()).throw(DataGap("no_rule", "no such rule"))
    made = ask(rates=None, data=fake)
    assert made["decision"] == "REVIEW_REQUIRED" and "charges" in why(made)


# Symbol, price and idea


def test_a_share_nobody_knows_needs_a_look(ask) -> None:
    made = ask(GOOD | {"symbol": "INFYY"})
    assert made["decision"] == "REVIEW_REQUIRED" and "INFYY" in why(made)


def test_a_share_with_a_new_name_is_the_same_share(ask) -> None:
    fake = prices(INFY=1500)
    fake.event("results", date.today() + timedelta(1), "Quarterly results", "INFY")
    real = fake.instrument
    fake.instrument = lambda s, market="IN": real("INFY" if s == "OLDINFY" else s, market)
    made = ask(GOOD | {"symbol": "OLDINFY"}, GOOD, data=fake)
    assert all("Quarterly results" in f for f in [str(o["findings"]) for o in made["orders"]])
    assert "larger than your limit, with your other order of INFY" in why(made)


@pytest.mark.parametrize(
    ("data", "says"),
    [
        (prices(INFY=1000), "50.0% from the last close"),
        (prices(INFY=2000), "25.0% from the last close"),
        (prices(INFY=1500, until=9), "days old"),
        (prices(INFY=0), "no price"),
    ],
)
def test_a_price_far_from_the_market_or_an_old_one_needs_a_look(ask, data, says) -> None:
    made = ask(data=data)
    assert made["decision"] == "REVIEW_REQUIRED" and says in why(made)


def test_a_random_idea_or_one_of_another_share_needs_a_look(ask, db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        today = saving.local_day("IN")
        mine = store.create(conn, store.Idea(symbol="INFY", statement=key()), key(), today)
        other = store.create(conn, store.Idea(symbol="TCS", statement=key()), key(), today)
        ended = store.create(conn, store.Idea(symbol="INFY", statement=key()), key(), today)
        store.invalidate(conn, ended["id"], key(), today, "wrong")
    assert ask(GOOD | {"idea": str(mine["id"])})["decision"] == "GO"
    for idea, says in [(uuid4(), "no such idea"), (other["id"], "about TCS"),
                       (ended["id"], "invalidated")]:  # fmt: skip
        made = ask(GOOD | {"idea": str(idea)})
        assert made["decision"] == "REVIEW_REQUIRED" and says in why(made), why(made)
    back = GOOD | {"idea": str(mine["id"]), "short": True, "stop": 1575}
    assert "other direction" in why(ask(back))


# Price bands


def told(db, founder, *orders, data=None, **given) -> dict:
    given = {**OPEN, **ALONE, "orders": list(orders), **given}
    run = run_capability(
        db, founder, "risk.check_trade", given, data=data or prices(INFY=1500, TCS=1500)
    )
    return run["result"]["payload"]


def test_the_price_band_is_always_spoken_of(ask, db, founder) -> None:
    notes = " ".join(told(db, founder, GOOD)["notes"])
    assert "price band of INFY today is not known" in notes and "price bands" in notes.lower()
    made = told(db, founder, GOOD | {"band": 5})
    assert made["data"]["decision"] == "GO"
    assert "price band of INFY" not in " ".join(made["notes"])


def test_an_entry_outside_the_band_needs_a_look_and_a_stop_beyond_it_is_said(
    ask, db, founder
) -> None:
    made = ask(GOOD | {"entry": 1560, "stop": 1500, "band": 2})
    assert made["decision"] == "REVIEW_REQUIRED" and "outside the band" in why(made)
    made = told(db, founder, GOOD | {"stop": 1430, "band": 2})
    assert made["data"]["decision"] == "GO"
    assert "beyond the band of 2%" in " ".join(made["notes"])


# The order switch and the log


def test_the_order_switch_is_spoken_of(ask, db, founder) -> None:
    assert "never been set" in " ".join(told(db, founder, GOOD)["notes"])
    run_capability(db, founder, "risk.stop_orders", {"reason": "Strange fills"})
    made = ask()
    assert made["decision"] == "NO_GO" and "Strange fills" in why(made)


def test_a_check_that_goes_on_after_a_stop_looks_again(ask, db, founder) -> None:
    """A run that stopped half-way must not repeat an answer from before a loss."""
    data = prices(INFY=1500, TCS=1500)
    given = {**OPEN, "orders": [GOOD]}
    run_id = service_run.start(db, founder, "risk.check_trade", given, explain=False, question="")
    seen = []

    def work(run):
        for _ in range(2):
            seen.append(service_run.perform(run, get("risk.check_trade"), data))
            with db.space(founder.tenant_id) as conn:
                sold(conn, 50, 0)
        run.update(result=seen[-1].model_dump(mode="json"))

    advance(db, founder.tenant_id, run_id, {}, work, sleep=lambda _: None)
    assert [s.payload["data"]["decision"] for s in seen] == ["GO", "NO_GO"]


# Your own rules over time


def rule(db, founder, **given) -> None:
    given = {"rule_id": "calm", "text": "I wait", **given}
    assert run_capability(db, founder, "risk.set_rule", given)["result"]["payload"]


def test_a_change_that_starts_later_leaves_the_rule_of_today_in_force(ask, db, founder) -> None:
    rule(db, founder)
    later = saving.local_day("IN") + timedelta(5)
    rule(db, founder, text="I wait less", from_day=later.isoformat())
    made = ask()
    assert made["decision"] == "REVIEW_REQUIRED" and "I wait" in why(made)
    rows = run_capability(db, founder, "risk.rules", {})["result"]["payload"]["tables"][0]["rows"]
    assert [r[1:3] for r in rows] == [["I wait", "in force"], ["I wait less", "not yet in force"]]
    run_capability(db, founder, "risk.stop_rule", {"rule_id": "calm"})
    assert ask()["decision"] == "GO"


def test_a_rule_saved_today_in_india_counts_while_new_york_is_on_yesterday(
    db, founder, monkeypatch
) -> None:
    monkeypatch.setattr(rules, "local_day", lambda m, at=None: date(2026, 3, 11 - (m == "US")))
    rule(db, founder, ends_on="2026-03-11")
    with db.space(founder.tenant_id) as conn:
        assert [r["state"] for r in rules.newest(conn, "US")] == ["in force"]
    # It still counts on its last day in New York, when India has the day after.
    monkeypatch.setattr(rules, "local_day", lambda m, at=None: date(2026, 3, 12 - (m == "US")))
    with db.space(founder.tenant_id) as conn:
        assert [r["state"] for r in rules.newest(conn, "US")] == ["in force"]
        assert [r["state"] for r in rules.newest(conn, "IN")] == ["ended"]


def test_a_holding_nobody_knows_and_a_broker_without_brokerage_need_a_look(ask) -> None:
    typo = {"symbol": "INFYY", "quantity": 5000, "average_cost": 1500, "stop": 1425}
    made = ask(held_elsewhere=[typo])
    assert made["decision"] == "REVIEW_REQUIRED" and "INFYY" in why(made)
    for broker in ({}, {"depository": 15}):
        made = ask(broker=broker)
        assert made["decision"] == "REVIEW_REQUIRED" and "brokerage" in why(made)

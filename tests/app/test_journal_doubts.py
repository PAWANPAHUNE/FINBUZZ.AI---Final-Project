"""A slip is asked about before it is saved. From the use check of 25 December 2026."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from finbuzz.harness import approvals
from finbuzz.services import saving
from finbuzz.services.theses import store

from .conftest import member
from .fake_data import FakeData
from .service_help import decide, go_on, run_capability

MONDAY = date(2026, 1, 5)


@pytest.fixture
def market(monkeypatch) -> FakeData:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    fake = FakeData(today=date(2026, 1, 16))
    fake.share("INFY", start=MONDAY, closes=[1160, 1170, 1180, 1190, 1200, 1195, 1190, 1185, 1106])
    return fake


@pytest.fixture
def do(db, founder, market):
    def one(name: str, user=founder, **given) -> dict:
        return run_capability(db, user, f"journal.{name}", given, data=market)

    return one


@pytest.fixture
def answer(db, founder, market, settings):
    def one(run: dict, yes: bool) -> dict:
        decide(settings, db, founder, run, yes)
        return go_on(db, founder, run["id"], data=market)

    return one


def asked(db, user, run: dict) -> str:
    assert run["status"] == "paused" and "Not saved yet" in run["reason"], run["reason"]
    with db.space(user.tenant_id) as conn:
        return next(a["says"] for a in approvals.waiting(conn) if a["run_id"] == run["id"])


def idea(do, **more) -> str:
    given = {"symbol": "INFY", "statement": "Base", "planned_entry": 1160, "stop": 1120, **more}
    return do("new_idea", **given)["result"]["payload"]["data"]["id"]


def bought(do, price=1160, **more) -> str:
    one = idea(do, **more)
    run = do("entry", idea=one, deal={"quantity": 60, "price": price, "day": str(MONDAY)})
    assert run["status"] == "done" and run["result"]["payload"], run["reason"]
    return one


def kinds(db, user, one: str) -> list[str]:
    with db.space(user.tenant_id) as conn:
        return [e["kind"] for e in store.history(conn, one)]


def test_an_entry_ten_times_the_plan_waits_for_a_second_yes(db, founder, do, answer) -> None:
    one = idea(do)
    run = do("entry", idea=one, deal={"quantity": 60, "price": 11610, "day": str(MONDAY)})

    says = asked(db, founder, run)
    assert "₹11,610 is 901% from your planned entry of ₹1,160" in says
    assert "outside the prices of that day" in says and kinds(db, founder, one) == ["made"]

    refused = answer(run, yes=False)
    assert not refused["has_answer"] and "you said no" in refused["reason"]
    assert kinds(db, founder, one) == ["made"]

    again = do("entry", idea=one, deal={"quantity": 60, "price": 11610, "day": str(MONDAY)})
    assert answer(again, yes=True)["result"]["payload"]["data"]["quantity"] == 60
    assert kinds(db, founder, one) == ["made", "opened"]


def test_an_ordinary_entry_is_saved_at_once_and_names_no_market_source(do) -> None:
    run = do("entry", idea=idea(do),
             deal={"quantity": 60, "price": 1165, "day": str(MONDAY)})  # fmt: skip
    assert run["status"] == "done"
    assert {s["provider"] for s in run["result"]["sources"]} == {"you"}


def test_without_prices_it_is_saved_and_says_that_nothing_was_compared(db, founder) -> None:
    empty = FakeData(today=date(2026, 1, 16))
    made = run_capability(
        db, founder, "journal.new_idea", {"symbol": "INFY", "statement": "Base"}, data=empty
    )
    given = {"idea": made["result"]["payload"]["data"]["id"],
             "deal": {"quantity": 1, "price": 1165, "day": str(MONDAY)}}  # fmt: skip
    run = run_capability(db, founder, "journal.entry", given, data=empty)
    assert "not compared with the market" in str(run["result"]["payload"]["notes"])


@pytest.mark.parametrize(
    ("day", "price", "why"),
    [
        ("2026-01-10", 1200, "closed on Saturday, 10 January 2026"),
        ("2026-01-09", 1250, "outside the prices of that day"),
    ],
)
def test_a_sale_that_the_market_does_not_know_is_asked_about(
    db, founder, do, answer, day: str, price: int, why: str
) -> None:
    one = bought(do)
    run = do("exit", idea=one, deal={"quantity": 60, "price": price, "day": day})
    assert why in asked(db, founder, run)
    assert answer(run, yes=True)["result"]["payload"]["data"]["status"] == "closed"


def test_a_stop_beyond_the_last_price_is_asked_about(db, founder, do) -> None:
    one = bought(do, target=1240)
    says = asked(db, founder, do("change_plan", idea=one, stop=1300))
    assert "above the target of ₹1,240" in says and "above the last price, ₹1,106" in says
    assert do("change_plan", idea=one, stop=1100)["status"] == "done"


def test_a_split_entered_twice_is_asked_about(db, founder, do, answer) -> None:
    one = bought(do)
    given = {"idea": one, "day": "2026-01-07", "shares_after": 2}
    assert do("split", **given)["result"]["payload"]["data"]["quantity"] == 120
    run = do("split", **given)
    assert "already recorded a split or bonus for that day, with 2 shares" in asked(
        db, founder, run
    )
    answer(run, yes=False)
    assert kinds(db, founder, one).count("split") == 1


def test_a_corrected_price_is_looked_at_too(db, founder, do) -> None:
    one = bought(do)
    with db.space(founder.tenant_id) as conn:
        entry = next(e["id"] for e in store.history(conn, one) if e["kind"] == "opened")
    run = do("correct", idea=one, entry=entry, right={"price": 11.6}, reason="Typed wrong")
    assert "outside the prices of that day" in asked(db, founder, run)


def test_the_history_shows_the_old_and_the_new_stop(do) -> None:
    one = bought(do)
    do("change_plan", idea=one, stop=1090, target=1250, note="Wider")
    [table] = do("idea", idea=one)["result"]["payload"]["tables"]
    at = table["columns"].index("Changed")
    [row] = [r for r in table["rows"] if r[1] == "changed"]
    assert row[at] == "stop: 1,120 → 1,090, target: none → 1,250"


def test_a_tester_is_asked_without_figures_of_the_market(db, settings, owner, do) -> None:
    from finbuzz.core.contracts import Rights

    ravi = member(settings, owner, "ravi@example.com")
    closed = FakeData(today=date(2026, 1, 16), rights=Rights(store=True, display_owner=True))
    closed.share("INFY", start=MONDAY, closes=[1160, 1170])
    made = run_capability(
        db, ravi, "journal.new_idea", {"symbol": "INFY", "statement": "Base"}, data=closed
    )
    given = {"idea": made["result"]["payload"]["data"]["id"],
             "deal": {"quantity": 1, "price": 11600, "day": str(MONDAY)}}  # fmt: skip
    says = asked(db, ravi, run_capability(db, ravi, "journal.entry", given, data=closed))
    assert "outside the prices of that day" in says and "1,1" not in says


def test_a_target_with_a_digit_too_few_or_too_many_is_asked_about(db, founder, do) -> None:
    one = bought(do, target=1240)
    few = asked(db, founder, do("change_plan", idea=one, target=124))
    assert "target of ₹124" in few and "The target ₹124 is below the last price, ₹1,106" in few
    many = asked(db, founder, do("change_plan", idea=one, target=12400))
    assert "₹12,400 is 1021% from the last price" in many
    assert do("change_plan", idea=one, target=1300)["result"]["payload"]


def test_a_correction_after_a_split_is_compared_with_the_old_plan(do) -> None:
    one = bought(do, 1161)
    assert do("split", idea=one, day="2026-01-08", shares_after=2)["result"]["payload"]
    entry = next(e["id"] for e in do("idea", idea=one)["result"]["payload"]["data"]["history"]
                 if e["kind"] == "opened")  # fmt: skip
    run = do("correct", idea=one, entry=entry, right={"price": 1160}, reason="slip")
    assert run["status"] == "done" and run["result"]["payload"], run["reason"]


def test_the_yes_of_a_tester_shows_what_was_saved(db, settings, owner, monkeypatch) -> None:
    """The prices behind the question are not in the answer, so their terms do not close it."""
    from finbuzz.core.contracts import Rights

    ravi = member(settings, owner, "ravi2@example.com")
    closed = FakeData(today=date(2026, 1, 16), rights=Rights(store=True, display_owner=True))
    closed.share("INFY", start=MONDAY, closes=[1160, 1170])
    made = run_capability(
        db, ravi, "journal.new_idea", {"symbol": "INFY", "statement": "Base"}, data=closed
    )
    given = {"idea": made["result"]["payload"]["data"]["id"],
             "deal": {"quantity": 1, "price": 11600, "day": str(MONDAY)}}  # fmt: skip
    run = run_capability(db, ravi, "journal.entry", given, data=closed)
    decide(settings, db, ravi, run, True)
    after = go_on(db, ravi, run["id"], data=closed)
    assert after["result"]["payload"]["headline"] == "The INFY entry is saved."


def test_the_history_leaves_empty_what_does_not_apply(do) -> None:
    one = idea(do)
    [history] = do("idea", idea=one)["result"]["payload"]["tables"]
    assert history["rows"][0][1:6] == ["made", "", "", "", ""]
    wrong = do(
        "correct", idea=one, entry=int(history["rows"][0][7]), right={"price": 5}, reason="x"
    )
    assert "column Entry of its history" in f"{wrong['reason']} {wrong['result']}"


def test_a_day_that_has_not_come_is_refused_and_not_asked_about(do) -> None:
    one = bought(do)
    later = {"quantity": 60, "price": 1106, "day": "2026-01-17"}  # Tomorrow, a Saturday.
    run = do("exit", idea=one, deal=later)
    assert run["status"] == "done" and "in the future" in run["reason"]

"""What the user says once: kept with its day, shown when used, and asked again in time."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz.services import saving
from finbuzz.services.risk import limits, words
from finbuzz.services.risk.limits import RiskLimits

from .service_help import decide, go_on, run_capability
from .test_risk_gate import GOOD, RATES, key, prices, sold, why

ALL = {"broker": {"flat": 20, "depository": 15}, "posture": "NEW_ENTRY_ALLOWED",
       "journal_complete": True, "first_trade": True}  # fmt: skip
WED = date(2026, 3, 11)


@pytest.fixture
def at(monkeypatch):
    """Sets the clock of the market."""

    def move(day: date, hour: int = 20, minute: int = 0) -> None:
        now = datetime(day.year, day.month, day.day, hour, minute, tzinfo=saving.ZONES["IN"])
        monkeypatch.setattr(saving, "now", lambda market: now.astimezone(saving.ZONES[market]))

    move(WED)
    return move


@pytest.fixture
def me(db, founder, at, settings):
    class Me:
        def say(self, yes: bool = False, **said) -> dict:
            """`yes`: the person agrees when Finbuzz asks first."""
            run = run_capability(db, founder, "risk.say_once", said, data=prices())
            if not yes:
                return run
            decide(settings, db, founder, run)
            return go_on(db, founder, run["id"], data=prices())

        def check(self, order=None, data=None, **given) -> dict:
            asked = {"orders": [GOOD | {"quantity": 10} | (order or {})], "rates": RATES, **given}
            data = data or prices(INFY=1500, TCS=1500)
            run = run_capability(db, founder, "risk.check_trade", asked, data=data)
            assert run["result"]["payload"], run["reason"]
            return run["result"]["payload"]

    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=500000))
    return Me()


def test_the_first_trade_passes_once_you_said_what_only_you_can_know(me) -> None:
    made = me.check()
    said = why(made["data"])
    assert made["data"]["decision"] == "REVIEW_REQUIRED"
    for part in ("journal has no trades", "brokerage", "posture is not known", "outside your"):
        assert part in said
    assert me.say(**ALL)["result"]["payload"]
    made = me.check()
    assert made["data"]["decision"] == "GO", why(made["data"])
    [shown] = [t for t in made["tables"] if "not checked" in t["title"]]
    assert len(shown["rows"]) == 4 and all(r[1] == "2026-03-11" for r in shown["rows"])


@pytest.mark.parametrize(
    ("missing", "says"),
    [("broker", "brokerage"), ("posture", "posture is not known"),
     ("journal_complete", "outside your journal"), ("first_trade", "journal has no trades")],
)  # fmt: skip
def test_each_word_alone_is_missed(me, missing, says) -> None:
    me.say(**{k: v for k, v in ALL.items() if k != missing})
    made = me.check()["data"]
    assert made["decision"] == "REVIEW_REQUIRED" and says in why(made)
    assert len(made["orders"][0]["findings"]) == 1


@pytest.mark.parametrize(
    ("kind", "still", "over"),
    [
        ("posture", WED, date(2026, 3, 12)),
        ("journal_complete", date(2026, 4, 10), date(2026, 4, 11)),
        ("first_trade", date(2026, 3, 31), date(2026, 4, 1)),
        ("broker", date(2028, 1, 3), None),
    ],
)
def test_how_long_a_word_counts(kind, still, over) -> None:
    assert words.counts(kind, WED, still)
    assert over is None or not words.counts(kind, WED, over)
    # A clock that was set back does not make a later word true.
    assert not words.counts(kind, WED, WED - timedelta(1))


def test_a_word_can_be_taken_back_and_an_answer_now_counts_more(me) -> None:
    me.say(**ALL)
    assert "outside your" in why(me.check(only_in_journal=False)["data"])
    me.say(journal_complete=False)
    assert "outside your" in why(me.check()["data"])
    assert me.check(only_in_journal=True)["data"]["decision"] == "GO"


def test_the_stricter_posture_of_the_day_counts(me) -> None:
    me.say(**ALL | {"posture": "REDUCE_ONLY"})
    assert me.check()["data"]["decision"] == "NO_GO"
    assert me.check(posture="NEW_ENTRY_ALLOWED")["data"]["decision"] == "NO_GO"
    me.say(posture="NEW_ENTRY_ALLOWED", yes=True)
    assert me.check()["data"]["decision"] == "GO"
    assert me.check(posture="CASH_PRIORITY")["data"]["decision"] == "NO_GO"


def test_the_word_about_the_first_trade_does_not_hide_a_loss(me, db, founder) -> None:
    me.say(**ALL)
    with db.space(founder.tenant_id) as conn:
        sold(conn, 99, 0)
    assert me.check()["data"]["decision"] == "NO_GO"


def test_a_word_is_for_one_market_and_one_person(me, db, founder, settings, owner) -> None:
    from .conftest import member

    me.say(**ALL)
    with db.space(founder.tenant_id) as conn:
        assert words.read(conn, "US", WED) == words.Words()
    with db.space(member(settings, owner, "ravi@example.com").tenant_id) as conn:
        assert words.read(conn, "IN", WED) == words.Words()


@pytest.mark.parametrize(
    "said",
    [{}, {"broker": {"depository": 15}}, {"broker": {"per_share": 1}},
     {"market": "US", "broker": {"percent": 1}}, {"posture": "ANYTHING"}],
)  # fmt: skip
def test_a_word_that_says_nothing_is_refused(me, db, founder, said) -> None:
    from pydantic import ValidationError

    try:
        run = me.say(**said)
    except ValidationError:
        return
    assert run["result"]["payload"] is None and run["reason"]


def test_the_saved_broker_plan_counts_in_the_size_too(me, db, founder) -> None:
    me.say(broker={"flat": 20, "depository": 15})
    given = {"account": 500000, "entry": 1500, "stop": 1425, "rates": RATES}
    run = run_capability(db, founder, "risk.position_size", given, data=prices())
    assert run["result"]["status"] == "ok"


def test_every_kind_of_word_has_a_line_of_text(db, founder) -> None:
    assert set(words.SAYS) == set(words.Told.model_fields) - {"market"}


def test_an_older_page_does_not_loosen_the_posture_of_today_unseen(me, at) -> None:
    me.say(posture="REDUCE_ONLY")
    asked = me.say(posture="NEW_ENTRY_ALLOWED")
    assert asked["status"] == "paused" and "lets more through" in str(asked["steps"])
    assert "reduce" in why(me.check()["data"]).lower()
    assert me.say(posture="CASH_PRIORITY")["status"] == "done", "stricter needs no question"
    at(WED + timedelta(1))
    assert me.say(posture="NEW_ENTRY_ALLOWED")["status"] == "done", "yesterday is over"

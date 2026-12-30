"""The check before a trade with a saved portfolio. It may only get stricter by it."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from finbuzz.core.db import Database
from finbuzz.services import saving
from finbuzz.services.risk import limits
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .portfolio_help import saved
from .service_help import run_capability
from .test_risk_gate import GOOD, OPEN, deal, key, not_corrected, prices

HELD = {"symbol": "INFY", "quantity": 100, "average_cost": 1400}


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def data():
    return prices(INFY=1500, TCS=3000)


@pytest.fixture
def check(db, founder, data):
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=1_000_000))

    def run(**given) -> dict:
        asked = {**OPEN, "orders": [GOOD], **given}
        made = run_capability(db, founder, "risk.check_trade", asked, data=data)
        return made["result"] | {"reason": made["reason"]}

    return run


def _why(result: dict) -> str:
    assert result["payload"], result["reason"]
    return str(result["payload"]["data"]["orders"])


def _decision(result: dict) -> str:
    return result["payload"]["data"]["decision"]


def test_what_the_portfolio_holds_counts_with_the_order(check, db, web, founder, data) -> None:
    """60 x 1500 alone is 9% of the account. With 100 more at 1500 it is 24%."""
    saved(db, web, founder, data=data, holdings=[HELD])
    alone, whole = check(), check(portfolio="Main")
    typed = check(held_elsewhere=[HELD])
    assert "with what you hold" in _why(whole) and "with what you hold" not in _why(alone)
    assert _decision(whole) == _decision(typed) != "GO"
    assert _why(whole) == _why(typed)
    used = {f["label"]: f["value"] for f in whole["payload"]["facts"]}["Saved portfolio used"]
    assert used.startswith("Main, version 1, counted on")


def test_another_share_in_the_portfolio_changes_nothing(check, db, web, founder, data) -> None:
    saved(db, web, founder, data=data, holdings=[{**HELD, "symbol": "TCS"}])
    assert _why(check(portfolio="Main")) == _why(check())


def test_a_portfolio_answers_whether_more_is_held_elsewhere(check, db, web, founder, data) -> None:
    saved(db, web, founder, data=data, holdings=[{**HELD, "symbol": "TCS"}])
    asks = "you did not say whether you hold INFY"
    assert asks in _why(check(only_in_journal=None))
    assert asks not in _why(check(only_in_journal=None, portfolio="Main"))


@pytest.mark.parametrize(
    ("rows", "more", "says"),
    [
        ([{**HELD, "symbol": "TCS"}], {"counted_on": 8}, "so what you bought since is missing"),
        ([{**HELD, "symbol": "TCS"}, {"name": "Lost row", "quantity": 5}], {}, "not matched"),
        ([{"symbol": "INFY", "quantity": 1}], {}, "has no average cost"),
    ],
)
def test_what_the_portfolio_leaves_open_is_never_a_pass(
    check, db, web, founder, data, rows, more, says
) -> None:
    if days := more.get("counted_on"):
        more = {"counted_on": str(saving.local_day("IN") - timedelta(days))}
    saved(db, web, founder, data=data, holdings=rows, **more)
    made = check(portfolio="Main")
    assert says in _why(made) and _decision(made) != "GO"
    steps = str(made["payload"]["data"]["next"])
    assert "Save your holdings again" in steps


def test_shares_in_both_places_count_twice_and_it_says_so(check, db, web, founder, data) -> None:
    with db.space(founder.tenant_id) as conn:
        today = saving.local_day("IN")
        row = store.create(conn, store.Idea(symbol="INFY", statement="x", stop=1300), key(), today)
        store.open_position(conn, row["id"], key(), deal(1400, 5), today)
    saved(db, web, founder, data=data, holdings=[HELD])
    notes = str(check(portfolio="Main")["payload"]["notes"])
    assert "INFY: in your journal and in Main, and both count" in notes


def test_a_wrong_name_and_both_ways_are_refused(check) -> None:
    made = check(portfolio="Nobody")
    assert made["payload"] is None and "no saved portfolio called Nobody" in made["reason"]
    with pytest.raises(ValidationError, match="one of the two"):
        check(portfolio="Main", held_elsewhere=[HELD])


def test_a_portfolio_does_not_take_back_a_no(check, db, web, founder, data) -> None:
    """You said that you hold some of it outside your journal, and the portfolio has none."""
    saved(db, web, founder, data=data, holdings=[{**HELD, "symbol": "TCS"}])
    made = check(only_in_journal=False, portfolio="Main")
    assert "INFY may be held outside your journal as well" in _why(made) and _decision(made) != "GO"
    # With the share in it, the portfolio is what you meant.
    saved(db, web, founder, data=data, holdings=[{**HELD, "quantity": 1}])
    assert "may be held outside" not in _why(check(only_in_journal=False, portfolio="Main"))


@pytest.mark.parametrize("held", ["INFY", "TCS"])
def test_a_split_that_nobody_can_rule_out_is_never_a_pass(
    check, db, web, founder, data, held
) -> None:
    """The number of shares may be ten times what is saved."""
    not_corrected(data, held)
    saved(db, web, founder, data=data, holdings=[{**HELD, "symbol": held, "quantity": 1}],
          counted_on=str(saving.local_day("IN") - timedelta(5)))  # fmt: skip
    made = check(portfolio="Main")
    if held == "INFY":
        assert "whether INFY had a split or bonus" in _why(made) and _decision(made) != "GO"
        assert "Save your holdings again" in str(made["payload"]["data"]["next"])
    else:
        assert "split or bonus" not in _why(made)

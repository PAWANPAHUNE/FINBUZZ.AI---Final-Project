"""Your own limits: tighter at any time, looser only when nothing is still in the old window."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.services import saving
from finbuzz.services.risk import limits
from finbuzz.services.risk.limits import RiskLimits

from .service_help import decide, go_on, run_capability
from .test_risk_gate import GOOD, OPEN, buy, covered, key, prices, sold, why

OLD = {"account": 500000, "losing_streak": 9, "calm_hours": 24, "pause_sessions": 2}
# For every limit: a value that lets more through, and one that lets less through.
OTHER = {
    "account": (600000, 400000), "daily_loss": (3, 1), "weekly_loss": (6, 4),
    "monthly_loss": (9, 7), "losing_streak": (10, 8), "pause_sessions": (1, 3),
    "risk_per_trade": (2, 0.5), "most_position": (30, 10), "calm_hours": (1, 48),
    "event_days": (0, 10),
}  # fmt: skip


@pytest.fixture
def world(db, founder, settings):
    """The old limits, and nothing lost lately."""

    class World:
        data = prices(INFY=1500, TCS=1500)

        def lose(self, days_ago=1):
            with db.space(founder.tenant_id) as conn:
                sold(conn, 99, days_ago)

        def change(self, yes: bool = True, **new) -> dict:
            """Looser limits ask first. `yes`: the person agrees."""
            given = OLD | new
            run = run_capability(db, founder, "risk.set_limits", given, data=self.data)
            if yes and run["status"] == "paused":
                decide(settings, db, founder, run)
                run = go_on(db, founder, run["id"], data=self.data)
            return run

        def now(self) -> RiskLimits:
            with db.space(founder.tenant_id) as conn:
                return limits.newest(conn, "IN")

        def check(self) -> dict:
            given = {**OPEN, "orders": [GOOD | {"quantity": 10}]}
            run = run_capability(db, founder, "risk.check_trade", given, data=self.data)
            return run["result"]["payload"]["data"]

    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(**OLD))
        sold(conn, 101, 35)
    return World()


def test_every_limit_has_a_direction_and_is_tried_here() -> None:
    """A new limit fails here until somebody says which way is looser."""
    assert set(OTHER) == set(limits.LOOSER) == set(RiskLimits.model_fields) - {"market"}


@pytest.mark.parametrize("name", OTHER)
def test_no_limit_is_loosened_right_after_a_loss(world, name) -> None:
    looser, tighter = OTHER[name]
    world.lose()
    run = world.change(**{name: looser})
    assert run["result"]["payload"] is None and "a loss in TCS" in run["reason"]
    assert name.replace("_", " ") in run["reason"]
    assert world.change(**{name: tighter})["result"]["payload"]


@pytest.mark.parametrize("name", OTHER)
def test_no_limit_is_loosened_while_a_stop_runs(world, db, founder, name) -> None:
    from finbuzz.services.risk import breaker

    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        trip = breaker.Trip("monthly_loss", today, 50000, 40000)
        breaker.keep(conn, "IN", [trip], 0)
    run = world.change(**{name: OTHER[name][0]})
    assert run["result"]["payload"] is None and "monthly loss limit broken" in run["reason"]


@pytest.mark.parametrize("name", OTHER)
def test_no_limit_is_loosened_before_the_results_of_a_share_you_hold(
    world, db, founder, name
) -> None:
    with db.space(founder.tenant_id) as conn:
        buy(conn, quantity=5)
    world.data.event("results", date.today() + timedelta(2), "Quarterly results", "INFY")
    run = world.change(**{name: OTHER[name][0]})
    assert run["result"]["payload"] is None and "Quarterly results of INFY" in run["reason"]


@pytest.mark.parametrize("name", OTHER)
def test_every_limit_can_be_loosened_in_calm_times(world, name) -> None:
    run = world.change(**{name: OTHER[name][0]})
    assert run["result"]["payload"], run["reason"]


@pytest.mark.parametrize("name", OTHER)
def test_a_looser_limit_waits_for_a_yes_and_a_tighter_one_does_not(world, name) -> None:
    """An older tab still shows, and sends, the limits of then."""
    looser, tighter = OTHER[name]
    words = name.replace("_", " ")
    run = world.change(yes=False, **{name: looser})
    assert run["status"] == "paused" and f"looser: {words} from" in str(run["steps"])
    assert getattr(world.now(), name) == getattr(RiskLimits(**OLD), name)
    run = world.change(yes=False, **{name: tighter})
    assert run["status"] == "done" and float(getattr(world.now(), name)) == tighter
    said = " ".join(run["result"]["payload"]["notes"])
    assert f"Changed: {words} from" in said


def test_a_loss_of_this_month_keeps_the_limit_of_the_month(world, db, founder, monkeypatch) -> None:
    from finbuzz.services.risk.limits import refused

    row = {"day": 0.0, "week": 0.0, "month": 700.0}
    old = RiskLimits(**OLD)
    assert refused(old, old.model_copy(update={"monthly_loss": 9}), [], row)
    assert not refused(old, old.model_copy(update={"weekly_loss": 9}), [], row)
    assert not refused(old, old.model_copy(update={"monthly_loss": 7}), [], row)


def test_fewer_event_days_do_not_let_an_order_through_before_the_old_ones_are_over(world) -> None:
    world.data.event("results", date.today() + timedelta(3), "Quarterly results", "INFY")
    assert "Quarterly results" in why(world.check())
    # INFY is not held, so nothing speaks against a shorter window for later.
    saved = world.change(event_days=0)["result"]["payload"]
    assert "old 3 days" in " ".join(saved["notes"])
    made = world.check()
    assert made["decision"] == "REVIEW_REQUIRED" and "Quarterly results" in why(made)


def test_the_old_event_days_end_when_their_time_is_over(world, db, founder) -> None:
    today = saving.local_day("IN")
    world.change(event_days=1)
    with db.space(founder.tenant_id) as conn:
        assert [limits.event_days(conn, "IN", today + timedelta(d)) for d in range(4)] == [
            3,
            2,
            1,
            1,
        ]


def test_covered_answers_like_the_real_engine() -> None:
    assert covered(prices()).events(date.today(), date.today()).notes == ()

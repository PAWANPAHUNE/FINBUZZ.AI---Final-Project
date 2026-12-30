# ruff: noqa: F811
"""Breakout plans and the hold or sell check, each figure worked out by hand beside it."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from finbuzz import sandbox
from finbuzz.services.registry import get
from finbuzz.upstream import source

from .fake_data import FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, rows, typed, world  # noqa: F401
from .service_help import run_capability
from .test_screens_vcp import DAYS, drawn

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
LAST = DAYS[-1].isoformat()
PLANS, TRADES = "Plans, best grade first", "Your open trades"


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.bars_of("M&M", drawn())
    fake.bars_of("FALLING", drawn([(100, 0), (50, len(DAYS) - 1)]))
    fake.share("NIFTY50", start=DAYS[0], days=len(DAYS), price=100, trend=0.02, kind="index")
    return fake


def test_a_plan_has_the_prices_and_the_size_of_the_formula(do, market):
    ask = {"symbols": ["M&M", "FALLING"], "on": LAST, "account": 1_000_000, "open_risk": 0}
    run = do("charts.breakout_plans", ask, data=market)
    [plan] = rows(run, PLANS)
    # The pivot is 98 and 0.6%, the last low 94.08 less 0.6%.
    pivot, low = round(98 * 1.006, 2), round(94.08 * 0.994, 2)
    trigger, most, stop = pivot * 1.001, pivot * 1.02, low * 0.99
    assert plan[0] == "M&M"
    assert plan[2:5] == [pytest.approx(v, abs=0.02) for v in (trigger, most, stop)]
    assert plan[5] == pytest.approx(most + 2 * (most - stop), abs=0.05)
    times = {"textbook": 1.75, "strong": 1.0, "good": 0.75}[plan[1]]
    by_risk = 1_000_000 * 0.005 * times / (most - stop)
    by_size = 1_000_000 * 0.10 / most
    assert plan[6] == pytest.approx(min(by_risk, by_size), abs=2)
    assert plan[8] == pytest.approx(plan[6] * (most - stop), rel=0.01)
    assert run["result"]["payload"]["charts"][0]["marks"][1]["label"] == "Buy above"


def test_no_risk_left_makes_no_plan(do, market):
    ask = {"symbols": ["M&M"], "on": LAST, "account": 1_000_000}
    full = do("charts.breakout_plans", {**ask, "open_risk": 6}, data=market)
    assert full["result"]["payload"] is None and "all the risk" in full["reason"]
    tight = do("charts.breakout_plans", {**ask, "open_risk": 5.9}, data=market)
    assert not rows(tight, PLANS)
    assert rows(tight, "No plan yet") == [["M&M", "your limit for all open risk is used up"]]


def test_your_open_risk_is_asked_and_never_taken_as_none(db, founder, market):
    ask = {"symbols": ["M&M"], "on": LAST, "account": 1_000_000}
    with pytest.raises(ValidationError, match="open_risk"):
        run_capability(db, founder, "charts.breakout_plans", ask, data=market)


def test_a_missing_space_changes_no_number():
    """100,1450 is no number and a date is no price: each line has one reading, or is refused."""
    for text, shares, paid in [
        ("INFY, 100,1450, 2025-11-03", "100", "1450"),
        ("INFY,10,500,2025-11-03", "10", "500"),
        ("INFY, 1,450, 95.5, 2025-11-03", "1450", "95.5"),
    ]:
        [held] = typed("charts.exit_check", "held", text)
        assert held == {"symbol": "INFY", "shares": shares, "paid": paid, "bought": "2025-11-03"}
    with pytest.raises(ValidationError):
        get("charts.exit_check").takes(held=typed("charts.exit_check", "held", "INFY, 10,500"))


def exits(do, market, held: str, **more) -> dict:
    trades = typed("charts.exit_check", "held", held)
    run = do("charts.exit_check", {"held": trades, "on": LAST, **more}, data=market)
    assert run["result"]["payload"], run["reason"]
    return run


@pytest.mark.parametrize(("closes", "paid", "says", "why"), [
    ([100, 101, 102, 101.9], 100, "hold", "no rule is met"),
    ([100, 98, 97.5, 97], 100, "sell", "at or below the stop"),
    # Highest 105.5 with the half rupee of the high; 2% below it is 103.39.
    ([100, 104, 105, 103.3], 100, "sell", "fell too far from its highest price"),
    ([100, 101, 103, 106.1], 100, "sell", "reached the target"),
])  # fmt: skip
def test_each_rule_of_the_moderate_style(do, market, closes, paid, says, why):
    market.bars_of("BETA", _bars(closes))
    run = exits(do, market, f"BETA, 10, {paid}, {DAYS[-4]}")
    [row] = rows(run, TRADES)
    assert row[1:3] == [says, why] and row[7] == pytest.approx(paid * 1.06)


def _bars(closes: list[float]) -> list:
    from finbuzz.data.contracts import Bar

    return [Bar(day=d, open=c, high=c + 0.5, low=c - 0.5, close=c, volume=1e6)
            for d, c in zip(DAYS[-len(closes):], closes, strict=True)]  # fmt: skip


def test_a_split_after_the_purchase_is_not_a_loss(do, market):
    market.bars_of("BETA", _bars([100, 101, 102, 101.9]))
    market.split("BETA", DAYS[-2], 5)
    [row] = rows(exits(do, market, f"BETA, 10, 100, {DAYS[-4]}"), TRADES)
    assert row[1] == "hold" and row[3] == 20
    # The same trade typed with the new count already in it.
    [row] = rows(exits(do, market, f"BETA, 50, 20, {DAYS[-4]}"), TRADES)
    assert row[1] == "hold" and row[3] == 20


def test_what_cannot_be_checked_is_named(do, market):
    run = exits(do, market, f"M&M, 1,000, 95, {DAYS[-3]}\nNOPE, 1, 5, {DAYS[-3]}\n"
                f"FALLING, 1, 500, {DAYS[-3]}")  # fmt: skip
    left = dict(rows(run, "Not checked and why"))
    assert len(rows(run, TRADES)) == 1 and len(left) == 2 and run["result"]["status"] == "partial"
    assert any("far from the price" in v for v in left.values())
    empty = do("charts.exit_check", {}, data=market)
    assert "no open trade" in empty["reason"]

# ruff: noqa: F811
"""The intraday check on Indian hours, with one day whose breakout was made by hand."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz.data.contracts import Bar, Slot
from finbuzz.services import saving
from finbuzz.services.charts import entry

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, world  # noqa: F401

INDIA = saving.ZONES["IN"]
DAYS = weekdays(date(2025, 11, 3), 31)
DAY, BEFORE = DAYS[-1], DAYS[-2]
SLOTS = 75
"""09:15 to 15:30."""


def slot(day: date, n: int, close: float = 99.0, volume: float = 1000, **more) -> Slot:
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=INDIA) + n * timedelta(minutes=5)
    held = {"open": close, "high": close, "low": close, "close": close, "volume": volume, **more}
    return Slot(start=start, **held)


def usual(days: list[date]) -> list[Slot]:
    return [slot(d, n) for d in days for n in range(SLOTS)]


def breakout(at: int = 20, close: float = 101.0, volume: float = 2100, after: float = 101.2):
    """99 all morning. Then up from 99 to 101 in the upper part of the range, on 2.1 times the
    usual volume, and 101.2 in the next five minutes."""
    quiet = [slot(DAY, n) for n in range(at)]
    jump = slot(DAY, at, close, volume, open=99.0, high=close + 0.2, low=99.0)
    return [*quiet, jump, *(slot(DAY, n, after) for n in range(at + 1, SLOTS))]


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 31))
    fake.bars_of("MADE", [Bar(day=d, open=99, high=99, low=99, close=99, volume=75_000)
                          for d in DAYS])  # fmt: skip
    fake.slots_of("MADE", usual(DAYS[:-1]) + breakout())
    return fake


PLAN = {"symbol": "MADE", "pivot": 100, "stop": 96.5, "most": 102, "on": DAY.isoformat(),
        "planned_on": BEFORE.isoformat(), "planned_at": "18:30"}  # fmt: skip


def said(run: dict) -> dict:
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def test_a_breakout_on_indian_hours_by_hand(do, market):
    held = said(do("charts.entry_check", PLAN, data=market))
    # The 21st five minutes run from 10:55 to 11:00. 2,100 against a usual 1,000 is 2.1 times.
    assert held["data"]["status"] == "replay_eligible" and held["data"]["at"] == "11:00"
    facts = {f["label"]: f["value"] for f in held["facts"]}
    assert facts["Volume against the usual"] == 2.1
    assert facts["Price of the next five minutes"] == 101.2
    assert facts["The same with a slip of 0.05%"] == 101.25
    assert facts["Loss for one share at your highest price"] == 5.5
    assert held["charts"][0]["x"][20] == "10:55"


@pytest.mark.parametrize(
    ("rows", "status", "word"),
    [
        (breakout(volume=1400), "skip", "every rule"),
        (breakout(after=102.5), "skip", "outside your range"),
        (breakout(at=74), "skip", "last five minutes"),
        ([slot(DAY, 0, 96.4), *breakout()[1:]], "invalidated", "touched the stop"),
        (breakout()[:5] + breakout()[6:], "data_insufficient", "no price"),
    ],
)
def test_what_is_no_entry(do, market, rows, status, word):
    market.slots_of("MADE", usual(DAYS[:-1]) + rows)
    held = said(do("charts.entry_check", PLAN, data=market))
    assert held["data"]["status"] == status and word in held["headline"]


def test_a_jump_to_the_daily_limit_is_no_entry(do, market):
    """5% above the close before is a usual band: buyers wait and nobody sells."""
    market.slots_of("MADE", usual(DAYS[:-1]) + breakout(close=103.95, after=103.95))
    held = said(do("charts.entry_check", {**PLAN, "pivot": 100, "stop": 99 - 2, "most": 105},
                   data=market))  # fmt: skip
    assert held["data"]["status"] == "locked" and "5%" in held["headline"]


def test_diwali_evening_is_no_day_to_compare_with(do, market):
    evening = DAYS[-10]
    start = datetime(evening.year, evening.month, evening.day, 18, tzinfo=INDIA)
    hour = [slot(evening, 0).model_copy(update={"start": start + n * timedelta(minutes=5)})
            for n in range(12)]  # fmt: skip
    rest = usual([d for d in DAYS[:-1] if d != evening])
    market.slots_of("MADE", [*rest, *hour, *breakout()])
    held = said(do("charts.entry_check", PLAN, data=market))
    assert held["data"]["status"] == "replay_eligible"
    assert evening.strftime("%d %b %Y") in " ".join(held["notes"])


def test_a_hole_in_the_days_before_is_not_looked_over(do, market):
    hole = usual(DAYS[:-1])
    del hole[-40]
    market.slots_of("MADE", hole + breakout())
    run = do("charts.entry_check", PLAN, data=market)
    assert said(run)["data"]["status"] == "data_insufficient"
    assert run["result"]["status"] == "partial"
    same = said(do("charts.entry_check", {**PLAN, "other_days": "same five minutes"}, data=market))
    assert same["data"]["status"] == "replay_eligible"
    assert "less strict" in " ".join(same["notes"])


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"planned_on": DAY.isoformat(), "planned_at": "09:15"}, "between the close"),
        ({"planned_on": BEFORE.isoformat(), "planned_at": "15:29"}, "between the close"),
        ({"planned_at": "half six"}, "hours and minutes"),
        ({"stop": 90}, "8%"),
        ({"stop": 101}, "below the pivot"),
        ({"on": "2025-12-13"}, "closed"),
        ({"on": "2050-01-03"}, "not come"),
    ],
)
def test_what_is_refused(do, market, change, word):
    run = do("charts.entry_check", {**PLAN, **change}, data=market)
    assert run["result"]["payload"] is None and word in run["reason"]


@pytest.mark.parametrize("back", [3, 25])
def test_a_bonus_inside_the_days_stops_the_comparison(do, market, back):
    market.bonus("MADE", DAYS[-back], 2)
    run = do("charts.entry_check", PLAN, data=market)
    assert run["result"]["payload"] is None and "bonus" in run["reason"]


def test_today_says_how_old_the_price_is(do, market, monkeypatch):
    market.slots_of("MADE", usual(DAYS[:-1]) + breakout()[:21])
    now = datetime(DAY.year, DAY.month, DAY.day, 11, 3, tzinfo=INDIA)
    monkeypatch.setattr(entry.saving, "now", lambda market: now)
    held = said(do("charts.entry_check", {**PLAN, "on": None}, data=market))
    assert held["data"]["status"] == "confirmed"
    assert "no live alert" in held["notes"][0] and "11:00" in held["notes"][0]
    # Two minutes later the next five minutes are over.
    monkeypatch.setattr(entry.saving, "now", lambda market: now + timedelta(minutes=2))
    held = said(do("charts.entry_check", {**PLAN, "on": None}, data=market))
    assert held["data"]["status"] == "expired" and "too late" in held["headline"]

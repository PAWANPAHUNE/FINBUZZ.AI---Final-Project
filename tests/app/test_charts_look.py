# ruff: noqa: F811
"""Levels, trend and weekly turns on prices whose turning points were put there by hand."""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import pandas as pd
import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.finance import patterns
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

DAYS = weekdays(date(2024, 1, 1), 320)
LAST = DAYS[-1].isoformat()
# Price and days to it: two tops at 120 and 120.4, two bottoms at 100, the end at 110.
WAY = [(80, 0), (120, 259), (100, 15), (120.4, 15), (100.2, 15), (110, 15)]


def path(corners: list) -> list[float]:
    made = [float(corners[0][0])]
    for (a, _), (b, n) in pairwise(corners):
        made += [a + (b - a) * k / n for k in range(1, n + 1)]
    return made


def flat(values: list[float], volume: float = 1e6) -> list[Bar]:
    return [Bar(day=d, open=v, high=v + 0.5, low=v - 0.5, close=v, volume=volume)
            for d, v in zip(DAYS[-len(values):], values, strict=True)]  # fmt: skip


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.bars_of("M&M", flat(path(WAY)))
    return fake


def test_a_week_that_ends_on_a_holiday_or_a_saturday_stays_one_week():
    days = pd.DatetimeIndex(["2025-01-27", "2025-01-31", "2025-02-01", "2025-02-03"])
    bars = pd.DataFrame({"open": [1, 2, 3, 4], "high": [5, 9, 6, 7], "low": [1, 2, 0.5, 4],
                         "close": [2, 3, 4, 5], "volume": [1, 1, 1, 1]}, index=days)  # fmt: skip
    made = patterns.weekly(bars)
    # The budget session of Saturday 1 February 2025 belongs to the week before.
    assert list(made.index.date) == [date(2025, 2, 1), date(2025, 2, 3)]
    assert list(made.iloc[0]) == [1, 9, 0.5, 4, 3]


def test_levels_are_the_tops_and_bottoms_that_were_drawn(do, market):
    run = do("charts.look", {"symbol": "M&M", "on": LAST}, data=market)
    found = rows(run, "Levels, highest first")
    # Highs stand half a rupee above the drawn price, lows half below it; two turns make a level.
    assert [(r[0], r[1], r[3]) for r in found] == [("above", 120.7, 2), ("below", 99.6, 2)]
    assert found[0][2] == pytest.approx(100 * (120.7 / 110 - 1), abs=0.01)
    change = rows(run, "What would change the picture")
    assert change[0][:2] == ["above ₹120.70", "none known"]
    [candle, rsi, volume] = run["result"]["payload"]["charts"]
    assert len(candle["x"]) == 130 and len(candle["marks"]) == 2
    assert run["result"]["payload"]["headline"].startswith("M&M closed at ₹110 on")


def test_a_split_moves_the_levels_with_the_price(do, market):
    market.split("M&M", DAYS[-20], 5)
    found = rows(do("charts.look", {"symbol": "M&M", "on": LAST}, data=market),
                 "Levels, highest first")  # fmt: skip
    assert [r[1] for r in found] == [pytest.approx(120.7 / 5, abs=0.01),
                                     pytest.approx(99.6 / 5, abs=0.01)]  # fmt: skip


def test_a_share_with_thirty_days_has_no_trend(do, market):
    market.bars_of("NEW", flat([100.0 + n for n in range(30)]))
    run = do("charts.look", {"symbol": "NEW", "on": LAST}, data=market)
    assert "too new" in run["result"]["payload"]["headline"]
    facts = {f["label"]: f["value"] for f in run["result"]["payload"]["facts"]}
    assert facts["Highest price of the year"] is None


def test_an_unknown_share_says_where_to_look(do, market):
    run = do("charts.look", {"symbol": "NOPE", "on": LAST}, data=market)
    assert run["result"]["payload"] is None and "Find an instrument" in run["reason"]


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
@pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here")
def test_a_drawn_weekly_reversal_is_found_and_a_steady_rise_is_not(do, market):
    steady = path([(80, 0), (140, 319)])
    market.bars_of("STEADY", flat(steady))
    # Two weeks before the end: a new high on Monday, and by Friday a close below the week before.
    week = next(n for n in range(300, 312) if DAYS[n].weekday() == 0)
    turned = steady[: week + 1] + [steady[week] - 3 * k for k in range(1, 5)]
    turned[week] += 4
    turned += [turned[-1]] * (320 - len(turned))
    market.bars_of("TURN", flat(turned))
    run = do("charts.weekly_turn", {"symbol": "TURN", "on": LAST}, data=market)
    table = rows(run, "Result for each direction")
    assert table[0][:2] == ["rise", "yes"] and table[1][1] == "no"
    signs = {r[1]: r[2:] for r in rows(run, "The three signs") if r[0] == "rise"}
    key = signs["A new extreme in a week that closed the other way"]
    assert key[0] is True and key[1] == DAYS[week].isoformat()
    calm = do("charts.weekly_turn", {"symbol": "STEADY", "on": LAST}, data=market)
    assert [r[1] for r in rows(calm, "Result for each direction")] == ["no", "no"]

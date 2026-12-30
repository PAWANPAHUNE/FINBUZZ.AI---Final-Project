# ruff: noqa: F811
"""A contraction pattern drawn by hand: the screen must find the drawn pivot and depths."""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
# Price and the number of days to get there: a long rise, then falls of 18%, 9% and 4%.
CORNERS = [(50, 0), (100, 200), (82, 12), (99, 14), (90.09, 9), (98, 10), (94.08, 7), (97, 6)]
DAYS = weekdays(date(2024, 6, 3), 1 + sum(n for _, n in CORNERS))
LEFT = "Left out and why"


def drawn(corners: list = CORNERS, volume: float = 1_000_000) -> list[Bar]:
    way = [float(corners[0][0])]
    for (a, _), (b, n) in pairwise(corners):
        way += [a + (b - a) * k / n for k in range(1, n + 1)]
    made = []
    for n, (day, price) in enumerate(zip(DAYS[-len(way) :], way, strict=True)):
        # Fewer shares change hands as the swings get smaller.
        shares = volume if n < 212 else volume * 0.6 if n < 245 else volume * 0.4
        made.append(Bar(day=day, open=price, high=price * 1.006, low=price * 0.994, close=price,
                        volume=shares))  # fmt: skip
    return made


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.bars_of("M&M", drawn())
    fake.bars_of("FALLING", drawn([(100, 0), (50, len(DAYS) - 1)]))
    fake.bars_of("NEW", drawn()[-20:])
    fake.share("NIFTY50", start=DAYS[0], days=len(DAYS), price=100, trend=0.02, kind="index")
    fake.index("NIFTY500", ["M&M", "FALLING", "NEW"], since=date(2024, 1, 1))
    return fake


ASK = {"index": "NIFTY500", "on": DAYS[-1].isoformat()}


def test_the_drawn_pattern_is_found_with_its_pivot(do, market):
    run = do("screens.vcp", ASK, data=market)
    assert run["result"]["payload"], run["reason"]
    [row] = rows(run, "Graded shares, best first")
    assert row[0] == "M&M" and row[3] is True and row[5] == 3
    # The pivot is the high of the last swing, 98 and 0.6% more. The close is 97.
    assert row[6] == pytest.approx(98 * 1.006, abs=0.01)
    assert row[7] == pytest.approx(100 * (97 / (98 * 1.006) - 1), abs=0.02)
    assert [r[0] for r in rows(run, LEFT)] == ["NEW"]


def test_a_split_inside_the_pattern_changes_nothing(do, market):
    before = do("screens.vcp", ASK, data=market)
    market.split("M&M", DAYS[-15], 5)
    after = do("screens.vcp", ASK, data=market)
    [one], [two] = (rows(r, "Graded shares, best first") for r in (before, after))
    assert two[1] == pytest.approx(one[1], abs=0.2) and two[5] == one[5]
    assert two[6] == pytest.approx(one[6] / 5, abs=0.01)


def test_an_index_without_that_day_stops_the_screen(do, market):
    market._rows["IN", "NIFTY50"].pop()
    run = do("screens.vcp", ASK, data=market)
    assert run["result"]["payload"] is None and "NIFTY50" in run["reason"]

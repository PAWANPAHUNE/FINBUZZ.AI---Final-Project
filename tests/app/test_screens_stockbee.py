# ruff: noqa: F811
"""Momentum burst on made-up prices, against figures worked out by hand."""

from __future__ import annotations

from datetime import date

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
# The last day is 19 January 2026, a holiday in New York on which India trades.
DAYS = [d for d in weekdays(date(2025, 8, 1), 122) if d <= date(2026, 1, 19)]
FITS = "Shares that fit, best grade first"


def quiet(count: int = len(DAYS), price: float = 100.0) -> list[Bar]:
    """Each day one percent wide and closing where it opened."""
    return [Bar(day=d, open=price, high=price * 1.005, low=price * 0.995, close=price,
                volume=200_000) for d in DAYS[-count:]]  # fmt: skip


def burst(count: int = len(DAYS)) -> list[Bar]:
    """The last day opens at 100, closes 6% higher near its high, on five times the volume."""
    last = Bar(day=DAYS[-1], open=100, high=106.5, low=99.5, close=106, volume=1_000_000)
    return [*quiet(count)[:-1], last]


def market() -> FakeData:
    fake = FakeData(today=date(2026, 1, 20))
    fake.bars_of("BURST", burst())
    fake.bars_of("QUIET", quiet())
    fake.bars_of("YOUNG", burst(20))
    fake.bars_of("HALTED", quiet()[:-1])
    fake.index("NIFTY50", ["BURST", "QUIET", "YOUNG", "HALTED"], since=date(2025, 1, 1))
    return fake


ASK = {"index": "NIFTY50", "on": "2026-01-19"}


def test_one_burst_by_hand_and_an_account_of_the_others(do):
    run = do("screens.momentum_burst", ASK, data=market())
    assert run["result"]["payload"], run["reason"]
    [row] = rows(run, FITS)
    # Rise 106/100 - 1 = 6%. Stop at the low, 99.5: a loss of 6.5/106 = 6.13%.
    assert row[0] == "BURST" and row[4] == 106 and row[6] == 6.0
    assert row[-4] == 99.5 and row[-3] == 6.13
    assert {r[0] for r in rows(run, "Left out and why")} == {"YOUNG", "HALTED"}
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "shares_left_out")
    held = run["result"]["payload"]["data"]
    assert (held["looked_at"], held["had_data"]) == (4, 2)


def test_the_same_screen_twice_gives_the_same_list(do):
    one, two = (do("screens.momentum_burst", ASK, data=market()) for _ in range(2))
    assert one["result"]["payload"]["data"] == two["result"]["payload"]["data"]


def test_a_view_of_the_market_nobody_gave_is_named(do):
    without = do("screens.momentum_burst", ASK, data=market())["result"]["payload"]["notes"]
    given = {**ASK, "market_gate": "neutral"}
    chosen = do("screens.momentum_burst", given, data=market())["result"]["payload"]["notes"]
    assert any("You gave no view of the whole market" in n for n in without)
    assert not any("You gave no view" in n for n in chosen)


def test_a_bonus_is_no_fall_and_no_burst(do):
    fake = market()
    fake.bonus("QUIET", DAYS[-1], 2)
    run = do("screens.momentum_burst", ASK, data=fake)
    assert run["result"]["payload"]["data"]["fits"] == ["BURST"]


def test_the_day_before_knows_nothing_of_the_burst(do):
    given = {"symbols": ["BURST", "QUIET"], "on": DAYS[-2].isoformat()}
    run = do("screens.momentum_burst", given, data=market())
    assert run["result"]["payload"]["data"]["fits"] == []


def test_a_share_that_only_moved_widely_and_fell_is_named(do):
    """Seen in the trial of 26 December: five shares "fit" the burst screen, and all had fallen."""
    fake = market()
    wide = Bar(day=DAYS[-1], open=100, high=102, low=96, close=97, volume=1_000_000)
    fake.bars_of("BURST", [*quiet()[:-1], wide])
    run = do("screens.momentum_burst", ASK, data=fake)
    [row] = rows(run, FITS)
    held = run["result"]["payload"]
    assert row[0] == "BURST" and row[5:7] == ["range expansion", -3]
    assert "1 of them fell on that day" in held["headline"]
    assert any(n.startswith("No burst upwards: BURST fell") for n in held["notes"])


def test_a_close_at_the_upper_limit_is_marked(do):
    fake = market()
    locked = Bar(day=DAYS[-1], open=104, high=110, low=103, close=110, volume=1_000_000)
    fake.bars_of("BURST", [*quiet()[:-1], locked])
    [row] = rows(do("screens.momentum_burst", ASK, data=fake), FITS)
    assert "upper limit" in row[-1]


def test_the_hammer_screen_runs_and_accounts_for_every_share(do):
    run = do("screens.exhaustion_hammer", ASK, data=market())
    assert run["result"]["payload"], run["reason"]
    held = run["result"]["payload"]["data"]
    assert held["had_data"] + len(held["left_out"]) == held["looked_at"] == 4


def test_a_hammer_by_hand(do):
    # Up to 200, then ten falling days to 172, then a day that dips to 160 and closes at 171.
    way = [100 + n for n in range(101)][-(len(DAYS) - 11) :]
    way = [100.0] * (len(DAYS) - 11 - len(way)) + way + [200 - 2.8 * n for n in range(1, 11)]
    bars = [Bar(day=d, open=p, high=p * 1.005, low=p * 0.995, close=p, volume=2_000_000)
            for d, p in zip(DAYS, way, strict=False)]  # fmt: skip
    fake = market()
    last = Bar(day=DAYS[-1], open=170, high=172, low=160, close=171, volume=4_000_000)
    fake.bars_of("HAMMER", [*bars, last])
    given = {"symbols": ["HAMMER", "QUIET"], "on": "2026-01-19"}
    run = do("screens.exhaustion_hammer", given, data=fake)
    [row] = rows(run, FITS)
    # Lower wick (170 - 160) / 12 = 83.33% of the day. High 200 * 1.005 = 201: 171/201 - 1.
    assert row[0] == "HAMMER" and row[7] == 83.33
    assert row[5] == pytest.approx(-14.93, abs=0.01)
    # The stop lies a tenth of a percent under the low: 159.84.
    assert row[-4] == 159.84

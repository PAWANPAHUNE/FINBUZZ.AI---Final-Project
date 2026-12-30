# ruff: noqa: F811
"""The ranking by relative strength against five shares worked out by hand."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
START = date(2024, 1, 1)
DAYS = weekdays(START, 300)
AT = {63: -64, 126: -127, 189: -190, 252: -253}
"""Where the first price of each period stands, counted from the end."""
# The price before each period, as a share of the last price of 100.
SHARES = {
    "AAA": (50, 40, 40, 25), "BBB": (80, 80, 50, 50), "CCC": (100, 100, 100, 100),
    "DDD": (125, 100, 80, 80), "EEE": (90, 95, 120, 125),
}  # fmt: skip


def closes(firsts: tuple) -> list[float]:
    made = [100.0] * len(DAYS)
    for at, first in zip(AT.values(), firsts, strict=True):
        made[at] = float(first)
    return made


@pytest.fixture
def five() -> FakeData:
    fake = FakeData(today=date(2025, 6, 30))
    for symbol, firsts in SHARES.items():
        fake.share(symbol, start=START, closes=closes(firsts))
    fake.share("NIFTY50", start=START, closes=closes((100, 100, 100, 80)), kind="index")
    fake.index("NIFTY500", [*SHARES], since=START)
    return fake


ASK = {"index": "NIFTY500", "on": DAYS[-1].isoformat()}


def by_hand(firsts: tuple) -> float:
    return sum(w * (100 / f - 1) * 100 for w, f in zip((0.4, 0.2, 0.2, 0.2), firsts, strict=True))


def test_five_shares_by_hand(do, five):
    run = do("screens.relative_strength", ASK, data=five)
    assert run["result"]["payload"], run["reason"]
    held = {r[1]: r for r in rows(run, "Strongest first")}
    order = sorted(SHARES, key=lambda s: -by_hand(SHARES[s]))
    assert [r[1] for r in rows(run, "Strongest first")] == order == [
        "AAA", "BBB", "DDD", "CCC", "EEE"]  # fmt: skip
    for symbol, firsts in SHARES.items():
        assert held[symbol][4] == pytest.approx(by_hand(firsts), abs=0.006)
        # The index rose 25% over the year only, which counts for a fifth.
        assert held[symbol][5] == pytest.approx(by_hand(firsts) - 5, abs=0.006)
    assert [held[s][2] for s in order] == [100, 75, 50, 25, 0]


def test_a_young_share_is_left_out_and_not_called_weak(do, five):
    five.share("NEW", start=DAYS[-30], closes=[100.0 + n for n in range(30)])
    five.index("NIFTY500", ["NEW"], since=START)
    run = do("screens.relative_strength", ASK, data=five)
    assert [r[0] for r in rows(run, "Left out and why")] == ["NEW"]
    assert run["result"]["status"] == "partial"
    assert "NEW" not in run["result"]["payload"]["data"]["ranks"]


def test_a_split_does_not_change_the_rank(do, five):
    five.split("AAA", DAYS[-20], 5)
    run = do("screens.relative_strength", ASK, data=five)
    assert rows(run, "Strongest first")[0][1] == "AAA"
    assert rows(run, "Strongest first")[0][4] == pytest.approx(by_hand(SHARES["AAA"]), abs=0.006)


def test_a_limit_hides_shares_but_keeps_their_rank(do, five):
    run = do("screens.relative_strength", {**ASK, "least_percentile": 75}, data=five)
    held = run["result"]["payload"]["data"]
    assert held["fits"] == ["AAA", "BBB"] and held["ranks"]["EEE"] == 5


def test_a_symbol_with_a_sign_the_original_refuses_is_ranked_too(do, five):
    """The original stops at the & of M&M, so no list with Mahindra in it could be ranked."""
    five.share("M&M", start=START, closes=closes((50, 50, 50, 50)))
    five.share("J&KBANK", start=DAYS[-30], closes=[100.0 + n for n in range(30)])
    five.index("NIFTY500", ["M&M", "J&KBANK"], since=START)
    run = do("screens.relative_strength", ASK, data=five)
    # Doubled over each period: 100%, less than AAA with 150%.
    assert [r[1] for r in rows(run, "Strongest first")][:2] == ["AAA", "M&M"]
    assert [r[0] for r in rows(run, "Left out and why")] == ["J&KBANK"]


def test_the_limit_of_200_days_works_with_a_short_method_too(do, five):
    given = {**ASK, "method": "3m", "above_200_days": True}
    run = do("screens.relative_strength", given, data=five)
    held = rows(run, "Strongest first")
    # The close of 100 lies above the average of every share that once stood lower, and below that
    # of those that once stood higher.
    assert [r[1] for r in held] == ["AAA", "BBB"] and all(r[-2] is True for r in held)

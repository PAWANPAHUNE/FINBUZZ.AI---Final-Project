# ruff: noqa: F811
"""The model book: setups kept on their day and judged, by hand figures, by what came after."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.services import saving
from finbuzz.upstream import source

from .conftest import member
from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .service_help import run_capability

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAYS = weekdays(date(2025, 8, 1), 122)
SETUP = DAYS[-6]
AFTER = [(104, 109, 103, 108), (108, 112, 107, 110), (110, 113, 109, 112), (112, 112, 110, 111),
         (111, 114, 110, 113)]  # fmt: skip
"""Open, high, low and close of the five days after the burst."""
KEEP = {"symbols": ["BURST", "QUIET"], "on": SETUP.isoformat(), "pattern": "momentum burst"}
EACH = "Your setups, newest first"


def bar(day: date, o: float, h: float, low: float, c: float, volume: float = 200_000) -> Bar:
    return Bar(day=day, open=o, high=h, low=low, close=c, volume=volume)


def burst(after: list = AFTER, count: int = 116) -> list[Bar]:
    """Quiet at 100, then up to 106 with a low of 99.5 on five times the volume."""
    before = [bar(d, 100, 100.5, 99.5, 100) for d in DAYS[-6 - count + 1 : -6]]
    later = [bar(d, *way) for d, way in zip(DAYS[-5:], after, strict=False)]
    return [*before, bar(SETUP, 100, 106.5, 99.5, 106, 1_000_000), *later]


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2026, 1, 25))
    fake.bars_of("BURST", burst())
    fake.bars_of("QUIET", [bar(d, 100, 100.5, 99.5, 100) for d in DAYS])
    return fake


def kept(do, market, **more) -> dict:
    run = do("screens.keep_setups", {**KEEP, **more}, data=market)
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def test_what_came_after_by_hand(do, market):
    assert kept(do, market)["data"]["new"] == 1
    [row] = rows(do("screens.setup_results", {}, data=market), EACH)
    # Paid 106. After five days 113: +6.60%. Best 114: +7.55%. Worst 103: -2.83%.
    assert row[0] == "BURST" and row[3:5] == [106, 99.5]
    assert row[5:8] == [6.6, 7.55, -2.83]
    assert row[-1] == "worked"


def test_the_chosen_number_of_days_counts_also_in_the_groups(do, market):
    """UD-17: the original's summary always takes five days."""
    kept(do, market)
    run = do("screens.setup_results", {"after": 3, "least": 1}, data=market)
    # After three days 112: +5.66%.
    assert rows(run, EACH)[0][5] == 5.66
    groups = rows(run, "Which kinds worked")
    assert groups and {g[4] for g in groups} == {5.66}


def test_a_bonus_afterwards_is_no_stop(do, market):
    kept(do, market)
    market.bonus("BURST", DAYS[-3], 2)
    [row] = rows(do("screens.setup_results", {}, data=market), EACH)
    assert row[3:8] == [53, 49.75, 6.6, 7.55, -2.83] and row[-1] == "worked"


def test_a_jump_below_the_stop_is_sold_at_the_opening(do, market):
    market.bars_of("BURST", burst([(90, 95, 88, 94), *AFTER[1:]]))
    kept(do, market)
    [row] = rows(do("screens.setup_results", {}, data=market), EACH)
    # The stop is 99.5, but the first price of that day was 90.
    assert row[8] == 90 and row[-1] == "stopped out"


def test_a_missing_day_is_named_and_not_stretched(do, market):
    held = burst()
    market.bars_of("BURST", [*held[:-3], *held[-2:]])
    kept(do, market)
    run = do("screens.setup_results", {}, data=market)
    assert run["result"]["status"] == "partial" and rows(run, EACH) == []
    assert DAYS[-3].strftime("%d %b %Y") in rows(run, "Not judged and why")[0][2]


def test_too_young_is_not_a_result(do, market):
    kept(do, market)
    run = do("screens.setup_results", {"on": DAYS[-4].isoformat()}, data=market)
    assert "too young" in run["result"]["payload"]["headline"] and rows(run, EACH) == []


def test_two_at_once_lose_nothing(db, founder, market):
    """UD-16: the original writes its whole book again, without a lock."""
    market.bars_of("OTHER", burst())

    def keep(symbol: str) -> dict:
        given = {**KEEP, "symbols": [symbol]}
        return run_capability(db, founder, "screens.keep_setups", given, data=market)

    with ThreadPoolExecutor(3) as pool:
        made = list(pool.map(keep, ["BURST", "OTHER", "BURST"]))
    assert sum(r["result"]["payload"]["data"]["new"] for r in made) == 2
    with db.space(founder.tenant_id) as conn:
        held = conn.execute("SELECT symbol FROM setups ORDER BY symbol").fetchall()
    assert [r["symbol"] for r in held] == ["BURST", "OTHER"]


def test_another_person_sees_none_of_it(do, db, settings, owner, market):
    kept(do, market)
    other = member(settings, owner, "other@example.com")
    run = run_capability(db, other, "screens.setup_results", {}, data=market)
    assert run["result"]["payload"] is None and "kept" in run["reason"]


def test_a_decision_is_refused_once_the_market_has_opened_again(do, market, monkeypatch):
    said = {"symbol": "BURST", "decision": "enter", "why": "tight base"}
    mine = {"market_allows": True, "decisions": [said]}
    late = datetime(DAYS[-5].year, DAYS[-5].month, DAYS[-5].day, 9, 15, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: late)
    run = do("screens.keep_setups", {**KEEP, **mine}, data=market)
    assert run["result"]["payload"] is None and "opened" in run["reason"]
    monkeypatch.setattr(saving, "now", lambda market: late.replace(hour=9, minute=14))
    assert kept(do, market, **mine)["data"]["new"] == 1


def test_a_decision_for_only_some_of_the_shares_is_asked_for(do, market, monkeypatch):
    market.bars_of("OTHER", burst())
    evening = datetime(SETUP.year, SETUP.month, SETUP.day, 18, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    given = {**KEEP, "symbols": ["BURST", "OTHER"], "market_allows": True,
             "decisions": [{"symbol": "BURST", "decision": "enter", "why": "tight"}]}  # fmt: skip
    run = do("screens.keep_setups", given, data=market)
    assert run["result"]["payload"] is None and "OTHER" in run["reason"]

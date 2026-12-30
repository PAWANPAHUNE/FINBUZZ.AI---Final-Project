"""Top risk and bubble risk, from the form to the saved answer."""

from __future__ import annotations

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.finance import tops
from finbuzz.services.market.common import INDICES as INDICES_NAMES

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, small_market
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer

DAYS = 420
INDICES = ("NIFTYBANK", "NIFTYIT", "NIFTYAUTO", "NIFTYREALTY", "NIFTYMETAL", "NIFTYENERGY",
           "NIFTYPSUBANK", "NIFTYMEDIA", "NIFTYINFRA", "NIFTYFMCG", "NIFTYPHARMA")  # fmt: skip


def whole_market(**more) -> FakeData:
    fake = small_market(DAYS, **more)
    for n, name in enumerate(INDICES):
        index_prices(fake, name, DAYS, 40 + n)
    index_prices(fake, "INDIAVIX", DAYS, 60, trend=0)
    return fake


@pytest.fixture(scope="module")
def calm() -> FakeData:
    return whole_market()


def scores(found: dict) -> dict:
    return found["data"]["parts"]


def test_the_total_is_the_weighted_average_of_its_parts(db: Database, founder: User, calm) -> None:
    found = answer(run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=calm))
    parts = scores(found)
    assert set(parts) == set(tops.WEIGHTS) and None not in parts.values()
    total = sum(parts[n] * w for n, w in tops.WEIGHTS.items())
    assert found["data"]["score"] == pytest.approx(total, abs=0.11)
    assert found["data"]["safety"] == pytest.approx(100 - found["data"]["score"])
    assert "not calibrated for India" in " ".join(found["notes"])
    assert " parts" not in found["headline"]  # all six signs were read


def test_missing_volume_is_left_out_and_said(db: Database, founder: User) -> None:
    fake = whole_market()
    rows = fake._rows["IN", "NIFTYBANK"]
    fake.bars_of("NIFTYBANK", [r.model_copy(update={"volume": 0.0}) for r in rows])
    run = run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=fake)
    found = answer(run)
    assert scores(found)["distribution"] is None
    assert run["result"]["status"] == "partial"
    assert any("Selling days" in n for n in found["notes"])
    assert "from 5 of 6 parts (without selling days)" in found["headline"]


def test_too_little_gives_no_score(db: Database, founder: User) -> None:
    fake = FakeData(today=weekdays(START, 300)[-1])
    index_prices(fake, "NIFTY50", 300, 1)
    index_prices(fake, "INDIAVIX", 300, 2)
    run = run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=fake)
    assert run["result"]["payload"] is None
    assert run["result"]["reason_code"] == "too_few_parts"


def test_a_later_crash_does_not_reach_an_earlier_day(db: Database, founder: User) -> None:
    fake, day = whole_market(), weekdays(START, 400)[-1]
    given = {"index": "NIFTY50", "on": str(day)}
    before = answer(run_capability(db, founder, "market.top_risk", given, data=fake))
    for key, rows in list(fake._rows.items()):
        fake._rows[key] = [
            r if r.day <= day else r.model_copy(update={"close": r.close / 3, "low": r.low / 3})
            for r in rows
        ]
    after = answer(run_capability(db, founder, "market.top_risk", given, data=fake))
    assert after["data"] == before["data"]


def test_bubble_points_and_what_is_not_known(db: Database, founder: User, calm) -> None:
    given = {"index": "NIFTY50", "puts_to_calls": 0.6, "borrowed_growth": 25}
    run = run_capability(db, founder, "market.bubble", given, data=calm)
    found = answer(run)
    parts = found["data"]["parts"]
    assert parts["options"] == 2
    assert parts["new_issues"] is None and parts["speed"] is None  # Under ten years of prices.
    assert found["data"]["possible"] == 15 - 2 * 2
    assert found["data"]["points"] == sum(p for p in parts.values() if p is not None)
    assert run["result"]["status"] == "partial"
    assert "from 4 of 6 measured signs" in found["headline"]


def test_what_you_judge_yourself_needs_a_reason(db: Database, founder: User, calm) -> None:
    given = {"index": "NIFTY50", "puts_to_calls": 0.6, "talk": "Three neighbours opened "
             "accounts this month and asked which share to buy"}  # fmt: skip
    one = answer(run_capability(db, founder, "market.bubble", given, data=calm))
    two = answer(run_capability(db, founder, "market.bubble",
                                {k: v for k, v in given.items() if k != "talk"},
                                data=calm))  # fmt: skip
    assert one["data"]["points"] == two["data"]["points"] + 1


def test_an_index_with_one_day_of_history_says_nothing_about_its_year(
    db: Database, founder: User
) -> None:
    # As Yahoo gives it for Nifty Media.
    fake = whole_market()
    fake.bars_of("NIFTYMEDIA", fake._rows["IN", "NIFTYMEDIA"][-1:], "IN")
    found = answer(run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=fake))
    names = [r[0] for t in found["tables"] if "high of a year" in t["title"] for r in t["rows"]]
    assert "Nifty Media" not in names and len(names) == 7
    assert any("Nifty Media" in n for n in found["notes"])
    assert "Without enough prices for Nifty Media." in found["headline"]


def test_a_leader_without_a_year_of_prices_is_named_in_the_first_line(db, founder) -> None:
    fake = whole_market()
    fake.bars_of("NIFTYIT", fake._rows["IN", "NIFTYIT"][-100:], "IN")
    run = run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=fake)
    assert run["result"]["status"] == "partial"
    said = "Without a whole year of prices, Nifty IT is not among the leading sectors."
    assert said in run["result"]["payload"]["headline"]


def test_a_sector_without_three_months_has_no_rank(db: Database, founder: User) -> None:
    fake = whole_market()
    fake.bars_of("NIFTYMEDIA", fake._rows["IN", "NIFTYMEDIA"][-1:], "IN")
    found = answer(run_capability(db, founder, "sectors.rotation", {"index": "NIFTY50"}, data=fake))
    rows = next(t["rows"] for t in found["tables"] if t["title"].startswith("Sectors"))
    assert "Nifty Media" not in [r[0] for r in rows]
    assert any("Nifty Media" in n for n in found["notes"])
    assert "Only 10 of 11 sector indices could be ranked" in found["headline"]


def without(*names: str) -> FakeData:
    fake = whole_market()
    for name in names:
        fake._rows["IN", name] = []
    return fake


@pytest.mark.parametrize("lost", ["NIFTYPHARMA", "NIFTYFMCG", "NIFTYBANK", "NIFTY50"])
def test_an_index_that_is_missing_is_named_in_the_first_line(db, founder, lost) -> None:
    run = run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=without(lost))
    found = run["result"]["payload"]
    assert run["result"]["status"] == "partial"
    assert f"Without enough prices for {INDICES_NAMES[lost]}." in found["headline"]


def test_the_rotation_needs_three_quarters_of_its_indices_as_the_original_does(
    db: Database, founder: User
) -> None:
    one = answer(run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"},
                                data=without("NIFTYPHARMA")))  # fmt: skip
    assert scores(one)["rotation"] is not None  # 6 of 7
    two = answer(run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"},
                                data=without("NIFTYPHARMA", "NIFTYBANK")))  # fmt: skip
    assert scores(two)["rotation"] is None  # 5 of 7
    assert "Without enough prices for Nifty Bank, Nifty Pharma." in two["headline"]


def after_a_short_session(listed: bool) -> FakeData:
    """Volume is the same every day, but for one short session with almost none. The day after it
    falls, on less volume than a full day."""
    fake = whole_market()
    days = [r.day for r in fake.bars("NIFTY50", START, fake.today).rows]
    special = days[-6]
    for name in ("NIFTY50", "NIFTYBANK"):
        made = []
        for r in fake.bars(name, START, fake.today).rows:
            close = made[-1].close * 0.99 if r.day == days[-5] else r.close
            made.append(r.model_copy(update={
                "close": close, "low": min(r.low, close), "high": max(r.high, close),
                "volume": 50.0 if r.day == special else 900.0 if r.day > special else 1000.0,
            }))  # fmt: skip
        fake.bars_of(name, made)
    fake.set_rule("calendar.in.holidays", [str(special)] if listed else [])
    return fake


@pytest.mark.parametrize(("listed", "counted"), [(True, False), (False, True)])
def test_the_day_after_a_short_session_is_compared_with_the_last_full_day(
    db: Database, founder: User, listed: bool, counted: bool
) -> None:
    fake = after_a_short_session(listed)
    found = answer(run_capability(db, founder, "market.top_risk", {"index": "NIFTY50"}, data=fake))
    assert (scores(found)["distribution"] > 0) is counted

"""Market breadth and shares in an uptrend, from the form to the saved answer."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User

from .fake_data import FakeData, weekdays
from .market_data import START, names, small_market
from .market_data import run_on_last_day as run_capability

GIVEN = {"index": "NIFTY50", "history_days": 120}


def answer(run: dict) -> dict:
    assert run["result"], run["reason"]
    assert run["result"]["payload"], run["result"]
    return run["result"]["payload"]


def fact(found: dict, label: str):
    return next(f["value"] for f in found["facts"] if f["label"] == label)


def by_hand(fake: FakeData, symbols: list[str], day: date, length: int) -> float:
    """Per cent above their average, share by share, from the corrected closes."""
    above = 0
    for symbol in symbols:
        closes = [r.close for r in fake.bars(symbol, START, day).rows][-length:]
        above += closes[-1] > sum(closes) / length
    return 100 * above / len(symbols)


@pytest.fixture(scope="module")
def market() -> FakeData:
    return small_market(trends={"NIFTYIT": 0.25, "NIFTYBANK": -0.2, "NIFTYFMCG": 0.0})


def test_breadth_is_the_share_counted_by_hand(db: Database, founder: User, market) -> None:
    run = run_capability(db, founder, "market.breadth", GIVEN, data=market)

    found = answer(run)
    assert fact(found, "Above the 200-day average") == pytest.approx(
        by_hand(market, names(), market.today, 200), abs=0.06)  # fmt: skip
    assert fact(found, "Above the 50-day average") == pytest.approx(
        by_hand(market, names(), market.today, 50), abs=0.06)  # fmt: skip
    assert 0 <= found["data"]["score"] <= 100
    assert found["data"]["day"] == str(market.today)
    assert "not calibrated for India" in " ".join(found["notes"])
    assert any("Warning flag" in n for n in found["notes"])
    assert (
        "from 3 of 6 parts (without place in the cycle, warning flag, rank in its past)"
        in (found["headline"])
    )


def test_a_day_of_the_past_uses_nothing_that_came_later(db: Database, founder: User) -> None:
    fake = small_market()
    day = weekdays(START, 400)[-1]
    before = answer(run_capability(db, founder, "market.breadth", {**GIVEN, "on": str(day)},
                                   data=fake))  # fmt: skip
    for name in names():  # From the next day on everything falls by nine tenths.
        fake.bars_of(name, [
            r if r.day <= day else r.model_copy(update={"close": r.close / 10, "low": r.low / 10})
            for r in fake._rows["IN", name]
        ])  # fmt: skip
        fake.split(name, day + timedelta(3), 5)
    after = answer(run_capability(db, founder, "market.breadth", {**GIVEN, "on": str(day)},
                                  data=fake))  # fmt: skip
    assert after["data"] == before["data"]
    assert after["data"]["day"] == str(day)


def test_a_bonus_is_not_a_fall(db: Database, founder: User) -> None:
    plain = answer(run_capability(db, founder, "market.breadth", GIVEN, data=small_market()))
    fake = small_market()
    for name in names()[:10]:
        fake.bonus(name, weekdays(START, 410)[-1], 2)
    with_bonus = answer(run_capability(db, founder, "market.breadth", GIVEN, data=fake))
    assert with_bonus["data"] == plain["data"]
    up = run_capability(db, founder, "market.uptrends", GIVEN, data=fake)
    same = run_capability(db, founder, "market.uptrends", GIVEN, data=small_market())
    assert answer(up)["data"] == answer(same)["data"]


def test_too_few_prices_give_no_reading_and_say_who_is_missing(db: Database, founder: User) -> None:
    fake = small_market()
    rows = fake._rows["IN", "IT0"]
    fake.bars_of("IT0", rows[:-1])  # One of thirty has no price on the last day: 96.7%.
    run = run_capability(db, founder, "market.breadth", GIVEN, data=fake)
    assert run["result"]["payload"] is None
    assert run["result"]["reason_code"] == "too_few_members"
    assert "29 of 30" in run["reason"] and "IT0" in run["reason"]


def test_only_members_of_that_day_count(db: Database, founder: User) -> None:
    """A share that joins later must not lift the breadth of the days before."""
    fake = small_market()
    fake.share("STAR", start=START, days=420, trend=0.9)
    fake.index("NIFTY50", ["STAR"], since=weekdays(START, 415)[-1])
    day = weekdays(START, 405)[-1]
    found = answer(run_capability(db, founder, "market.breadth", {**GIVEN, "on": str(day)},
                                  data=fake))  # fmt: skip
    assert fact(found, "Members on that day") == 30


def test_uptrends_by_sector(db: Database, founder: User, market) -> None:
    found = answer(run_capability(db, founder, "market.uptrends", GIVEN, data=market))
    sectors = found["data"]["sectors"]
    assert sectors["NIFTYIT"] > sectors["NIFTYBANK"]
    assert set(sectors) == {"NIFTYIT", "NIFTYBANK", "NIFTYFMCG", "NIFTYPHARMA", "NIFTYENERGY"}
    assert any("Nifty Auto" in n for n in found["notes"])
    assert "Only 5 of 11 sectors have enough members" in found["headline"]
    closes = pd.Series([r.close for r in market.bars("IT0", START).rows])
    assert closes.iloc[-1] > closes.tail(200).mean()


def test_an_unknown_index_says_so(db: Database, founder: User, market) -> None:
    run = run_capability(db, founder, "market.breadth", {**GIVEN, "index": "NOSUCH"}, data=market)
    assert run["result"]["payload"] is None
    assert "NOSUCH" in run["reason"]

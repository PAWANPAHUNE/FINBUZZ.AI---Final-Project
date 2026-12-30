"""Follow-through and distribution days, from the form to the saved answer."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import Bar

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer

PATH = [100 + n * 0.2 for n in range(70)]  # up to 113.8
FALL = [112, 110, 108, 106]
RALLY = [107, 107.2, 107.5, 109.5]


def two(closes: list[float], volumes: list[float], **more) -> FakeData:
    fake = FakeData(today=weekdays(START, len(closes))[-1])
    days = weekdays(START, len(closes))
    rows = [Bar(day=d, open=c, high=c + 0.9, low=c - 0.1, close=c, volume=v)
            for d, c, v in zip(days, closes, volumes, strict=True)]  # fmt: skip
    for name in ("NIFTY50", "NIFTYBANK"):
        fake.share(name, start=START, closes=[1.0], kind="index")
        fake.bars_of(name, more.get(name, rows))
    return fake


CLOSES = [*PATH, *FALL, *RALLY]


def test_a_confirmed_rally_with_both_indices(db: Database, founder: User) -> None:
    fake = two(CLOSES, [100.0] * (len(CLOSES) - 1) + [130.0])
    found = answer(run_capability(db, founder, "market.follow_through", {}, data=fake))
    data = found["data"]
    assert (data["state"], data["dual"], data["days_since"]) == ("follow-through", True, 0)
    # Day 4: 60; +1.86%: 10; above the average volume: 10; both: 15; no day after it: 0.
    assert data["quality"] == 95
    assert data["floor"]["NIFTY50"] == pytest.approx(105.9)


def test_a_close_below_the_follow_through_day_is_said_and_the_parts_add_up(
    db: Database, founder: User
) -> None:
    # One day after it the close is below that day's low (109.4) and above the rally's (105.9).
    fake = two([*CLOSES, 108.0], [100.0] * (len(CLOSES) - 1) + [130.0, 100.0])
    found = answer(run_capability(db, founder, "market.follow_through", {}, data=fake))
    assert (found["data"]["state"], found["data"]["quality"]) == ("follow-through", 59)
    assert "under pressure" in found["headline"] and "still holds" not in found["headline"]
    table = next(t for t in found["tables"] if t["title"].startswith("Quality"))
    assert sum(row[1] for row in table["rows"]) == 59
    assert "low of the follow-through day" in table["rows"][-1][2]


def test_a_market_that_has_recovered_is_not_called_under_pressure(db, founder) -> None:
    closes = [*CLOSES, 108.0, 111.5]
    fake = two(closes, [100.0] * (len(CLOSES) - 1) + [130.0, 100.0, 100.0])
    found = answer(run_capability(db, founder, "market.follow_through", {}, data=fake))
    assert found["data"]["status"] == "confirmed uptrend"
    assert "under pressure" not in found["headline"]
    assert "fell below" in found["headline"] and "confirmed uptrend" in found["headline"]


def test_volume_with_holes_uses_the_fund_and_says_so(db: Database, founder: User) -> None:
    volumes = [100.0] * (len(CLOSES) - 1) + [130.0]
    fake = two(CLOSES, [0.0 if n % 9 == 0 else v for n, v in enumerate(volumes)])
    run = run_capability(db, founder, "market.follow_through", {}, data=fake)
    assert run["result"]["payload"] is None
    assert run["result"]["reason_code"] == "no_volume"
    days = weekdays(START, len(CLOSES))
    for fund in ("NIFTYBEES", "BANKBEES"):
        fake.share(fund, start=START, closes=[1.0], kind="etf")
        fake.bars_of(fund, [Bar(day=d, open=c, high=c + 0.9, low=c - 0.1, close=c, volume=v)
                            for d, c, v in zip(days, CLOSES, volumes, strict=True)])  # fmt: skip
    found = answer(run_capability(db, founder, "market.follow_through", {}, data=fake))
    assert found["data"]["state"] == "follow-through"
    assert "NIFTYBEES" in " ".join(found["notes"])


def test_the_past_day_does_not_know_the_follow_through(db: Database, founder: User) -> None:
    fake = two(CLOSES, [100.0] * (len(CLOSES) - 1) + [130.0])
    before = weekdays(START, len(CLOSES))[-2]
    found = answer(run_capability(db, founder, "market.follow_through", {"on": str(before)},
                                  data=fake))  # fmt: skip
    assert found["data"]["state"] == "rally attempt"


def test_distribution_days_match_a_count_from_the_raw_days(db: Database, founder: User) -> None:
    fake = FakeData(today=weekdays(START, 90)[-1])
    index_prices(fake, "NIFTY50", 90, 3, trend=-0.1)
    index_prices(fake, "NIFTYBANK", 90, 4)
    found = answer(run_capability(db, founder, "market.distribution_days", {}, data=fake))
    rows = fake.bars("NIFTY50", START).rows
    count = 0
    for n in range(len(rows) - 26, len(rows)):
        fell = rows[n].close / rows[n - 1].close - 1 <= -0.002
        later = [r.high for r in rows[n + 1 :]]
        gone = any(h >= rows[n].close * 1.05 for h in later)
        count += fell and rows[n].volume > rows[n - 1].volume and not gone
    assert found["data"]["counts"]["NIFTY50"][2] == count
    assert found["data"]["level"] in ("normal", "caution", "high", "severe")


def test_an_old_index_price_is_not_read_as_today(db: Database, founder: User) -> None:
    fake = two(CLOSES, [100.0] * len(CLOSES))
    fake.bars_of("NIFTYBANK", fake._rows["IN", "NIFTYBANK"][:-3])
    run = run_capability(db, founder, "market.distribution_days", {}, data=fake)
    assert run["result"]["reason_code"] == "old_prices"
    assert "Nifty Bank" in run["reason"]


def test_a_muhurat_session_is_known_as_short(db: Database, founder: User) -> None:
    from finbuzz.services.market.common import short_days

    class Held:
        data = FakeData()

    Held.data.set_rule("calendar.in.holidays", ["2025-10-21"])
    days = [date(2025, 10, 20), date(2025, 10, 21), date(2025, 10, 23), date(2025, 2, 1)]
    assert short_days(Held(), days) == {date(2025, 10, 21), date(2025, 2, 1)}

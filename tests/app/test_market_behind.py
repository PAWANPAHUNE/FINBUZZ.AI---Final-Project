"""The price source is often a day behind. Then the newest day it has is read, and that is said."""

from __future__ import annotations

from datetime import timedelta

import pytest

from .fake_data import FakeData
from .market_data import small_market
from .service_help import run_capability
from .test_news import answer

READ = ("market.distribution_days", "market.follow_through", "market.breadth", "market.top_risk")


def behind(monkeypatch: pytest.MonkeyPatch, days: int) -> FakeData:
    """A market whose prices end `days` trading days before the day the calendar expects."""
    fake = small_market()
    prices, expected = dict(fake._rows), fake.today
    last = [r.day for r in prices["IN", "NIFTY50"]][-1 - days] if days else expected
    for (market, name), rows in prices.items():
        fake.bars_of(name, [r for r in rows if r.day <= last], market)
    monkeypatch.setattr("finbuzz.services.market.common.local_day", lambda *_: expected)
    fake.newest = last  # type: ignore[attr-defined]
    return fake


@pytest.mark.parametrize("name", READ)
def test_the_newest_day_with_prices_is_read_and_named(db, founder, monkeypatch, name) -> None:
    fake = behind(monkeypatch, 1)
    given = {"index": "NIFTY50"} if name in READ[2:] else {}
    if name == "market.breadth":
        given["history_days"] = 120
    found = answer(run_capability(db, founder, name, given, data=fake))
    assert found["data"]["day"] == str(fake.newest)
    assert any("not there yet" in n for n in found["notes"])


def test_nothing_is_said_when_the_prices_are_up_to_date(db, founder, monkeypatch) -> None:
    fake = behind(monkeypatch, 0)
    found = answer(run_capability(db, founder, READ[0], {}, data=fake))
    assert found["data"]["day"] == str(fake.today)
    assert not any("not there yet" in n for n in found["notes"])


def test_a_source_that_is_far_behind_gives_no_reading(db, founder, monkeypatch) -> None:
    run = run_capability(db, founder, READ[0], {}, data=behind(monkeypatch, 6))
    assert run["result"]["status"] == "missing"


def test_a_day_the_user_asks_for_is_never_swapped(db, founder, monkeypatch) -> None:
    fake = behind(monkeypatch, 1)
    run = run_capability(db, founder, READ[0], {"on": str(fake.today)}, data=fake)
    assert run["result"]["status"] == "missing"
    earlier = answer(
        run_capability(db, founder, READ[0], {"on": str(fake.today - timedelta(7))}, data=fake)
    )
    assert not any("not there yet" in n for n in earlier["notes"])

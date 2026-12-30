"""Breakouts that worked and how long falls last, from the form to the saved answer."""

from __future__ import annotations

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User

from .fake_data import weekdays
from .market_data import START, names, small_market
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer

GIVEN = {"index": "NIFTY50"}
YEAR = {**GIVEN, "years": 1}


def given_for(which: str) -> dict:
    return YEAR if which == "market.falls" else GIVEN


def by_hand(fake, symbols: list[str]) -> tuple[int, int]:
    """Won and judged breakouts that finished in the last 20 days, share by share."""
    days = weekdays(START, 420)
    won = judged = 0
    for symbol in symbols:
        rows = fake.bars(symbol, START).rows
        last = -100
        for i in range(63, len(rows) - 1):
            if rows[i].close <= max(r.high for r in rows[i - 63 : i]) or i - last < 20:
                continue
            last = i
            if len(days) - 20 <= i + 5 <= len(days) - 1:
                judged += 1
                won += rows[i + 5].close * 0.999 > rows[i + 1].open * 1.001
    return won, judged


def test_breakouts_counted_by_hand(db: Database, founder: User) -> None:
    fake = small_market(trends={"NIFTYIT": 0.1}, wiggle=1.5)
    found = answer(run_capability(db, founder, "market.breakouts", GIVEN, data=fake))
    won, judged = by_hand(fake, names())
    assert judged > 5
    assert (found["data"]["worked"], found["data"]["judged"]) == (won, judged)
    assert "not calibrated for India" in " ".join(found["notes"])


def test_few_breakouts_give_no_verdict(db: Database, founder: User) -> None:
    fake = small_market(trends={"NIFTYIT": 0.1}, wiggle=1.5)
    found = answer(run_capability(db, founder, "market.breakouts", GIVEN, data=fake))
    if found["data"]["judged"] < 30:
        assert found["data"]["verdict"] == "too few breakouts"


def test_a_split_makes_no_breakout_and_no_fall(db: Database, founder: User) -> None:
    fake, plain = small_market(wiggle=1.2), small_market(wiggle=1.2)
    for name in names()[:12]:
        fake.split(name, weekdays(START, 300)[-1], 5)
    for which in ("market.breakouts", "market.falls"):
        one = answer(run_capability(db, founder, which, given_for(which), data=fake))
        two = answer(run_capability(db, founder, which, given_for(which), data=plain))
        assert one["data"] == two["data"]


def test_falls_by_sector(db: Database, founder: User) -> None:
    fake = small_market(wiggle=1.8)
    found = answer(run_capability(db, founder, "market.falls", YEAR, data=fake))
    data = found["data"]
    assert data["count"] == sum(s["count"] for s in data["groups"].values()) > 10
    assert data["quarter"] <= data["middle"] <= data["three_quarters"] <= data["nine_tenths"]
    assert set(data["groups"]) <= {"NIFTYIT", "NIFTYBANK", "NIFTYFMCG", "NIFTYPHARMA",
                                   "NIFTYENERGY"}  # fmt: skip


def test_the_past_does_not_know_later_prices(db: Database, founder: User) -> None:
    day = weekdays(START, 390)[-1]
    fake = small_market(wiggle=1.5)

    def read() -> list[dict]:
        return [
            answer(run_capability(db, founder, w, {**given_for(w), "on": str(day)}, data=fake))
            for w in ("market.breakouts", "market.falls")
        ]

    before = read()
    for name in names():
        fake.bars_of(name, [r if r.day <= day else r.model_copy(update={"close": r.close / 2})
                            for r in fake._rows["IN", name]])  # fmt: skip
    after = read()
    assert [f["data"] for f in after] == [f["data"] for f in before]


@pytest.mark.parametrize("which", ["market.breakouts", "market.falls"])
def test_a_missing_price_list_gives_no_reading(db: Database, founder: User, which: str) -> None:
    fake = small_market()
    for name in names()[:5]:
        fake.bars_of(name, fake._rows["IN", name][:-1])
    run = run_capability(db, founder, which, given_for(which), data=fake)
    assert run["result"]["reason_code"] == "too_few_members"

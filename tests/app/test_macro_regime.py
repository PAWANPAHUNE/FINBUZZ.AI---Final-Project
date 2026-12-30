"""Macro and crypto regime, from the form to the saved answer."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import Bar
from finbuzz.finance import regimes

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer

DAYS = 700
INDIA = {"NIFTY50": 0.03, "NIFTYNEXT50": 0.08, "NIFTYMIDCAP100": 0.09, "LTGILTBEES": 0.01,
         "NIFTYAUTO": 0.07, "NIFTYFMCG": 0.0}  # fmt: skip


def india(**trends: float) -> FakeData:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    for n, (name, trend) in enumerate({**INDIA, **trends}.items()):
        index_prices(fake, name, DAYS, n + 1, trend, wild=0.05)
    return fake


def test_a_broad_rise_is_called_broadening(db: Database, founder: User) -> None:
    run = run_capability(db, founder, "macro.regime", {}, data=india())
    found = answer(run)
    assert (found["data"]["regime"], found["data"]["score"]) == ("broadening", 80)
    assert found["data"]["missing"] == ["curve", "credit"]
    assert run["result"]["status"] == "partial"
    assert "not calibrated for India" in " ".join(found["notes"])


def test_the_first_line_says_from_how_many_parts(db: Database, founder: User) -> None:
    found = answer(run_capability(db, founder, "macro.regime", {}, data=india()))
    assert "from 4 of 6 parts" in found["headline"]


def test_without_the_ratios_there_is_no_reading(db: Database, founder: User) -> None:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    index_prices(fake, "NIFTY50", DAYS, 1)
    index_prices(fake, "NIFTYMIDCAP100", DAYS, 2)
    run = run_capability(db, founder, "macro.regime", {}, data=fake)
    assert run["result"]["reason_code"] == "too_few_parts"


def test_a_yield_published_later_is_not_used(db: Database, founder: User) -> None:
    fake, day = india(), weekdays(START, 650)[-1]
    for n, on in enumerate(weekdays(START, DAYS)):
        late = on if n < 640 else on + timedelta(60)
        fake.point("in.10y", on, 7.0 + n * 0.001, known_on=late, period="day")
        fake.point("in.2y", on, 6.5, known_on=late, period="day")
    one = answer(run_capability(db, founder, "macro.regime", {"on": str(day)}, data=fake))
    for on in weekdays(START, DAYS)[640:]:
        fake.point("in.10y", on, 1.0, known_on=on + timedelta(61), period="day")
    two = answer(run_capability(db, founder, "macro.regime", {"on": str(day)}, data=fake))
    assert one["data"] == two["data"]


def coins(fake: FakeData, names: tuple[str, ...], days: int = 420) -> None:
    for n, name in enumerate(names):
        price, rows = 100.0, []
        for k in range(days):
            price *= 1 + (0.003 if (k + n) % 3 else -0.002)
            rows.append(Bar(day=fake.today - timedelta(days - 1 - k), open=price, high=price,
                            low=price, close=price, volume=1))  # fmt: skip
        fake.share(name, start=rows[0].day, closes=[1.0], market="CRYPTO", kind="crypto")
        fake.bars_of(name, rows, "CRYPTO")


def test_crypto_score_from_its_parts(db: Database, founder: User) -> None:
    from finbuzz.services.macro.regime import OTHERS

    fake = FakeData(today=date.today() - timedelta(2))
    coins(fake, ("BTC-USD", *OTHERS))
    given = {"on": str(fake.today), "funding_rates": [0.0001, 0.0001]}
    found = answer(run_capability(db, founder, "macro.crypto_regime", given, data=fake))
    parts = {n: s for n, s in found["data"]["parts"].items() if s is not None}
    assert set(regimes.CRYPTO_WEIGHTS) - set(parts) == {"dominance"}
    weight = sum(regimes.CRYPTO_WEIGHTS[n] for n in parts)
    by_hand = sum(s * regimes.CRYPTO_WEIGHTS[n] for n, s in parts.items()) / weight
    assert found["data"]["score"] == pytest.approx(by_hand, abs=0.06)
    assert "from 5 of 6 parts (without bitcoin's share)" in found["headline"]


def test_few_coins_give_no_score(db: Database, founder: User) -> None:
    fake = FakeData(today=date.today() - timedelta(2))
    coins(fake, ("BTC-USD", "ETH-USD"))
    run = run_capability(db, founder, "macro.crypto_regime", {"on": str(fake.today)}, data=fake)
    assert run["result"]["reason_code"] == "too_few_parts"

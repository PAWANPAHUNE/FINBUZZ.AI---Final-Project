"""What has no result says in its first sentence what is missing and what to do next.

Every price, member list and coin here is made up.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data.contracts import DataGap

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, names, small_market
from .service_help import run_capability

TODAY = weekdays(START, 420)[-1]
LONG_AGO = date(2010, 1, 4)
"""A share with one price then has none on any day that is read here."""


class Silent(FakeData):
    """A price source that does not answer for any share or coin."""

    def bars(self, symbol: str, *args, **more):
        if symbol.startswith("TH") or symbol.startswith("BTC"):
            raise DataGap("resting", f"there are no prices of {symbol}: it rests", "provider_error")
        return super().bars(symbol, *args, **more)


def first_sentence(run: dict) -> str:
    assert run["result"]["payload"] is None, run["result"]
    return run["reason"].split(". ")[0]


def test_fund_flows_say_why_and_send_nobody_to_a_website(db: Database, founder: User) -> None:
    run = run_capability(db, founder, "sectors.flows", {}, data=small_market())
    assert first_sentence(run).startswith("The net buying and selling of foreign funds is missing")
    assert "Try again later" in run["reason"] and "nseindia.com" not in run["reason"]


@pytest.mark.parametrize(
    ("data", "step"),
    [(Silent(today=TODAY), "try again later"), (FakeData(today=TODAY), "the page Sources")],
)
def test_themes_without_prices_say_so_and_what_to_do(db, founder, data, step) -> None:
    index_prices(data, "NIFTY50", 420, 1)
    for n in range(5):
        data.share(f"TH{n}", start=LONG_AGO, closes=[1.0])
    given = {"name": "Mine", "shares": [f"TH{n}" for n in range(5)], "only_mine": True}
    run = run_capability(db, founder, "sectors.themes", given, data=data)
    assert first_sentence(run).startswith("Daily prices are missing for the shares of every theme")
    assert step in first_sentence(run) and "0 of 5 shares" in run["reason"]


def test_bubble_without_the_index_says_so_and_what_to_do(db: Database, founder: User) -> None:
    fake = FakeData(today=TODAY)
    fake.share("NIFTY50", start=LONG_AGO, closes=[1.0], kind="index")
    run = run_capability(db, founder, "market.bubble", {"on": str(TODAY)}, data=fake)
    assert first_sentence(run).startswith("Daily prices of the Nifty 50 are missing: see on the")
    assert "the page Sources" in first_sentence(run)


def test_breadth_of_a_wide_index_says_how_many_prices_are_missing(db, founder) -> None:
    fake = small_market()
    lost = [f"LOST{n}" for n in range(20)]
    for name in lost:
        fake.share(name, start=LONG_AGO, closes=[1.0])
    fake.index("NIFTY500", [*names(), *lost], since=START)
    given = {"history_days": 60, "on": str(fake.today)}
    run = run_capability(db, founder, "market.breadth", given, data=fake)
    assert first_sentence(run).startswith("Prices are missing for 20 of 50 members of Nifty 500")
    assert "the page Sources" in first_sentence(run)


def test_crypto_without_bitcoin_says_so_and_what_to_do(db: Database, founder: User) -> None:
    day = date.today() - timedelta(2)
    run = run_capability(db, founder, "macro.crypto_regime", {"on": str(day)},
                         data=Silent(today=day))  # fmt: skip
    assert first_sentence(run).startswith("Bitcoin's daily price for")
    assert "try again later" in first_sentence(run)


def test_young_members_are_not_blamed_on_a_source_that_has_their_price(db, founder) -> None:
    fake = small_market()
    young = [f"NEW{n}" for n in range(20)]
    for name in young:
        fake.share(name, start=weekdays(START, 420)[-10], closes=[100.0] * 10)
    fake.index("NIFTY500", [*names(), *young], since=START)
    given = {"history_days": 60, "on": str(fake.today)}
    run = run_capability(db, founder, "market.breadth", given, data=fake)
    said = first_sentence(run)
    assert said.startswith("20 of 50 members of Nifty 500 have too few earlier prices")
    assert "choose another index" in said and "page Sources" not in run["reason"]


@pytest.mark.parametrize(
    ("id", "given", "starts"),
    [
        ("macro.regime", {"on": str(TODAY)}, "only 0% of the method can be read"),
        ("sectors.rotation", {"on": str(TODAY)}, "only 0 sector indices"),
    ],
)
def test_a_refusal_for_too_few_parts_says_the_next_step_at_once(db, founder, id, given, starts):
    fake = FakeData(today=TODAY)
    index_prices(fake, "NIFTY50", 420, 1)
    run = run_capability(db, founder, id, given, data=fake)
    assert first_sentence(run).startswith(starts)
    assert "the page Sources" in first_sentence(run)


def test_a_bubble_with_no_sign_measured_says_what_to_type(db: Database, founder: User) -> None:
    day = weekdays(START, 100)[-1]
    fake = FakeData(today=day)
    index_prices(fake, "NIFTY50", 100, 1)
    run = run_capability(db, founder, "market.bubble", {"on": str(day)}, data=fake)
    assert first_sentence(run).startswith("none of the measured signs is known: type")


def test_the_cause_named_is_the_one_that_stopped_the_reading(db: Database, founder: User) -> None:
    fake = small_market()
    young = [f"NEW{n}" for n in range(20)]
    for name in young:
        fake.share(name, start=weekdays(START, 420)[-10], closes=[100.0] * 10)
    fake.share("LOST0", start=LONG_AGO, closes=[1.0])  # one without a price is within the limit
    fake.index("NIFTY500", [*names(), *young, "LOST0"], since=START)
    given = {"history_days": 60, "on": str(fake.today)}
    run = run_capability(db, founder, "market.breadth", given, data=fake)
    said = first_sentence(run)
    assert "have too few earlier prices" in said and "later day" not in said


def test_themes_of_young_shares_say_short_history_not_missing_prices(db, founder) -> None:
    fake = FakeData(today=TODAY)
    index_prices(fake, "NIFTY50", 420, 1)
    for n in range(5):
        fake.share(f"TH{n}", start=weekdays(START, 420)[-60], days=60, trend=0.1, seed=n + 1)
    given = {"name": "Mine", "shares": [f"TH{n}" for n in range(5)], "only_mine": True,
             "on": str(TODAY)}  # fmt: skip
    run = run_capability(db, founder, "sectors.themes", given, data=fake)
    said = first_sentence(run)
    assert "less than six months of prices" in said and "missing" not in run["reason"]

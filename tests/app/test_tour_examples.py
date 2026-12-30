"""Every example that the guide offers under "Try it" ends with an answer, on made-up data.

Each runs the values of the service itself, as the button does. What has to be there before, a
portfolio or an account, is made here as the guide says under `first`."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.services import registry
from finbuzz.services.market.common import INDICES
from finbuzz.services.theses import store
from finbuzz.web import tour

from .fake_data import FakeData, weekdays
from .portfolio_help import TYPED, answer, market, saved
from .quant_help import set_rates
from .service_help import run_capability
from .test_theses import deal, key, opened

DAYS = 560
"""Enough for the breadth of 300 days, each with its average of 200."""
LONG = date(2018, 1, 1)


class World:
    """The market up to today, and a person who has done what the guide names under `first`."""

    def __init__(self, db, web, user) -> None:
        self.db, self.web, self.user = db, web, user

    def run(self, name: str, data: object = None, **more) -> dict:
        held = registry.get(name)
        assert held is not None
        run = run_capability(self.db, self.user, name, held.example, data=data, **more)
        assert run["status"] == "done" and run["result"], (name, run["reason"])
        assert run["result"]["payload"], (name, run["reason"])
        return run["result"]["payload"]


def today() -> FakeData:
    data = market(DAYS)
    rows = data._rows["IN", "NIFTY50"]
    start, count = rows[0].day, len(rows)
    members = ["INFY", "HDFCBANK", "SBIN", "ITC", "SUNPHARMA"]
    data.index("NIFTY50", members, since=start)
    for n, name in enumerate(INDICES):
        if name != "NIFTY50":
            data.share(name, start=start, days=count, price=10_000, trend=0.01 * n, wiggle=0.8,
                       seed=40 + n, kind="index")  # fmt: skip
    data.headline("Infosys wins an order of Rs 900 crore (made up)",
                  datetime.now(UTC) - timedelta(2), "INFY")  # fmt: skip
    data.headline("Infosys chief finance officer resigns (made up)",
                  datetime.now(UTC) - timedelta(3), "INFY")  # fmt: skip
    for symbol in members:
        for year in range(5):
            end = date(data.today.year - year - 1, 3, 31)
            for name, value in {
                "revenue": 1000,
                "net_profit": 150,
                "equity": 700,
                "shares": 10,
                "total_debt": 90,
                "operating_cash_flow": 160,
                "ebitda": 260,
                "free_cash_flow": 120,
                "total_assets": 1100,
                "cash": 80,
            }.items():
                data.figure(symbol, name, end, value * (1 - 0.08 * year),
                            known_on=end + timedelta(50),
                            unit="shares" if name == "shares" else "INR")  # fmt: skip
    return data


def plain(world: World, name: str) -> dict:
    return world.run(name, today())


def rates_only(world: World, name: str) -> dict:
    data = today()
    set_rates(data)
    return world.run(name, data)


def with_portfolio(world: World, name: str) -> dict:
    data = today()
    set_rates(data)
    saved(world.db, world.web, world.user, "Main", data=data, holdings=TYPED, cash=50_000)
    return world.run(name, data)


def with_account(world: World, name: str) -> dict:
    data = today()
    held = registry.get("practice.open")
    assert held is not None
    done = run_capability(world.db, world.user, held.id, held.example, data=data)
    if done["status"] == "paused":
        done = answer(world.db, world.web, world.user, done, data=data)
    assert done["result"] and done["result"]["payload"], done["reason"]
    return world.run(name, data)


def with_a_trade(world: World, name: str) -> dict:
    sold = date(2026, 1, 9)
    with world.db.space(world.user.tenant_id) as conn:
        row = opened(conn, 100, 100, stop=95)
        store.reduce(conn, row["id"], key(), deal(100, 110, sold), sold)
    return world.run(name, today())


def years_back(world: World, name: str) -> dict:
    """The years that the example names, with an index of six shares."""
    count = (date(2024, 1, 5) - LONG).days * 5 // 7
    data = FakeData(today=weekdays(LONG, count)[-1])
    set_rates(data)
    members = ["ALDER", "BIRCH", "CEDAR", "ELM", "FERN", "HAZEL"]
    for n, symbol in enumerate([*members, "NIFTY50"]):
        data.share(symbol, start=LONG, days=count, price=100 + 60 * n, trend=0.03, wiggle=1.2,
                   seed=n + 1, kind="index" if symbol == "NIFTY50" else "share")  # fmt: skip
    data.index("NIFTY50", members, since=LONG)
    return world.run(name, data)


HOW: dict[str, Callable[[World, str], dict]] = {
    "portfolio": with_portfolio, "build": with_portfolio, "test": years_back,
    "practice": with_account, "journal": with_a_trade,
    "size": rates_only, "options": rates_only, "tax": rates_only,
}  # fmt: skip
BY_A_PERSON = {
    "evidence": "needs a document; tests/app/test_files_explain.py runs it with one",
    "gym": "a model chooses its steps; tests/app/test_gym*.py run it with scripted ones",
}


@pytest.fixture
def web(settings):
    """The web app's own sign-in to the database, the only one that may say yes."""
    held = Database(settings.app_url)
    held.open()
    yield held
    held.close()


@pytest.mark.parametrize("feature", tour.features(), ids=lambda f: f.key)
def test_the_example_ends_with_an_answer(db, founder, web, feature) -> None:
    held = registry.get(feature.example)
    if held is None:
        pytest.skip("comes with a part that is still being built")
    if feature.key in BY_A_PERSON:
        pytest.skip(BY_A_PERSON[feature.key])
    payload = HOW.get(feature.key, plain)(World(db, web, founder), feature.example)
    assert payload["headline"]
    assert payload["facts"] or payload["tables"]

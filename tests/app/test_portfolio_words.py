"""What a person reads: each figure with its own unit, each amount as money, whole sentences."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database

from .portfolio_help import facts, market, payload, saved
from .service_help import run_capability
from .test_portfolio_build import HELD, _build

COUNT = {"what": "number_of_holdings", "least": 2, "most": 20}
LIMITS = [{"what": "one_holding", "most": 90}, COUNT]


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _titled(run: dict, title: str) -> dict:
    return next(t for t in payload(run)["tables"] if t["title"] == title)


def _column(table: dict, name: str) -> tuple[str, list]:
    at = table["columns"].index(name)
    return table["units"][at], [row[at] for row in table["rows"]]


def test_a_number_of_holdings_is_never_shown_as_a_percent(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=5000, limits=LIMITS)
    seen = run_capability(db, founder, "portfolio.health", {"portfolio": "Main"}, data=data)
    tried = run_capability(
        db, founder, "portfolio.what_if",
        {"portfolio": "Main", "changes": [{"symbol": "INFY", "quantity": -1}]}, data=data,
    )  # fmt: skip
    built = _build(db, founder, data, limits=LIMITS)
    count = str(len(HELD))
    for run, column in ((seen, "Known number"), (tried, "Known number after"),
                        (built, "Known number")):  # fmt: skip
        unit, values = _column(_titled(run, "Limits on the number of holdings"), column)
        assert unit == "holdings" and count in {str(int(float(v))) for v in values}
        for table in payload(run)["tables"]:
            for name, unit in zip(table["columns"], table["units"], strict=False):
                if unit == "%" and "Limit" in table["columns"]:
                    limits = _column(table, "Limit")[1]
                    assert not any("number of holdings" in x for x in limits), (table, name)


def test_plans_stand_side_by_side_with_their_units(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000)
    run = _build(db, founder, data)
    table, plans = _titled(run, "Side by side"), payload(run)["data"]["plans"]
    assert [r[0] for r in table["rows"]] == ["Plan", "First alternative", "Second alternative"]
    for name, unit, key in (("Bought and sold", "INR", "turnover"), ("Charges", "INR", "charges")):
        held, values = _column(table, name)
        assert held == unit
        assert [float(v) for v in values] == [round(float(p[key]), 2) for p in plans]
    assert _column(table, "Volatility in a year")[0] == "%"
    # The amount a person says yes to is written out, never as 0E-13.
    assert all("E" not in str(p["draft"]["cash"]) for p in plans)


def test_all_portfolios_and_an_earlier_day_are_whole_sentences(db, web, founder) -> None:
    data, day = market(), date.today() - timedelta(4)
    for name in ("Main", "Mother"):
        saved(db, web, founder, data=data, name=name, holdings=HELD,
              counted_on=(day - timedelta(1)).isoformat())  # fmt: skip
    every = run_capability(db, founder, "portfolio.health", {"portfolio": "*"}, data=data)
    then = run_capability(db, founder, "portfolio.health",
                          {"portfolio": "Main", "on": day.isoformat()}, data=data)  # fmt: skip
    assert payload(every)["headline"].startswith("All portfolios together are worth ₹")
    assert payload(then)["headline"].startswith("Main was worth ₹")
    assert f" on {day:%d %b %Y}. " in payload(then)["headline"]
    assert facts(then)["Value then"]

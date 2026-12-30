"""A share by its ISIN, from what is stored."""

# ruff: noqa: F811
from __future__ import annotations

import pytest

from finbuzz.data.engine import Engine
from finbuzz.services import data_look

from .data_help import fetching, market, web  # noqa: F401
from .service_help import run_capability

INFY = "INE009A01021"


@pytest.fixture
def do(db, founder):
    def run(given: dict) -> dict:
        return run_capability(db, founder, "data.find", given, data=Engine(db, wait=8))["result"]

    return run


@pytest.fixture
def listed(market) -> None:
    for symbol, name, isin in (("INFY", "Infosys Limited", INFY), ("TCS", "Tata", "INE467B01029")):
        market.execute(
            "INSERT INTO market.instruments (market, symbol, kind, name, isin, currency, source) "
            "VALUES ('IN', %s, 'share', %s, %s, 'INR', 'nse_files')", (symbol, name, isin),
        )  # fmt: skip


@pytest.mark.parametrize("typed", [INFY, INFY.lower(), " INE009A01021 ", "INE 009A 01021"])
def test_a_stored_isin_is_found_and_nobody_outside_is_asked(
    typed, settings, web, listed, do
) -> None:
    with fetching(settings, web):
        found = do({"text": typed})
    [row] = found["payload"]["tables"][0]["rows"]
    assert (row[0], row[4]) == ("INFY", INFY)
    assert "INFY" in found["payload"]["headline"] and web.asked == []


def test_it_works_without_the_fetch_program(listed, do) -> None:
    assert do({"text": INFY})["payload"]["data"]["found"][0]["symbol"] == "INFY"


def test_another_market_is_not_mixed_in(settings, web, listed, do) -> None:
    with fetching(settings, web):
        assert do({"text": INFY, "market": "US"})["payload"] is None


def test_a_slip_in_the_isin_is_named_and_not_searched(settings, web, listed, do) -> None:
    with fetching(settings, web):
        found = do({"text": "INE009A01022"})
    assert found["payload"] is None and found["reason_code"] == "isin_slip" and web.asked == []


def test_a_name_that_somebody_else_gives_for_the_isin_is_not_called_proven(
    settings, web, market, do
) -> None:
    quote = {"symbol": "INFY.NS", "exchange": "NSI", "quoteType": "EQUITY", "longname": "Infosys"}
    web.on("query1.finance.yahoo.com/v1/finance/search", {"quotes": [quote]})
    with fetching(settings, web):
        found = do({"text": INFY})
    assert found["payload"]["tables"][0]["rows"][0][0] == "INFY"
    assert "not stored" in " ".join(found["payload"]["notes"])


def test_an_unknown_isin_says_where_isins_come_from(settings, web, market, do) -> None:
    with fetching(settings, web):
        found = do({"text": INFY})
    assert found["payload"] is None and found["status"] == "missing"


def test_a_name_with_twelve_letters_is_still_a_name(settings, web, market, do) -> None:
    market.execute(
        "INSERT INTO market.instruments (market, symbol, kind, name, currency, source) VALUES "
        "('IN', 'BAJAJHLDNG', 'share', 'Bajaj Holdings', 'INR', 'nse_files')"
    )
    with fetching(settings, web):
        assert do({"text": "bajajholding"})["reason_code"] != "isin_slip"


@pytest.mark.parametrize("name", ["Nifty Alpha 50", "Sensex Next 50", "Indian Hot 50"])
def test_a_name_that_ends_in_a_number_is_no_isin(name) -> None:
    assert data_look._isin(name) == ""

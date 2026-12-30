"""Two sources of one price: a second key, saved files of a few days, and none at all."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import pytest
from pydantic import SecretStr

from finbuzz.data.engine import Engine

from .data_help import YAHOO, _days_until, fetching, market, web, yahoo_chart  # noqa: F401
from .service_help import run_capability

DAYS = _days_until(date.today() - timedelta(1), 20)


@pytest.fixture
def do(db, founder):
    def run(days: int = 20) -> dict:
        given = {"symbol": "INFY", "days": days}
        data = Engine(db, wait=8)
        return run_capability(db, founder, "data.compare_sources", given, data=data)["result"]

    return run


def _saved(market, days: list[date], close: float) -> None:
    for day in days:
        market.execute(
            "INSERT INTO market.prices (source, market, symbol, day, open, high, low, close, "
            "volume) VALUES ('nse_files', 'IN', 'INFY', %s, %s, %s, %s, %s, 1000)",
            (day, *[close] * 4),
        )


def _summary(found: dict) -> dict[str, list]:
    return {r[0]: r[1:] for r in found["payload"]["tables"][0]["rows"]}


def test_one_source_is_said_plainly(settings, market, web, do) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 20))
    with fetching(settings, web):
        found = do()
    assert found["payload"]["headline"].startswith("One source only: Yahoo Finance.")
    assert (found["status"], found["reason_code"]) == ("partial", "one_source")
    assert found["payload"]["facts"][1]["value"] is None
    said = " ".join(found["payload"]["notes"])
    assert "FYERS" in said and "Angel One" in said
    assert "Finbuzz fetches by itself each evening" in said


def test_a_few_saved_days_are_compared_although_the_archive_is_not_whole(
    settings, market, web, do
) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 20))
    _saved(market, DAYS[-3:-1], 10.0)
    _saved(market, DAYS[-1:], 10.4)
    with fetching(settings, web):
        found = do()
    assert found["status"] == "ok" and _summary(found)["NSE (stock exchange)"][2:] == [3, 3, 1]
    assert "1 of 3" in found["payload"]["headline"]


def test_sources_without_a_day_in_common_are_not_called_alike(settings, market, web, do) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 5))
    _saved(market, DAYS[:2], 99.0)
    with fetching(settings, web):
        found = do(days=40)
    assert (found["status"], found["reason_code"]) == ("partial", "no_common_day")
    assert "disagree on 0" not in found["payload"]["headline"]
    assert found["payload"]["facts"][1]["value"] is None


def test_fyers_is_compared_when_its_key_is_there(settings, market, web, do) -> None:
    keyed = settings.model_copy(update={"fyers_app_id": SecretStr("made-up"),
                                        "fyers_access_token": SecretStr("made-up")})  # fmt: skip
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 20))

    def candles(_: object) -> dict:
        rows = [[int(datetime.combine(d, time(4), UTC).timestamp()), 10, 10.6, 9.9,
                 10.5 if d == DAYS[-2] else 10, 1000] for d in DAYS]  # fmt: skip
        return {"s": "ok", "candles": rows}

    web.on("api-t1.fyers.in/data/history", candles)
    with fetching(keyed, web):
        found = do()
    assert found["status"] == "ok"
    [row] = found["payload"]["tables"][1]["rows"]
    assert row[0] == str(DAYS[-2]) and row[3] == "FYERS" and row[5] == 5
    assert "1 of" in found["payload"]["headline"]

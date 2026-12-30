# ruff: noqa: F811
"""Five-minute prices from a made-up Yahoo, through the real queue and table."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta

import pytest

from finbuzz.data.adapters import yahoo
from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import Problem

from .data_help import YAHOO, fetching, market, web  # noqa: F401

FIRST = int(datetime(2025, 12, 16, 3, 45, tzinfo=UTC).timestamp())
"""09:15 in India."""


def reply(stamps: list[int], closes: list, volume: int = 10, currency: str = "INR") -> dict:
    quote = dict.fromkeys(("open", "high", "low", "close"), closes) | {
        "volume": [volume] * len(closes)
    }
    meta = {"currency": currency, "exchangeTimezoneName": "Asia/Kolkata"}
    return {"chart": {"error": None, "result": [
        {"meta": meta, "timestamp": stamps, "indicators": {"quote": [quote]}}]}}  # fmt: skip


def test_running_and_empty_minutes_are_left_out() -> None:
    stamps = [FIRST, FIRST + 300, FIRST + 600, FIRST + 700]
    raw = reply(stamps, [100.123456, None, 101, 102])
    found = yahoo.read_minutes(raw, "IN", "MADE", FIRST + 900)
    # The second had no trade. The last one does not begin on the clock: it is the running one.
    assert [(r.slot.start.timestamp(), r.slot.close) for r in found.slots] == [
        (FIRST, 100.1235), (FIRST + 600, 101)]  # fmt: skip
    early = yahoo.read_minutes(raw, "IN", "MADE", FIRST + 899)
    assert len(early.slots) == 1


@pytest.mark.parametrize(
    ("raw", "code"),
    [({"chart": {"result": []}}, "contract_broken"), (reply([], []), "not_found"),
     (reply([FIRST], [1], currency="USD"), "contract_broken"),
     (reply([FIRST], [None]), "not_found")],
)  # fmt: skip
def test_a_reply_of_another_shape_is_refused(raw, code) -> None:
    with pytest.raises(Problem) as problem:
        yahoo.read_minutes(raw, "IN", "MADE", FIRST + 900)
    assert problem.value.code == code


def test_the_last_whole_answer_takes_the_place_of_the_one_before(
    db, settings, market, web, monkeypatch
) -> None:
    now = int(time.time()) // 300 * 300 - 86400 * 3
    web.on(YAHOO + "INFY.NS", reply([now, now + 300], [100, 101]))
    monkeypatch.setattr("finbuzz.data.engine.MINUTES_EVERY", timedelta(0))
    with fetching(settings, web):
        first = Engine(db, wait=8).minutes("infy", date.today() - timedelta(10))
        market.execute("UPDATE market.requests SET done_at = done_at - interval '9 days'")
        # A split since then: the source halves the old prices.
        web.on(YAHOO + "INFY.NS", reply([now, now + 300, now + 600], [50, 50.5, 51], 20))
        again = Engine(db, wait=8).minutes("INFY", date.today() - timedelta(10))
    assert [s.close for s in first.rows] == [100, 101]
    assert [(s.close, s.volume) for s in again.rows] == [(50, 20), (50.5, 20), (51, 20)]
    assert again.currency == "INR" and not again.source.rights.ai_process


def test_no_answer_is_a_gap(db, settings, market, web) -> None:
    with fetching(settings, web), pytest.raises(DataGap, match="five-minute prices"):
        Engine(db, wait=8).minutes("NOSUCH", date.today())

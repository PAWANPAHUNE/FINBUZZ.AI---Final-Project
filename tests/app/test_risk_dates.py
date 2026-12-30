# ruff: noqa: F401, F811
"""The dates of companies as the real data engine tells them, not the fake one."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from psycopg.rows import dict_row

from finbuzz.data.engine import Engine
from finbuzz.data.found import Found, InstrumentRow
from finbuzz.data.keep import keep
from finbuzz.data.order import over
from finbuzz.services import saving
from finbuzz.services.risk.gate import _events
from finbuzz.services.risk.quotes import quote

from .data_help import YAHOO, fetching, market, web, yahoo_chart


def _list(owner, first, last) -> None:
    owner.execute(
        "INSERT INTO market.files (hash, name, kind, status, first_day, last_day) "
        "VALUES (%s, 'x.csv', 'company events', 'read', %s, %s)", (f"{first}", first, last),
    )  # fmt: skip


def _event(owner, day, symbol, days_ago, kind="results") -> None:
    owner.execute(
        "INSERT INTO market.events (source, market, kind, day, symbol, title, received_at) VALUES "
        "('nse_files', 'IN', %s, %s, %s, 'Results', now() - make_interval(days => %s))",
        (kind, day, symbol, days_ago),
    )  # fmt: skip


def _asked(db) -> str:
    found = _events(SimpleNamespace(data=Engine(db)), ["INFY"], 5, "IN")["INFY"]
    return "; ".join(f.why for f in found)


def test_only_a_list_that_is_new_and_holds_every_day_is_enough(market, db) -> None:
    today = saving.local_day("IN")
    assert "no event calendar" in _asked(db)
    _list(market, today, today + timedelta(2))
    assert "no event calendar" in _asked(db)
    _list(market, today - timedelta(1), today + timedelta(40))
    # Every day is covered, but nothing says when that list was read.
    assert "nobody can say when" in _asked(db)
    _event(market, today + timedelta(20), "TCS", 9)
    assert "newer dates may be missing" in _asked(db)
    # Other files, and entries about the past, say nothing about the age of that list.
    _event(market, today - timedelta(3), "TCS", 1)
    _event(market, today + timedelta(1), "TCS", 0, kind="fo_ban")
    _event(market, today + timedelta(2), "TCS", 0, kind="dividend")
    assert "newer dates may be missing" in _asked(db)
    _event(market, today + timedelta(21), "TCS", 1)
    assert _asked(db) == ""
    _event(market, today + timedelta(3), "INFY", 1)
    assert "Results on" in _asked(db)


def test_on_an_ordinary_evening_the_prices_of_the_real_engine_can_be_used(
    settings, market, web, db
) -> None:
    """The newest close is there, and the source of splits answered in the same minute.

    `today` is the last day that is over: at 2 am a price of the new day cannot exist yet."""
    today = over("IN", datetime.now(UTC))
    market.row_factory = dict_row
    share = InstrumentRow(symbol="INFY", market="IN", kind="share", name="Infosys")
    keep(market, "nse_files", Found(instruments=[share]))
    web.on(YAHOO + "INFY.NS", yahoo_chart([1500.0] * 60, today))
    with fetching(settings, web):
        bars = Engine(db, wait=8).bars("INFY", today - timedelta(14))
        found = quote(SimpleNamespace(data=Engine(db, wait=8)), "INFY", "IN", today)
    assert bars.adjusted and not found.problem and found.last == 1500

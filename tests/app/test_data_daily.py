"""The daily archive, the weekly checks of the sources, and what stays closed at the exchange."""

# ruff: noqa: F811
from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime, timedelta

import httpx
import psycopg
import pytest

from finbuzz.data import canaries, daily
from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.found import Problem
from finbuzz.data.outside import _owner
from finbuzz.data.registry import hosts, pace, sources

from .data_help import YAHOO, _days_until, fetching, market, web, yahoo_chart  # noqa: F401

NSE = "nsearchives.nseindia.com"
NOW = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)  # 19:30 in India
FEED = b"""<rss><channel><item><title>Made Up Ltd</title><link>https://nsearchives.nseindia.com/x</link>
<pubDate>%s</pubDate></item></channel></rss>"""


def _done(conn: psycopg.Connection) -> list[dict]:
    """Waits until every request has an answer."""
    for _ in range(80):
        rows = conn.execute(
            "SELECT source, dataset, key, status, chosen, reason_code, daily FROM market.requests"
        ).fetchall()
        if all(r["status"] in ("done", "failed") for r in rows):
            return rows
        time.sleep(0.1)
    raise AssertionError(rows)


def _switch(owner, founder, source: str, on: bool = True) -> None:
    owner.execute(
        "INSERT INTO settings (tenant_id, name, value) VALUES (%s, %s, %s) "
        "ON CONFLICT (tenant_id, name) DO UPDATE SET value = excluded.value",
        (founder.tenant_id, f"use:{source}", json.dumps(on)),
    )


def test_the_day_of_the_archive_begins_after_the_market_closed() -> None:
    assert daily.day_of(NOW) == date(2026, 12, 23)
    assert daily.day_of(NOW - timedelta(hours=3)) == date(2026, 12, 22)


def test_the_archive_gains_dated_rows_once_a_day(settings, market, web, db) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50))
    web.on("www.rbi.org.in/", FEED % b"Wed, 23 Dec 2026 10:00:00 +0530")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        Engine(db, wait=8).bars("INFY", date.today() - timedelta(60))
        assert daily.run_if_due(conn, NOW) > 5
        assert daily.run_if_due(conn, NOW + timedelta(hours=1)) is None
        conn.execute("NOTIFY market_wanted")
        asked = _done(conn)
        assert daily.run_if_due(conn, NOW + timedelta(days=1)) > 5
    by_plan = {(r["source"], r["dataset"], r["key"]) for r in asked if r["daily"]}
    # Prices can be asked for later. Asking each day would only tell Yahoo what the user holds.
    assert ("yahoo", "prices", "INFY") not in by_plan and ("nse_files", "import", "") in by_plan
    kept = market.execute("SELECT count(*), min(received_at)::date FROM market.news").fetchone()
    assert kept == (1, date.today())


# The exchange


def test_only_the_file_server_of_the_exchange_is_open() -> None:
    """The founder let programs fetch the daily files on 26 December 2026. The website itself,
    with its cookies and its captcha, stays closed."""
    assert sorted(h for h in hosts() if "nse" in h or "bse" in h or "nifty" in h) == [
        "niftyindices.com", NSE,
    ]  # fmt: skip
    assert {s.name for s in hosts()[NSE]} == {"nse_files", "nse_feed", "nse_old_days"}
    # Thousands of files are fetched only after a person said so.
    assert sources()["nse_old_days"].ask_first
    assert not sources()["nse_old_days"].rights.ai_process
    assert pace(NSE) == 5
    for name in ("nse_files", "nse_feed"):
        assert sources()[name].by_founder.since == date(2026, 12, 26)
        assert not sources()[name].ask_first
        assert not sources()[name].rights.ai_process


@pytest.mark.parametrize(
    ("path", "owner"),
    [
        ("/content/cm/BhavCopy_NSE_CM_0_0_0_20261223_F_0000.csv.zip", "nse_files"),
        ("/content/fo/BhavCopy_NSE_FO_0_0_0_20261223_F_0000.csv.zip", "nse_files"),
        ("/content/RSS/Online_announcements.xml", "nse_feed"),
    ],
)
def test_two_sources_share_a_host_and_the_path_says_whose_it_is(path: str, owner: str) -> None:
    assert _owner(httpx.URL(f"https://{NSE}{path}")).name == owner


@pytest.mark.parametrize(
    "address",
    [
        f"https://{NSE}/content/cm/other.csv",
        f"https://{NSE}/content/",
        f"https://{NSE}/content/RSS/../indices/ind_nifty50list.csv",
        f"https://{NSE}/content/RSS/%2e%2e/cm/x.csv",
        f"http://{NSE}/content/RSS/Online_announcements.xml",
        "https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY",
        "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
        "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv",
    ],
)
def test_no_other_page_of_the_exchange_can_be_opened(address: str) -> None:
    with pytest.raises(PermissionError):
        _owner(httpx.URL(address))


@pytest.fixture
def waits(monkeypatch) -> None:
    """No source waits for a switch now. The switch itself must still hold for the next one."""
    held = sources()["nse_feed"].model_copy(update={"ask_first": True})
    monkeypatch.setitem(sources(), "nse_feed", held)


def test_without_the_founders_switch_the_feed_is_never_asked(
    settings, market, web, db, founder, waits
) -> None:
    web.on(NSE, FEED % b"Wed, 23 Dec 2026 10:00:00 +0530")
    # The worker asks although the switch is off, and a tester's switch does not count.
    market.execute("UPDATE auth.users SET user_class = 'tester'")
    _switch(market, founder, "nse_feed")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        with db.shared() as worker:
            worker.execute("SELECT market.ask('nse_feed', 'news', '', '', '1900-01-01')")
        daily.run_if_due(conn, NOW)
        conn.execute("NOTIFY market_wanted")
        asked = [r for r in _done(conn) if r["source"] == "nse_feed"]
        with pytest.raises(DataGap):
            Engine(db, wait=8).news()
    assert [r["reason_code"] for r in asked] == ["switched_off"]
    assert not [a for a in web.asked if "nse" in a]


def test_with_the_switch_the_feed_is_asked_and_off_again_stops_it(
    settings, market, web, db, founder, waits
) -> None:
    web.on(NSE, FEED % b"Wed, 23 Dec 2026 10:00:00 +0530")
    _switch(market, founder, "nse_feed")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        daily.run_if_due(conn, NOW)
        conn.execute("NOTIFY market_wanted")
        _done(conn)
        assert {a for a in web.asked if "nse" in a} and all(
            a.startswith(f"{NSE}/content/RSS/") for a in web.asked if "nse" in a
        )
        web.asked.clear()
        _switch(market, founder, "nse_feed", on=False)
        daily.run_if_due(conn, NOW + timedelta(days=1))
        conn.execute("NOTIFY market_wanted")
        _done(conn)
    assert not [a for a in web.asked if "nse" in a]


def test_no_program_can_turn_a_switch_on(settings, market, db, founder) -> None:
    turn_on = "INSERT INTO settings (tenant_id, name, value) VALUES (%s, 'use:nse_feed', 'true')"
    with pytest.raises(psycopg.Error, match="only a person"), db.space(founder.tenant_id) as conn:
        conn.execute(turn_on, (founder.tenant_id,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.shared() as conn:
        conn.execute("INSERT INTO market.requests (source, dataset, chosen) VALUES "
                     "('nse_feed', 'news', true)")  # fmt: skip
    with psycopg.connect(settings.fetcher_url, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(turn_on, (founder.tenant_id,))
        conn.execute("INSERT INTO market.requests (source, dataset, chosen) VALUES "
                     "('nse_feed', 'news', true)")  # fmt: skip
        conn.execute("UPDATE market.requests SET chosen = true")
        assert conn.execute("SELECT chosen FROM market.requests").fetchall() == [(False,)]


# The fetch program sees the market and nothing else


def test_the_fetch_program_cannot_read_what_belongs_to_a_user(settings, market) -> None:
    with psycopg.connect(settings.fetcher_url, autocommit=True) as conn:
        tables = conn.execute(
            "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n "
            "ON n.oid = c.relnamespace WHERE c.relkind IN ('r', 'v', 'm', 'p') "
            "AND n.nspname NOT IN ('pg_catalog', 'information_schema') "
            "AND n.nspname <> 'market' AND has_table_privilege(c.oid, 'SELECT')"
        ).fetchall()
        assert tables == []
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM public.runs")


def test_a_request_that_was_cut_off_is_taken_up_again(settings, market, web) -> None:
    market.execute("INSERT INTO market.requests (source, dataset, market, key, status) VALUES "
                   "('yahoo', 'prices', 'IN', 'INFY', 'working')")  # fmt: skip
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 5))
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        assert [r["status"] for r in _done(conn)] == ["done"]


# Checks of the sources


def _check(settings, market, web, source: str) -> tuple:
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        conn.execute("INSERT INTO market.requests (source, dataset) VALUES (%s, 'check')",
                     (source,))  # fmt: skip
        conn.execute("NOTIFY market_wanted")
        _done(conn)
    return market.execute(
        "SELECT check_result, coalesce(rests_until > now(), false) FROM market.source_state "
        "WHERE source = %s", (source,),
    ).fetchone()  # fmt: skip


def _yields(column: str, value: str) -> str:
    return f"Date,2 Yr,{column}\n{_days_until(date.today(), 1)[0]:%m/%d/%Y},4.10,{value}\n"


TREASURY = "home.treasury.gov/resource-center/"


def test_a_source_that_answers_as_agreed_passes(settings, market, web) -> None:
    web.on(TREASURY, _yields("10 Yr", "4.5"))
    said, rests = _check(settings, market, web, "treasury")
    assert said.startswith("answered as agreed") and not rests
    assert market.execute("SELECT count(*) FROM market.figures").fetchone() == (0,)


@pytest.mark.parametrize(
    ("reply", "why"),
    [(_yields("10 Yr", "450"), "unit or meaning"), (_yields("10-Year", "4.5"), "other columns"),
     ("Date,2 Yr,10 Yr\n01/02/2020,1.5,1.9\n", "no longer renewed")],
)  # fmt: skip
def test_a_lost_column_a_new_unit_and_old_data_are_noticed(
    settings, market, web, reply, why
) -> None:
    web.on(TREASURY, reply)
    said, rests = _check(settings, market, web, "treasury")
    assert why in said and rests


def test_every_check_asks_a_source_that_exists() -> None:
    from finbuzz.data.adapters import adapters

    for source, asked in canaries.ALL.items():
        assert (source, asked.dataset) in adapters() and not sources()[source].unused
        with pytest.raises(Problem):
            canaries.judge(source, canaries.Found())

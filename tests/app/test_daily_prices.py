"""The price part of the daily archive: whole lists, one question a share, never a holding."""

# ruff: noqa: F811
from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from finbuzz.data import canaries, daily, lists, power
from finbuzz.data.engine import Engine
from finbuzz.data.order import INDIA

from .data_help import YAHOO, _days_until, fetching, market, web, yahoo_chart  # noqa: F401

SHARES = ("INFY", "TCS", "ITC", "SBIN")


@pytest.fixture(autouse=True)
def full_battery(monkeypatch) -> None:
    monkeypatch.setattr(power, "enough", lambda: True)


def past_days(count: int) -> list[date]:
    """Weekdays that are over, the newest last."""
    return _days_until(date.today() - timedelta(1), count)


def evening(day: date) -> datetime:
    return datetime.combine(day, daily.AFTER, INDIA) + timedelta(minutes=30)


def is_open(market, days: list[date], open_: bool = True) -> None:
    """A saved list of holidays counts before the rule book, so no real holiday disturbs a test."""
    for day in days:
        market.execute(
            "INSERT INTO market.special_days VALUES ('IN', %s, %s, 'made up', 'nse_files') "
            "ON CONFLICT (market, day) DO UPDATE SET open = excluded.open",
            (day, open_),
        )


def member(market, index: str, *symbols: str, until: date | None = None) -> None:
    for symbol in symbols:
        market.execute(
            "INSERT INTO market.members (index_name, symbol, since, until, known_to, source) "
            "VALUES (%s, %s, '2015-01-01', %s, current_date, 'index_history')",
            (index, symbol, until),
        )


def asked_by_a_person(market, dataset: str, key: str, days_ago: int = 0) -> None:
    source = "yahoo" if dataset == "prices" else "index_history"
    market.execute(
        "INSERT INTO market.requests (source, dataset, market, key, status, asked_at, done_at) "
        "VALUES (%s, %s, 'IN', %s, 'done', now() - make_interval(days => %s), "
        "now() - make_interval(days => %s))",
        (source, dataset, key, days_ago, days_ago),
    )


def used_list(market, index: str = "NIFTY50", symbols: tuple[str, ...] = SHARES) -> None:
    member(market, index, *symbols)
    asked_by_a_person(market, "members", index)


def answers(web, end: date, *symbols: str, closes: int = 30) -> None:
    for symbol in symbols:
        web.on(f"{YAHOO}{symbol}", yahoo_chart([10.0] * closes, end))


def one_evening(conn, now: datetime, own_shares: bool = False) -> None:
    """What the loop of the fetch program does until nothing is left.

    The made-up Yahoo cannot answer the weekly check. Were it due, Yahoo would rest after it, and
    whether the prices came first would be chance."""
    conn.execute("UPDATE market.source_state SET checked_at = now() WHERE source = 'yahoo'")
    for _ in range(200):
        put = daily.run_if_due(conn, now, own_shares)
        conn.execute("NOTIFY market_wanted")
        _settle(conn)
        if not put:
            return
    raise AssertionError("the pass does not end")


def _settle(conn) -> None:
    for _ in range(400):
        left = conn.execute(
            "SELECT count(*) AS n FROM market.requests WHERE status IN ('queued', 'working')"
        ).fetchone()["n"]
        if not left:
            return
        time.sleep(0.02)
    raise AssertionError("a request was not answered")


def price_questions(web) -> list[tuple[str, date]]:
    """Whom Yahoo was asked about, and from which day on. Not its weekly check."""
    check = canaries.CANARIES["yahoo"]
    asked = [
        (r.url.path.rsplit("/", 1)[1].removesuffix(".NS").replace("%5E", "^"),
         datetime.fromtimestamp(int(r.url.params["period1"]), UTC).date())
        for r in web.requests if "/chart/" in r.url.path
    ]  # fmt: skip
    return [a for a in asked if a != (check.key, check.on)]


def shares_asked(web) -> list[str]:
    return sorted(s for s, _ in price_questions(web) if not s.startswith("^"))


def test_the_first_evening_fills_ten_years_and_the_second_asks_only_the_new_days(
    settings, market, web
) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market)
    answers(web, first, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        filled = dict(price_questions(web))
        assert filled == dict.fromkeys([*SHARES, "^NSEI"], date(first.year - 10, 1, 1))
        web.requests.clear()
        answers(web, second, *SHARES, "^NSEI")
        one_evening(conn, evening(second))
        # Some days more than the new one, so that a price that was corrected since is seen.
        assert dict(price_questions(web)) == dict.fromkeys(filled, first - timedelta(10))
        assert len(price_questions(web)) == 5
        web.requests.clear()
        one_evening(conn, evening(second) + timedelta(hours=1))
        assert price_questions(web) == []
    held = market.execute("SELECT DISTINCT max(day) FROM market.prices GROUP BY symbol").fetchall()
    assert held == [(second,)]


def test_before_the_evening_the_new_day_is_not_asked(settings, market, web) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market)
    answers(web, first, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        web.requests.clear()
        one_evening(conn, evening(second) - timedelta(hours=2))
    assert price_questions(web) == []


def test_a_holiday_asks_nothing(settings, market, web) -> None:
    first, second = past_days(2)
    is_open(market, [first])
    is_open(market, [first + timedelta(n) for n in range(1, (second - first).days + 1)], False)
    used_list(market)
    answers(web, first, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        web.requests.clear()
        one_evening(conn, evening(second))
    assert price_questions(web) == []


def test_a_share_that_fails_stops_nobody_and_is_asked_again_the_next_day(
    settings, market, web
) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market)
    answers(web, first, "INFY", "ITC", "SBIN", "^NSEI")  # TCS is not known: 404.
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        assert shares_asked(web) == sorted(SHARES)
        web.requests.clear()
        one_evening(conn, evening(first) + timedelta(hours=2))
        assert shares_asked(web) == []
        answers(web, second, *SHARES, "^NSEI")
        one_evening(conn, evening(second))
    assert dict(price_questions(web))["TCS"] == date(second.year - 10, 1, 1)
    held = market.execute("SELECT count(DISTINCT symbol) FROM market.prices").fetchone()
    assert held == (5,)


def test_no_more_than_the_ceiling_in_a_day_and_the_longest_waiting_first(
    settings, market, web, monkeypatch
) -> None:
    monkeypatch.setattr(daily, "MOST_PRICES", 3)
    days = past_days(3)
    is_open(market, days)
    used_list(market)
    seen = []
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        for day in days:
            web.requests.clear()
            answers(web, day, *SHARES, "^NSEI")
            one_evening(conn, evening(day))
            seen.append(shares_asked(web))
            assert len(price_questions(web)) == 3
    assert not set(seen[0]) & set(seen[1]) and sorted(seen[0] + seen[1]) == sorted(SHARES)
    assert set(seen[2]) == set(seen[0])


def test_a_price_that_was_changed_later_is_kept_beside_the_old_one(settings, market, web) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market, symbols=("INFY",))
    answers(web, first, "^NSEI")
    web.on(f"{YAHOO}INFY", yahoo_chart([10.0, 11.0, 12.0], first))
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        web.on(f"{YAHOO}INFY", yahoo_chart([10.0, 11.0, 12.5, 13.0], second))
        one_evening(conn, evening(second))
    rows = market.execute(
        "SELECT close, replaced_at IS NULL FROM market.prices WHERE symbol = 'INFY' AND day = %s "
        "ORDER BY received_at", (first,),
    ).fetchall()  # fmt: skip
    assert rows == [(12.0, False), (12.5, True)]


# What a provider may learn


def test_a_share_that_is_in_no_list_is_asked_only_when_the_owner_wants_it(
    settings, market, web
) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market)
    asked_by_a_person(market, "prices", "MYSHARE")
    answers(web, first, *SHARES, "^NSEI", "MYSHARE")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        assert "MYSHARE" not in shares_asked(web)
        one_evening(conn, evening(second), own_shares=True)
        assert "MYSHARE" in shares_asked(web)


def test_the_setting_for_own_shares_is_off_until_it_is_switched_on(settings) -> None:
    assert settings.finbuzz_daily_own_shares is False


def test_a_list_nobody_used_is_not_renewed(settings, market, web) -> None:
    [day] = past_days(1)
    is_open(market, [day])
    member(market, "NIFTY50", *SHARES)
    asked_by_a_person(market, "members", "NIFTY50", days_ago=31)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        assert lists.renewed(conn) == []
        one_evening(conn, evening(day))
    assert price_questions(web) == []


def test_a_screen_over_a_list_counts_as_use_and_a_look_at_one_share_does_not(
    settings, market, web
) -> None:
    """The members are renewed by the archive itself, so a person's work asks only for prices."""
    member(market, "NIFTY50", *SHARES)
    asked_by_a_person(market, "prices", "INFY")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        assert lists.renewed(conn) == []
        for symbol in SHARES[1:]:
            asked_by_a_person(market, "prices", symbol)
        assert lists.renewed(conn) == [("IN", "NIFTY50"), *(("IN", s) for s in sorted(SHARES))]


def test_a_renewed_share_goes_by_its_name_of_today(settings, market, web) -> None:
    used_list(market, symbols=("OLDNAME",))
    market.execute("INSERT INTO market.renames VALUES ('OLDNAME', 'NEWNAME', '2026-01-05', 'x')")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        assert ("IN", "NEWNAME") in lists.renewed(conn)
        assert ("IN", "OLDNAME") not in lists.renewed(conn)


def test_a_share_that_left_the_list_is_filled_once_for_tests_over_years(
    settings, market, web
) -> None:
    first, second = past_days(2)
    is_open(market, [first, second])
    used_list(market, symbols=("INFY",))
    member(market, "NIFTY50", "LEFT", "GONE", until=first - timedelta(400))
    member(market, "NIFTY50", "LONGAGO", until=date(first.year - 10, 1, 1) - timedelta(1))
    answers(web, first, "INFY", "LEFT", "^NSEI")  # GONE was delisted: 404.
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(first))
        assert shares_asked(web) == ["GONE", "INFY", "LEFT"]
        web.requests.clear()
        answers(web, second, "INFY", "LEFT", "^NSEI")
        one_evening(conn, evening(second))
    assert shares_asked(web) == ["INFY"]


# Beside a person's own work


def test_a_persons_question_goes_first(settings, market, web) -> None:
    [day] = past_days(1)
    is_open(market, [day])
    used_list(market)
    # Nobody answers here, so what is put in the queue stays there.
    with fetching(settings, web, crew=0) as fetcher, fetcher.connect() as conn:
        now = evening(day)
        daily.run_if_due(conn, now, False)
        waiting = _open_prices(conn)
        assert 0 < waiting <= daily.AT_ONCE < 4  # One of the four helpers stays free.
        assert daily.run_if_due(conn, now, False) is None and _open_prices(conn) == waiting
        conn.execute("UPDATE market.requests SET status = 'done', done_at = now()")
        conn.execute("INSERT INTO market.requests (source, dataset, market, key) "
                     "VALUES ('yahoo', 'prices', 'US', 'AAPL')")  # fmt: skip
        assert daily.run_if_due(conn, now, False) is None and _open_prices(conn) == 0
        conn.execute("UPDATE market.requests SET status = 'done', done_at = now()")
        assert daily.run_if_due(conn, now, False) and _open_prices(conn) > 0


def _open_prices(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM market.requests WHERE status = 'queued' "
                        "AND daily AND dataset = 'prices'").fetchone()["n"]  # fmt: skip


def test_the_pass_waits_while_the_battery_is_low(settings, market, web, monkeypatch) -> None:
    [day] = past_days(1)
    is_open(market, [day])
    used_list(market)
    answers(web, day, *SHARES, "^NSEI")
    monkeypatch.setattr(power, "enough", lambda: False)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        assert price_questions(web) == []
        monkeypatch.setattr(power, "enough", lambda: True)
        one_evening(conn, evening(day) + daily.LOOK_AGAIN)
    assert shares_asked(web) == sorted(SHARES)


@pytest.mark.parametrize(
    ("plugged", "percent", "said"),
    [(True, 5, True), (False, 19, False), (False, 20, True), (False, None, True)],
)
def test_what_counts_as_enough_power(plugged, percent, said, monkeypatch) -> None:
    monkeypatch.undo()
    monkeypatch.setattr(power, "_read", lambda: power.Power(plugged, percent))
    assert power.enough() is said


def test_this_computer_can_be_asked_for_its_power(monkeypatch) -> None:
    monkeypatch.undo()
    read = power._read()
    assert read.percent is None or 0 <= read.percent <= 100


def test_a_screen_after_the_pass_asks_nobody(settings, market, web, db) -> None:
    [day] = past_days(1)
    is_open(market, [day])
    used_list(market)
    answers(web, day, *SHARES, "^NSEI", closes=300)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        web.requests.clear()
        found, gaps = Engine(db, wait=8).many_bars(list(SHARES), day - timedelta(300))
    assert sorted(found) == sorted(SHARES) and not gaps
    assert web.requests == []


def test_a_screen_after_a_holiday_asks_nobody(settings, market, web, db) -> None:
    """On 26 December 2026 a screen over 500 shares wanted the prices of the 25th from each."""
    day, holiday = past_days(2)
    is_open(market, [day])
    is_open(market, [holiday], open_=False)
    used_list(market)
    answers(web, day, *SHARES, "^NSEI", closes=300)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        # Longer ago than the time after which a missing price is asked for again.
        conn.execute("UPDATE market.requests SET asked_at = asked_at - interval '3 hours', "
                     "done_at = done_at - interval '3 hours'")  # fmt: skip
        web.requests.clear()
        found, gaps = Engine(db, wait=8).many_bars(list(SHARES), day - timedelta(300))
    assert sorted(found) == sorted(SHARES) and not gaps
    assert web.requests == []


# A list that no longer comes


def test_three_failed_days_in_a_row_are_said_where_the_sources_are_shown(
    settings, market, web
) -> None:
    days = past_days(4)
    is_open(market, days)
    used_list(market)
    web.on(YAHOO, httpx.Response(500))

    def said() -> str:
        return market.execute(
            "SELECT check_result FROM market.source_state WHERE source = 'yahoo'"
        ).fetchone()[0]

    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        for n, day in enumerate(days[:3], 1):
            market.execute("UPDATE market.source_state SET rests_until = NULL")
            one_evening(conn, evening(day))
            assert ("Nifty 50" in said() and "3 market days" in said()) is (n == 3)
        # It rests after three failures, so an outage costs a few questions and not the list.
        assert len(price_questions(web)) < 5 * 3
        market.execute("UPDATE market.source_state SET rests_until = NULL")
        answers(web, days[3], *SHARES, "^NSEI")
        one_evening(conn, evening(days[3]))
        one_evening(conn, evening(days[3]) + timedelta(hours=1))
    assert "Nifty 50" not in said()


def test_one_share_that_fails_for_days_raises_no_alarm(settings, market, web) -> None:
    days = past_days(3)
    is_open(market, days)
    used_list(market)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        for day in days:
            answers(web, day, "INFY", "ITC", "SBIN", "^NSEI")
            one_evening(conn, evening(day))
    row = market.execute("SELECT check_result FROM market.source_state WHERE source = 'yahoo'")
    assert "market days" not in row.fetchone()[0]


def test_the_archive_leaves_room_to_see_that_a_list_is_used(settings, market, web) -> None:
    """If it asked for the members each day, no question of a person would ever be needed, and the
    list would seem unused after 30 days."""
    now = datetime.now(UTC)

    def members_put(at: datetime) -> list[str]:
        daily.run_if_due(conn, at, False)
        rows = conn.execute("SELECT key FROM market.requests WHERE daily AND status = 'queued' "
                            "AND dataset = 'members' ORDER BY key").fetchall()  # fmt: skip
        conn.execute("UPDATE market.requests SET status = 'done', done_at = asked_at")
        return [r["key"] for r in rows]

    with fetching(settings, web, crew=0) as fetcher, fetcher.connect() as conn:
        assert members_put(now) == sorted(daily.INDICES)
        conn.execute("UPDATE market.requests SET done_at = now()")
        assert members_put(now + timedelta(8)) == []
        assert members_put(now + timedelta(15)) == sorted(daily.INDICES)


def test_what_the_weekly_check_said_is_not_lost(settings, market, web) -> None:
    days = past_days(4)
    is_open(market, days)
    used_list(market)
    web.on(YAHOO, httpx.Response(500))
    held = "SELECT check_result FROM market.source_state WHERE source = 'yahoo'"
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        market.execute("UPDATE market.source_state SET check_result = 'other columns than agreed', "
                       "checked_at = now()")  # fmt: skip
        for day in days[:3]:
            market.execute("UPDATE market.source_state SET rests_until = NULL")
            one_evening(conn, evening(day))
        said = market.execute(held).fetchone()[0]
        assert said.startswith("other columns than agreed. The daily pass brought no prices of")
        market.execute("UPDATE market.source_state SET rests_until = NULL")
        answers(web, days[3], *SHARES, "^NSEI")
        one_evening(conn, evening(days[3]))
        one_evening(conn, evening(days[3]) + timedelta(hours=1))
        assert market.execute(held).fetchone()[0] == "other columns than agreed"


def test_a_question_that_was_never_sent_is_not_a_try(settings, market, web) -> None:
    [day] = past_days(1)
    is_open(market, [day])
    used_list(market)
    web.on(YAHOO, httpx.Response(429))  # One such reply is enough to make the source rest.
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        sent = shares_asked(web)
        assert len(price_questions(web)) < 5
        market.execute("UPDATE market.source_state SET rests_until = NULL")
        web.requests.clear()
        answers(web, day, *SHARES, "^NSEI")
        one_evening(conn, evening(day) + timedelta(hours=1))
    assert shares_asked(web) == sorted(set(SHARES) - set(sent))


def test_a_list_that_was_saved_by_hand_counts_as_used_while_it_is_valid(settings, market, web):
    market.execute(
        "INSERT INTO market.members (index_name, symbol, since, until, known_to, source, "
        "received_at) VALUES ('NIFTYIT', 'INFY', current_date - 40, NULL, current_date - 40, "
        "'nse_files', now() - interval '40 days'), ('NIFTYAUTO', 'MARUTI', current_date - 50, "
        "NULL, current_date - 50, 'nse_files', now() - interval '50 days')"
    )
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        shares = [s for _, s in lists.renewed(conn)]
    assert "INFY" in shares and "MARUTI" not in shares

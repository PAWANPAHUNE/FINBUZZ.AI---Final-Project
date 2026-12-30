"""The pass over the old days: off until a person starts it, one file at a time, never twice, and
ended by a refusal. The files are made up and small; only their form is the exchange's."""

# ruff: noqa: F811
from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz.core.db import Database
from finbuzz.data import archive, keep, old_days, power, switches

from .conftest import HOME, member
from .data_help import Web, fetching, market, web  # noqa: F401
from .test_collect import packed

NOW = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
NSE = "nsearchives.nseindia.com"
OLD = (
    "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,"
    "ISIN,\n"
)
ORIGIN = {"Origin": HOME}
BC = "SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE\n"


def cash(day: date, *rows: str) -> bytes:
    """`rows`: symbol, open, high, low, close, volume, value, isin"""
    lines = []
    for row in rows or ("AAA,10,12,9.5,11,100,1100,INE001A01011",):
        symbol, a, b, c, d, volume, value, isin = row.split(",")
        lines.append(f"{symbol},EQ,{a},{b},{c},{d},{d},1,{volume},{value},"
                     f"{day:%d-%b-%Y},5,{isin},\n".upper())  # fmt: skip
    return packed(cm__csv=OLD + "".join(lines))


def corporate(day: date, *rows: tuple[str, date, str]) -> bytes:
    text = "".join(f"EQ,{s},Made up,{ex:%d/%m/%Y}, , ,{ex:%d/%m/%Y}, , ,{what}\n"
                   for s, ex, what in rows)  # fmt: skip
    return packed(**{f"Bc{day:%d%m%y}__csv": BC + text, "readme__txt": "not read"})


def _broken(body: bytes) -> bytes:
    """The packed part itself is damaged, as after a bad download."""
    at = body.index(b"cm.csv") + len(b"cm.csv")
    return body[:at] + b"\xff" * 12 + body[at + 12 :]


def address(what: str, day: date) -> str:
    return old_days.address(what, day).removeprefix("https://")


@pytest.fixture(autouse=True)
def small(monkeypatch) -> None:
    monkeypatch.setattr(power, "enough", lambda: True)
    monkeypatch.setattr(old_days, "FEWEST", 1)
    monkeypatch.setattr(keep, "FEWEST", 1)
    old_days._quiet.clear()


@pytest.fixture
def conn(settings, market):
    with psycopg.connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as held:
        yield held


@pytest.fixture
def switch(settings, owner):
    """As the page Sources does it: no other program may."""
    who = member(settings, owner, "founder@example.com")
    pages = Database(settings.app_url)
    pages.open()
    yield lambda on: switches.turn(pages, who, old_days.SOURCE, "use", on)
    pages.close()


def ask(fetcher, conn, what: str, day: date) -> dict:
    """One file, fetched as the fetch program does it."""
    row = conn.execute(
        "INSERT INTO market.requests (source, dataset, key, start_day, daily) "
        "VALUES (%s, %s, %s, %s, true) RETURNING id",
        (old_days.SOURCE, old_days.FILE, what, day),
    ).fetchone()
    conn.execute("NOTIFY market_wanted")
    for _ in range(100):
        held = conn.execute("SELECT * FROM market.requests WHERE id = %s", (row["id"],)).fetchone()
        if held["done_at"]:
            return held
        time.sleep(0.05)
    raise AssertionError("no answer")


def test_nothing_is_asked_for_until_a_person_starts_it(conn, switch) -> None:
    assert not old_days.run_if_due(conn, NOW)
    assert old_days.progress(conn, NOW).state == "off"
    assert switch(True)
    assert old_days.run_if_due(conn, NOW)
    row = conn.execute("SELECT * FROM market.requests").fetchone()
    assert (row["key"], row["start_day"], row["daily"], row["chosen"]) == (
        "prices", date(2026, 12, 24), True, True)  # fmt: skip
    # One at a time, and never while somebody waits for an answer.
    assert not old_days.run_if_due(conn, NOW)
    conn.execute("UPDATE market.requests SET status = 'done', done_at = now()")
    conn.execute("INSERT INTO market.requests (source, dataset) VALUES ('yahoo', 'prices')")
    assert not old_days.run_if_due(conn, NOW)
    conn.execute("UPDATE market.requests SET status = 'done', done_at = now()")
    assert old_days.run_if_due(conn, NOW)
    switch(False)
    conn.execute("DELETE FROM market.requests")
    assert not old_days.run_if_due(conn, NOW)


def test_a_day_that_is_here_is_never_asked_for_again(settings, web, conn, switch) -> None:
    switch(True)
    for day in (date(2018, 1, 2), date(2018, 1, 3)):
        web.on(address("prices", day), cash(day))
    with fetching(settings, web) as fetcher:
        assert ask(fetcher, conn, "prices", date(2018, 1, 3))["status"] == "done"
    held = old_days._tried(conn)
    left = list(old_days._left(held, set(), date(2018, 1, 4)))
    assert ("prices", date(2018, 1, 3)) not in left and ("prices", date(2018, 1, 2)) in left
    # It stays so when the questions of half a year ago are cleared.
    conn.execute("DELETE FROM market.requests")
    assert old_days._tried(conn) == held
    line = archive.lines(conn, ["AAA"], archive.days(conn))
    [bar] = archive.prices(conn, line, date(2018, 1, 1), date(2018, 2, 1))["AAA"]
    assert (bar.day, bar.open, bar.high, bar.low, bar.close, bar.volume) == (
        date(2018, 1, 3), 10, 12, 9.5, 11, 100)  # fmt: skip
    # The archive is apart: the table of the daily files stays as it was.
    assert conn.execute("SELECT count(*) AS n FROM market.prices").fetchone()["n"] == 0


def test_a_refusal_ends_the_pass_until_a_person_starts_it_again(
    settings, web, conn, switch
) -> None:
    switch(True)
    web.on(f"{NSE}/content/historical", 403)
    with fetching(settings, web) as fetcher:
        said = ask(fetcher, conn, "prices", date(2018, 1, 3))
    assert said["reason_code"] == "refused"
    held = old_days.progress(conn, NOW)
    assert held.state == "stopped" and "refused" in held.why
    # The daily files come from the same host, so they rest too.
    resting = conn.execute(
        "SELECT source FROM market.source_state WHERE rests_until > now() + interval '5 hours'"
    ).fetchall()
    assert {r["source"] for r in resting} >= {"nse_files", "nse_old_days"}
    # The rest alone does not start it again. A person does.
    conn.execute("UPDATE market.source_state SET rests_until = NULL")
    assert not old_days.run_if_due(conn, NOW)
    # The day itself was not found missing: nobody looked.
    assert conn.execute("SELECT count(*) AS n FROM market.old_files").fetchone()["n"] == 0
    switch(True)
    assert old_days.run_if_due(conn, NOW)


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (b"<html>Resource not found</html>", "a page came"),
        (b"PK\x03\x04 cut off", "no packed file"),
        (packed(cm__csv=OLD.replace("TOTTRDQTY", "QUANTITY") + "AAA,EQ\n"), "columns"),
        (cash(date(2018, 1, 4)), "should hold 03 Jan 2018 and holds 04 Jan 2018"),
        (packed(other__txt="hello"), "is not in it"),
        (_broken(cash(date(2018, 1, 3))), "damaged one"),
    ],
)
def test_a_file_that_is_not_what_it_should_be_leaves_nothing_behind(
    settings, web, conn, switch, body: bytes, why: str
) -> None:
    switch(True)
    day = date(2018, 1, 3)
    web.on(address("prices", day), body)
    with fetching(settings, web) as fetcher:
        said = ask(fetcher, conn, "prices", day)
    assert said["status"] == "failed" and why in said["reason"]
    [noted] = conn.execute("SELECT * FROM market.old_files").fetchall()
    assert noted["status"] == "refused" and why in noted["reason"]
    assert archive.days(conn) == []
    # It is tried again tomorrow, three times in all.
    tried = old_days._tried(conn)
    soon, later = datetime.now(UTC), datetime.now(UTC) + timedelta(days=2)
    assert not old_days._due(("prices", day), tried, set(), soon)
    assert old_days._due(("prices", day), tried, set(), later)
    tried["prices", day] = tried["prices", day]._replace(tries=3)
    assert not old_days._due(("prices", day), tried, set(), later)


def test_a_file_with_far_too_few_shares_was_cut_off(
    settings, web, conn, switch, monkeypatch
) -> None:
    monkeypatch.setattr(old_days, "FEWEST", 2)
    switch(True)
    web.on(address("prices", date(2018, 1, 3)), cash(date(2018, 1, 3)))
    with fetching(settings, web) as fetcher:
        assert "cut off" in ask(fetcher, conn, "prices", date(2018, 1, 3))["reason"]


def test_a_holiday_is_asked_for_once_and_a_lost_day_again(settings, web, conn, switch) -> None:
    switch(True)
    holiday, lost = date(2018, 1, 26), date(2018, 1, 25)
    with fetching(settings, web) as fetcher:
        for day in (holiday, lost):
            assert ask(fetcher, conn, "prices", day)["reason_code"] == "not_found"
    tried, later = old_days._tried(conn), datetime.now(UTC) + timedelta(days=2)
    # The index had a price on the 25th, so its file should be there.
    assert not old_days._due(("prices", holiday), tried, {lost}, later)
    assert old_days._due(("prices", lost), tried, {lost}, later)


def test_many_files_in_a_row_that_cannot_be_read_end_it(settings, web, conn, switch) -> None:
    switch(True)
    with fetching(settings, web) as fetcher:
        for n in range(old_days.IN_A_ROW):
            assert old_days.stands(conn).state == "runs"
            ask(fetcher, conn, "prices", date(2018, 1, 1) + timedelta(n))
    stopped = old_days.stands(conn)
    assert stopped.state == "stopped" and "could not be read" in stopped.why


def test_the_newest_year_comes_first_and_a_saturday_with_trading_too() -> None:
    saturday = date(2024, 1, 20)
    left = list(old_days._left({}, {saturday}, date(2024, 12, 31)))
    assert left[0] == ("prices", date(2024, 12, 31))
    assert ("prices", saturday) in left and ("prices", date(2024, 1, 21)) not in left
    years = [day.year for _, day in left]
    assert years == sorted(years, reverse=True) and left[-1][1].year == 2016
    here = {("prices", d): old_days.Tried("read", 1, NOW) for what, d in left if what == "prices"}
    lists = [d for what, d in old_days._left(here, set(), date(2024, 12, 31))]
    apart = [(a.year, (a - b).days) for a, b in zip(lists, lists[1:], strict=False)]
    assert max(n for year, n in apart if year == 2024) == 3
    assert max(n for year, n in apart if year == 2018) == 7
    assert 300 < sum(d.year <= 2021 for d in lists) < 330 and len(here) + len(lists) < 3400


def test_the_newest_list_counts_and_what_it_no_longer_names_was_called_off(
    settings, web, conn, switch
) -> None:
    switch(True)
    newer, older = date(2018, 9, 10), date(2018, 9, 3)
    web.on(address("actions", newer), corporate(
        newer, ("KEPT", date(2018, 9, 12), "DIV-RS 0.05 PER SHARE"),
        ("SPUN", date(2018, 9, 13), "DEMERGER")))  # fmt: skip
    web.on(address("actions", older), corporate(
        older, ("KEPT", date(2018, 9, 12), "DIV-RS 0.50 PER SHARE"),
        ("GONE", date(2018, 9, 11), "BONUS 1:1"),
        ("PAST", date(2018, 9, 5), "BON 1:1/SPLIT RS.10TORS.2"),
        ("PAST", date(2018, 9, 6), "ANNUAL GENERAL MEETING")))  # fmt: skip
    with fetching(settings, web) as fetcher:
        for day in (newer, older):
            assert ask(fetcher, conn, "actions", day)["status"] == "done"
    acts = conn.execute("SELECT symbol, kind, value FROM market.actions ORDER BY 1, 2").fetchall()
    assert [tuple(r.values()) for r in acts] == [
        ("KEPT", "dividend", 0.05), ("PAST", "bonus", 2), ("PAST", "split", 5)]  # fmt: skip
    told = conn.execute("SELECT symbol, kind, known_on FROM market.events").fetchall()
    assert ("SPUN", "demerger", newer) in [tuple(r.values()) for r in told]
    assert "GONE" not in {r["symbol"] for r in told}


def test_a_stop_in_the_middle_loses_nothing(settings, web, conn, switch) -> None:
    switch(True)
    day = date(2018, 1, 3)
    web.on(address("prices", day), cash(day))
    conn.execute(
        "INSERT INTO market.requests (source, dataset, key, start_day, daily, status) "
        "VALUES (%s, 'file', 'prices', %s, true, 'working')", (old_days.SOURCE, day),
    )  # fmt: skip
    with fetching(settings, web):
        for _ in range(100):
            if archive.days(conn):
                break
            time.sleep(0.05)
    assert archive.days(conn) == [day] and web.asked == [address("prices", day)]


def test_how_far_it_is(conn, switch) -> None:
    switch(True)
    days = [date(2026, 12, 24), date(2026, 12, 23)]
    for day in days:
        conn.execute("INSERT INTO market.old_files (what, day, status) VALUES ('prices', %s, "
                     "'read')", (day,))  # fmt: skip
    held = old_days.progress(conn, NOW)
    assert (held.state, held.days, held.since) == ("runs", 2, date(2026, 12, 23))
    assert 3500 < held.left < 4200 and 6 < held.hours < 9


def test_the_page_says_how_far_it_is_and_starts_and_pauses_it(conn, market, asha) -> None:
    def shown() -> str:
        text = asha.get("/sources").text
        return text.split(f'<article id="{old_days.SOURCE}">')[1].split("</article>")[0]

    def turn(on: str) -> None:
        answer = asha.post(f"/sources/{old_days.SOURCE}/use", data={"on": on}, headers=ORIGIN)
        assert answer.status_code in (200, 303)

    before = shown()
    assert "Start it" in before and "files are left, about" in before
    # What it brings counts as the daily files, so the switch for models is only there.
    assert "Let AI models" not in before
    turn("true")
    conn.execute("INSERT INTO market.old_files (what, day, status) VALUES "
                 "('prices', '2018-01-03', 'read')")  # fmt: skip
    runs = shown()
    assert "It is being fetched. 1 day of trading and 0 lists" in runs
    assert "Pause it" in runs and "Start it" not in runs
    turn("false")
    assert "Start it" in shown() and "Off until you switch it on again. 1 day" in shown()
    turn("true")
    old_days._stop(conn, "The exchange refused: it said 403")
    stopped = shown()
    assert "it stopped. The exchange refused: it said 403." in stopped and "Start it" in stopped
    turn("true")
    assert "Pause it" in shown()


def test_one_share_that_contradicts_itself_does_not_cost_the_whole_list(
    settings, web, conn, switch
) -> None:
    switch(True)
    day, ex = date(2018, 9, 3), date(2018, 9, 5)
    web.on(address("actions", day), corporate(
        day, ("TWO", ex, "BONUS 1:1"), ("TWO", ex, "BONUS 3:1"),
        ("ONE", ex, "BONUS 1:2")))  # fmt: skip
    with fetching(settings, web) as fetcher:
        assert ask(fetcher, conn, "actions", day)["status"] == "done"
    acts = conn.execute("SELECT symbol, value FROM market.actions").fetchall()
    assert [tuple(r.values()) for r in acts] == [("ONE", 1.5)]
    held = conn.execute("SELECT status, reason FROM market.old_files").fetchone()
    assert held["status"] == "read" and "TWO has two different bonus" in held["reason"]


def test_a_file_that_fails_does_not_hold_up_the_older_ones(settings, web, conn, switch) -> None:
    switch(True)
    first = old_days._next(conn, NOW)
    web.on(address(*first), 500)
    with fetching(settings, web) as fetcher:
        assert ask(fetcher, conn, *first)["status"] == "failed"
    conn.execute("UPDATE market.requests SET done_at = %s", (NOW,))
    after = old_days._next(conn, NOW + timedelta(minutes=5))
    assert after and after[0] == "prices" and after[1] < first[1]
    assert first in old_days._failed(conn, NOW + timedelta(hours=23))
    assert not old_days._failed(conn, NOW + timedelta(days=1, minutes=5))


def test_old_failures_do_not_end_a_pass_that_a_person_started_again(
    settings, web, conn, switch
) -> None:
    for n in range(old_days.IN_A_ROW - 1):
        old_days._note(conn, "prices", date(2018, 2, 1) + timedelta(n), "refused", reason="odd")
    switch(True)
    with fetching(settings, web) as fetcher:
        ask(fetcher, conn, "prices", date(2018, 1, 3))
    assert old_days.stands(conn).state == "runs"


def test_a_short_file_of_the_founder_does_not_count_as_that_day(conn, monkeypatch) -> None:
    monkeypatch.setattr(keep, "FEWEST", 2)
    name, day = "cm03JAN2018bhav.csv", date(2018, 1, 3)
    text = OLD + "AAA,EQ,10,12,9.5,11,11,1,100,1100,03-JAN-2018,5,INE001A01011,\n"
    _, found = old_days.read(text, name, day)
    keep.keep(conn, "nse_files", found)
    # Its price is there. The day is still asked for, or all other shares would be missing for good.
    assert conn.execute("SELECT count(*) AS n FROM market.old_prices").fetchone()["n"] == 1
    assert archive.days(conn) == [] and ("prices", day) in old_days._left({}, set(), day)

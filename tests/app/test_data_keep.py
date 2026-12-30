"""What Finbuzz holds of each index list, and renewing one by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz.data import daily, power
from finbuzz.data.engine import Engine
from finbuzz.services import data_keep
from finbuzz.services.registry import all_capabilities

from .data_help import YAHOO, fetching, market, web, yahoo_chart  # noqa: F401
from .service_help import run_capability
from .test_daily_prices import (
    SHARES,
    answers,
    evening,
    is_open,
    member,
    one_evening,
    past_days,
    price_questions,
    used_list,
)


@pytest.fixture(autouse=True)
def full_battery(monkeypatch) -> None:
    monkeypatch.setattr(power, "enough", lambda: True)


@pytest.fixture
def do(db, founder):
    def run(name: str, given: dict | None = None, who=None) -> dict:
        held = run_capability(db, who or founder, name, given or {}, data=Engine(db, wait=8))
        assert held["status"] == "done", held
        return {**held["result"], "reason": held.get("reason")}

    return run


def _row(result: dict, index: str) -> dict:
    [table] = [t for t in result["payload"]["tables"] if t["title"] == "Lists"]
    return next(dict(zip(table["columns"], r, strict=True)) for r in table["rows"]
                if r[0] == index)  # fmt: skip


def _open_until_now(market, day: date) -> None:
    """The real holidays of the days since must not make the test depend on its date."""
    is_open(market, [day])
    after = [day + timedelta(n) for n in range(1, (date.today() - day).days + 1)]
    is_open(market, after, False)


def test_a_filled_list_is_said_in_one_sentence(settings, market, web, do) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market)
    answers(web, day, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        found = do("data.keep_state")
    said = found["payload"]["headline"]
    assert said.startswith(f"Nifty 50: 4 shares, held to {day:%d %b %Y}, no holes; last pass ")
    assert found["status"] == "ok"
    row = _row(found, "Nifty 50")
    assert (row["Shares"], row["With prices"], row["Still to fill"], row["Holes"]) == (4, 4, 0, 0)
    assert row["Held to"] == str(day)


def test_holes_late_shares_and_shares_without_an_answer_are_named(
    settings, market, web, do
) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market, symbols=("INFY", "TCS", "ITC", "SBIN", "LATE", "NOBODY"))
    answers(web, day, *SHARES, "^NSEI")
    answers(web, day - timedelta(7), "LATE")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        rows = market.execute("SELECT day FROM market.prices WHERE symbol = 'INFY' ORDER BY day")
        lost = [r[0] for r in rows.fetchall()[5:7]]
        is_open(market, lost)
        market.execute("DELETE FROM market.prices WHERE symbol = 'INFY' AND day = ANY(%s)", (lost,))
        found = do("data.keep_state")
    row = _row(found, "Nifty 50")
    assert (row["Shares"], row["With prices"], row["Still to fill"]) == (6, 5, 1)
    assert (row["Holes"], row["Behind"]) == (2, 1)
    assert found["status"] == "partial" and "5 of 6 shares" in found["payload"]["headline"]
    assert "2 holes" in found["payload"]["headline"]
    tables = {t["title"]: t["rows"] for t in found["payload"]["tables"]}
    assert ["INFY", 2, str(lost[0])] in [[r[1], r[2], r[3]] for r in tables["Holes"]]
    assert [r[1] for r in tables["Shares without a new answer"]] == ["LATE", "NOBODY"]


def test_nothing_kept_yet_is_not_called_whole(market, do) -> None:
    empty = do("data.keep_state")
    assert empty["payload"] is None and empty["reason_code"] == "no_lists"
    member(market, "NIFTY50", *SHARES)
    found = do("data.keep_state")
    assert found["status"] == "partial" and found["reason_code"] == "nothing_kept"
    row = _row(found, "Nifty 50")
    assert (row["Still to fill"], row["Holes"], row["Held to"]) == (4, None, None)
    assert "no holes" not in found["payload"]["headline"]


def test_one_list_is_renewed_by_hand_once(settings, market, web, do) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    member(market, "NIFTY50", *SHARES)
    member(market, "NIFTYBANK", "HDFCBANK")
    answers(web, day, "INFY", "TCS", "ITC", "^NSEI")
    with fetching(settings, web):
        found = do("data.keep_now", {"index": "Nifty 50"})
        assert found["payload"]["data"]["answered"] == 4  # Three shares and the index itself.
        assert found["payload"]["data"]["failed"] == ["SBIN"]
        assert found["status"] == "partial" and "HDFCBANK" not in dict(price_questions(web))
        first = min(start for _, start in price_questions(web))
        assert first.month == first.day == 1 and first.year <= day.year - 10
        web.requests.clear()
        answers(web, day, "SBIN")
        market.execute("UPDATE market.requests SET done_at = done_at - interval '10 minutes'")
        again = do("data.keep_now", {"index": "NIFTY50"})
        assert [s for s, _ in price_questions(web)] == ["SBIN"] and again["status"] == "ok"
        web.requests.clear()
        third = do("data.keep_now", {"index": "NIFTY50"})
    assert web.requests == [] and "Nothing was missing" in third["payload"]["headline"]


def test_a_list_that_was_renewed_by_hand_is_renewed_each_day_from_then_on(
    settings, market, web, do
) -> None:
    from finbuzz.data import lists

    [day] = past_days(1)
    _open_until_now(market, day)
    member(market, "NIFTY50", *SHARES)
    answers(web, day, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        assert lists.renewed(conn) == []
        do("data.keep_now", {"index": "NIFTY50"})
        assert ("IN", "INFY") in lists.renewed(conn)


def test_without_the_fetch_program_nothing_is_called_done(market, do) -> None:
    member(market, "NIFTY50", *SHARES)
    found = do("data.keep_now", {"index": "NIFTY50"})
    assert found["payload"] is None and "not running" in str(found)


def test_only_the_owner_sees_and_starts_it(db, asha, owner, market) -> None:
    from .test_pages_work import user_of

    owner.execute("UPDATE auth.users SET user_class = 'tester'")
    tester = user_of(owner, "asha@example.com")
    member(market, "NIFTY50", *SHARES)
    for name, given in (("data.keep_state", {}), ("data.keep_now", {"index": "NIFTY50"})):
        held = run_capability(db, tester, name, given, data=Engine(db, wait=1))
        assert held["result"]["payload"] is None
        assert held["result"]["reason_code"] == "founder_only"


@pytest.mark.parametrize("on", [False, True])
def test_the_page_says_what_the_provider_learns(on, market, do, monkeypatch) -> None:
    monkeypatch.setattr(data_keep, "_own_shares", lambda: on)
    member(market, "NIFTY50", *SHARES)
    notes = " ".join(do("data.keep_state")["payload"]["notes"])
    assert ("learns which shares interest you" in notes) is on
    assert ("learns nothing about what you hold" in notes) is not on
    assert "Company figures and headlines are another matter" in notes


def test_a_pass_that_cannot_run_is_said(market, do, monkeypatch) -> None:
    member(market, "NIFTY50", *SHARES)
    monkeypatch.setattr(power, "enough", lambda: False)
    monkeypatch.setattr(data_keep, "_archive_on", lambda: False)
    notes = " ".join(do("data.keep_state")["payload"]["notes"])
    assert "fetch program is not running" in notes and "battery" in notes
    assert "FINBUZZ_DAILY_ARCHIVE" in notes


def test_a_program_may_not_start_it_by_itself() -> None:
    held = all_capabilities()
    assert held["data.keep_now"].writes and not held["data.keep_state"].writes
    assert held["data.keep_state"].items == held["data.keep_now"].items == ("N-01",)


def test_the_hour_of_the_last_pass_is_the_hour_in_india(settings, market, web, do) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market)
    answers(web, day, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        at = datetime.combine(day, daily.AFTER) + timedelta(minutes=4)
        market.execute(
            "UPDATE market.requests SET done_at = %s AT TIME ZONE 'Asia/Kolkata' "
            "WHERE dataset = 'prices' AND daily", (at,),
        )  # fmt: skip
        said = do("data.keep_state")["payload"]["headline"]
    assert f"last pass {day:%d %b}, 18:34" in said


def test_a_day_that_most_of_the_list_lacks_is_a_hole(settings, market, web, do) -> None:
    """The index has a price on that day, so the market was open."""
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market)
    answers(web, day, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        rows = market.execute("SELECT DISTINCT day FROM market.prices ORDER BY day").fetchall()
        lost = rows[-4][0]
        is_open(market, [lost])
        market.execute("DELETE FROM market.prices WHERE day = %s AND symbol <> 'NIFTY50'", (lost,))
        assert _row(do("data.keep_state"), "Nifty 50")["Holes"] == 4
        is_open(market, [lost], False)  # A price on a holiday is a slip of the source.
        assert _row(do("data.keep_state"), "Nifty 50")["Holes"] == 0


def test_a_second_list_that_is_not_whole_is_not_hidden(settings, market, web, do) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market)
    used_list(market, "NIFTYBANK", ("HDFCBANK", "SBIN", "AXISBANK"))
    answers(web, day, *SHARES, "HDFCBANK", "^NSE")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        found = do("data.keep_state")
    assert found["status"] == "partial"
    assert "Also not whole: Nifty Bank" in found["payload"]["headline"]


def test_a_list_whose_shares_were_only_looked_at_does_not_spoil_the_state(
    settings, market, web, do
) -> None:
    [day] = past_days(1)
    _open_until_now(market, day)
    used_list(market)
    member(market, "NIFTY500", *SHARES, "A", "B", "C", "D", "E", "F")
    answers(web, day, *SHARES, "^NSEI")
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        one_evening(conn, evening(day))
        found = do("data.keep_state")
    assert found["status"] == "ok" and _row(found, "Nifty 500")["Still to fill"] == 6


def test_a_list_that_is_too_old_is_named(market, do) -> None:
    market.execute(
        "INSERT INTO market.members (index_name, symbol, since, until, known_to, source) VALUES "
        "('NIFTY50', 'INFY', current_date - 60, NULL, current_date - 60, 'nse_files')"
    )
    notes = " ".join(do("data.keep_state")["payload"]["notes"])
    assert "too old" in notes and "Nifty 50" in notes


def test_the_pass_goes_on_with_a_list_that_was_begun_by_hand_and_cut_off(
    settings, market, web, do
) -> None:
    from finbuzz.data import lists

    [day] = past_days(1)
    _open_until_now(market, day)
    member(market, "NIFTY50", *SHARES)
    answers(web, day, "INFY", "^NSEI")  # Most shares get no answer.
    home = "raw.githubusercontent.com/marketcalls/india-index-pit-universe/main/"
    rows = "".join(f"{s},{s},{s} Ltd,2015-01-01,\n" for s in SHARES)
    head = "symbol_at_entry,current_symbol,company,start,end\n"
    web.on(home + "build_report.json", {"NIFTY50": {"group": "broad", "end": str(day)}})
    web.on(home + "broad/intervals/NIFTY50.csv", head + rows)
    with fetching(settings, web) as fetcher, fetcher.connect() as conn:
        do("data.keep_now", {"index": "NIFTY50"})
        assert ("IN", "TCS") in lists.renewed(conn)

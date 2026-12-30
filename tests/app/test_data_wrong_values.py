"""A value that may be wrong is refused or marked. Each test plants a fault an earlier version
showed as a good value."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from psycopg.rows import dict_row

from finbuzz.data.adapters.yahoo import read_figures, read_prices
from finbuzz.data.adjust import as_raw, place
from finbuzz.data.contracts import Bar, DataGap
from finbuzz.data.engine import Engine
from finbuzz.data.fetcher import Fetcher
from finbuzz.data.found import ActionRow, Ask, FigureRow, Found, InstrumentRow, PriceRow
from finbuzz.data.found import bar as found_bar
from finbuzz.data.keep import keep
from finbuzz.data.nse_formats import corporate_actions
from finbuzz.data.order import over
from finbuzz.services.priced import corrected

from .data_help import (  # noqa: F401
    YAHOO,
    _days_until,
    fetching,
    market,
    outside,
    web,
    yahoo_chart,
)

TODAY = date.today()
YESTERDAY = TODAY - timedelta(1)


@pytest.fixture
def engine(db) -> Engine:
    return Engine(db, wait=8)


def bar(day: date, price: float, volume: float = 5) -> Bar:
    return Bar(day=day, open=price, high=price, low=price, close=price, volume=volume)


def saved(owner, symbol: str, prices: dict[date, float], source: str = "nse_files") -> None:
    owner.row_factory = dict_row
    rows = [PriceRow(market="IN", symbol=symbol, bar=bar(d, p)) for d, p in prices.items()]
    keep(owner, source, Found(prices=rows))


def acted(owner, source: str, *events: tuple[str, date, float], symbol: str = "INFY") -> None:
    owner.row_factory = dict_row
    rows = [ActionRow(market="IN", symbol=symbol, kind=k, ex_day=d, value=v) for k, d, v in events]
    keep(owner, source, Found(actions=rows))


# Days without prices


def chart(rows: dict[date, tuple], splits: dict[date, tuple[int, int]] | None = None) -> dict:
    """Yahoo's reply with these rows: open, high, low, close, volume."""

    def stamp(day: date) -> int:
        return int(datetime(day.year, day.month, day.day, 4, tzinfo=UTC).timestamp())

    names = ("open", "high", "low", "close", "volume")
    quote = {n: [r[k] for r in rows.values()] for k, n in enumerate(names)}
    meta = {"currency": "INR", "exchangeTimezoneName": "Asia/Kolkata",
            "currentTradingPeriod": {"regular": {"start": 0, "end": 1}}}  # fmt: skip
    events = {"splits": {str(stamp(d)): {"date": stamp(d), "numerator": a, "denominator": b}
                         for d, (a, b) in (splits or {}).items()}}  # fmt: skip
    return {
        "chart": {
            "result": [
                {
                    "meta": meta,
                    "timestamp": [*map(stamp, rows)],
                    "events": events,
                    "indicators": {"quote": [quote]},
                }
            ]
        }
    }


def read(raw: dict) -> dict[date, Bar]:
    return {r.bar.day: r.bar for r in read_prices(raw, "IN", "MADE", 2e9).prices}


def test_yahoos_filled_day_is_no_price() -> None:
    """On 18 March 2025 it repeated the last close of 49 of the 50 NIFTY shares, with no share
    traded, while the index rose by 1.5%. On 15 January 2026, a holiday, it did so for all."""
    rows = [(100, 104, 99, 103, 900), (103, 106, 102, 105, 800), (105, 105, 105, 105, 0),
            (106, 106, 106, 106, 0), (106, 106, 106, 106, 700)]  # fmt: skip
    days = [date(2025, 3, d) for d in (13, 17, 18, 19, 20)]
    # A price that moved, or one at which shares changed hands, is real.
    assert [d.day for d in read(chart(dict(zip(days, rows, strict=True))))] == [13, 17, 19, 20]


@pytest.mark.parametrize("since", [0, 6])
def test_a_bonus_that_yahoo_corrected_for_one_year_only(since) -> None:
    """As it gave TRENT on 25 December 2026: corrected for the bonus of June 2026, but only from
    1 January on. Every price of 2025 then came out 1.5 times too high."""
    days = _days_until(date(2026, 1, 20), 20)
    ex_day = days[15]
    real = {d: 300.0 + n if d < ex_day else 200.0 + n for n, d in enumerate(days)}
    given = {d: (p / 1.5 if days[since] <= d < ex_day else p) for d, p in real.items()}
    rows = {d: (p, p * 1.01, p * 0.99, p, 900) for d, p in given.items()}
    found = read(chart(rows, {ex_day: (3, 2)}))
    assert {d: round(b.close, 2) for d, b in found.items()} == {
        d: round(p, 2) for d, p in real.items()}  # fmt: skip


def test_a_fall_no_limit_allows_is_no_loss(settings, market, web, engine) -> None:
    """Tata Motors on 14 October 2025: a part of it became a company of its own."""
    days = _days_until(YESTERDAY, 40)
    web.on(YAHOO + "INFY.NS", yahoo_chart([660.0] * 20 + [400.0] * 20))
    web.on(YAHOO + "TCS.NS", yahoo_chart([660.0] * 20 + [535.0] * 20))
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
        later = engine.bars("INFY", days[20])
        ordinary = engine.bars("TCS", days[0])
    assert not found.adjusted
    assert f"On {days[20]:%d %b %Y} INFY opened 39% below" in " ".join(found.notes)
    with pytest.raises(DataGap, match="opened 39% below its last close"):
        corrected(found)
    assert later.adjusted and ordinary.adjusted


# Splits and bonuses


def test_one_source_names_a_split_and_a_bonus_the_other_both_as_one(
    settings, market, web, engine
) -> None:
    days = _days_until(YESTERDAY, 40)
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 40, splits={days[20]: (10, 1)}))
    acted(market, "nse_files", ("split", days[20], 5), ("bonus", days[20], 2))
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
        acts = engine.actions("INFY")
    assert found.adjusted and {r.close for r in found.rows} == {10}
    assert [(a.kind, a.value, a.note) for a in acts] == [("bonus", 2, ""), ("split", 5, "")]


def test_when_two_sources_disagree_about_a_split_nothing_is_corrected(
    settings, market, web, engine
) -> None:
    days = _days_until(YESTERDAY, 40)
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 40, splits={days[20]: (10, 1)}))
    acted(market, "nse_files", ("split", days[20], 5))
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
        acts = engine.actions("INFY")
    assert not found.adjusted and (found.rows[0].close, found.last.close) == (100, 10)
    assert "disagree" in found.notes[-1] and "yahoo says 10" in found.notes[-1]
    assert "disagree" in acts[0].note and "yahoo" in acts[0].source.dataset


@pytest.mark.parametrize("factor", [(1, 10), (5, 1), (3, 2)])
def test_a_reverse_split_raises_old_prices(settings, market, web, engine, factor) -> None:
    days = _days_until(YESTERDAY, 40)
    web.on(YAHOO + "INFY.NS", yahoo_chart([30.0] * 40, splits={days[20]: factor}))
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
        raw = engine.bars("INFY", days[0], adjusted=False)
    assert found.adjusted and {round(r.close, 3) for r in found.rows} == {30}
    assert raw.rows[0].close == pytest.approx(30 * factor[0] / factor[1])


def test_a_split_that_two_sources_date_differently_counts_once(settings, market, web) -> None:
    """A backup source that does not say whether it corrected its prices."""
    days = _days_until(YESTERDAY, 20)
    acted(market, "nse_files", ("split", days[10], 5))
    acted(market, "yahoo", ("split", days[11], 5))
    market.execute(
        "INSERT INTO market.coverage (source, dataset, market, key, first_day, up_to) "
        "VALUES ('yahoo', 'prices', 'IN', 'INFY', '1990-01-01', %s)", (TODAY,),
    )  # fmt: skip
    fetcher = Fetcher(settings.fetcher_url, settings, outside(settings, web))
    flat = Found(
        prices=[PriceRow(market="IN", symbol="INFY", bar=bar(d, 200)) for d in days],
        as_given=True,
    )
    with fetcher.connect() as conn:
        real = fetcher._real_prices(conn, Ask("upstox", "prices", "IN", "INFY"), flat)
    assert not real.as_given
    assert (real.prices[0].bar.close, real.prices[-1].bar.close) == (1000, 200)


def test_prices_that_may_be_corrected_are_not_called_real() -> None:
    days = _days_until(YESTERDAY, 20)
    fell = [bar(d, 1000 if n < 10 else 200) for n, d in enumerate(days)]
    assert as_raw(fell, [(days[10], 5)]) == fell
    # The fall is on another day than the split, or fits neither answer.
    assert as_raw(fell, [(days[12], 5)]) is None
    half = [bar(d, 450 if n < 10 else 200) for n, d in enumerate(days)]
    assert as_raw(half, [(days[10], 5)]) is None
    # A small bonus cannot be told from an ordinary day.
    assert as_raw([bar(d, 100) for d in days], [(days[10], 1.1)]) is None
    assert place(fell, days[12], 5) == days[10] and place(half, days[10], 5) is None


def test_a_split_after_the_last_answer_of_yahoo_is_not_hidden(
    settings, market, web, engine
) -> None:
    days = _days_until(YESTERDAY, 60)
    web.on(YAHOO + "INFY.NS", yahoo_chart([1000.0] * 40, end=days[39]))
    with fetching(settings, web):
        engine.bars("INFY", days[0], days[39])
    # Yahoo is down since then; the saved files hold a 1:5 split that nobody named.
    market.execute("UPDATE market.requests SET done_at = %s, asked_at = %s", (days[40], days[40]))
    saved(market, "INFY", {d: 1000 if n < 45 else 200 for n, d in enumerate(days)})
    web.on(YAHOO + "INFY.NS", 500)
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
    assert found.source.provider == "nse_files" and not found.adjusted
    assert "known only up to" in found.notes[-1]


def test_an_empty_answer_says_nothing_about_splits(settings, market, web, engine) -> None:
    days = _days_until(YESTERDAY, 60)
    web.on(YAHOO + "INFY.NS", yahoo_chart([1000.0] * 40, end=days[39]))
    with fetching(settings, web):
        engine.bars("INFY", days[0], days[39])
    market.execute("UPDATE market.requests SET done_at = %s, asked_at = %s", (days[40], days[40]))
    whole = yahoo_chart([1000.0] * 40, end=days[39])

    def empty(request) -> dict:
        reply = whole(request)
        reply["chart"]["result"][0]["timestamp"] = []
        return reply

    web.on(YAHOO + "INFY.NS", empty)
    with fetching(settings, web), pytest.raises(DataGap, match="there are no prices of INFY"):
        engine.bars("INFY", days[0])
    assert market.execute("SELECT up_to FROM market.coverage").fetchall() == [(days[39],)]


def test_a_company_that_vanished_in_a_merger_keeps_its_prices(
    settings, market, web, engine
) -> None:
    """Its last price is not taken for one of today, and it does not become the buyer."""
    days = _days_until(YESTERDAY, 200)
    web.on(YAHOO + "GONE.NS", yahoo_chart([50.0] * 100, end=days[99]))
    with fetching(settings, web):
        then = engine.bars("GONE", days[0], days[99])
        now = engine.bars("GONE", days[0])
    assert then.last.day == days[99] and then.notes == ()
    assert now.last.day == days[99] and any("The last price" in n for n in now.notes)


def test_two_dividends_on_one_day_are_paid_together(market, engine) -> None:
    rows = [
        {"symbol": "INFY", "purpose": text, "ex date": "01-Jun-2026"}
        for text in ("Final Dividend - Rs 5 Per Share", "Special Dividend - Rs 20 Per Share",
                     "Special  dividend - Rs 20 per share")
    ]  # fmt: skip
    found = corporate_actions(rows, "x.csv", TODAY)
    market.row_factory = dict_row
    keep(market, "nse_files", found)
    keep(market, "nse_files", found)
    held = market.execute("SELECT kind, value FROM market.actions").fetchall()
    assert held == [{"kind": "dividend", "value": 25}]


# Missing days


def test_five_days_are_no_answer_for_three_years(settings, market, web, engine) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 5))
    with fetching(settings, web):
        found = engine.bars("INFY", TODAY - timedelta(3 * 365))
    assert len(found.rows) == 5 and "no price of INFY before" in " ".join(found.notes)


def test_a_young_share_is_whole_when_the_exchange_says_so(settings, market, web, engine) -> None:
    web.on(YAHOO + "NEWCO.NS", yahoo_chart([10.0] * 30))
    first = _days_until(YESTERDAY, 30)[0]
    market.row_factory = dict_row
    keep(market, "nse_files", Found(instruments=[
        InstrumentRow(symbol="NEWCO", market="IN", kind="share", name="New", listed_on=first)
    ]))  # fmt: skip
    with fetching(settings, web):
        assert engine.bars("NEWCO", TODAY - timedelta(900)).notes == ()


def test_a_hole_is_named(settings, market, web, engine) -> None:
    days = _days_until(YESTERDAY, 60)
    saved(market, "INFY", {d: 10 for n, d in enumerate(days) if not 20 <= n < 40}, "yahoo")
    market.execute(
        "INSERT INTO market.coverage (source, dataset, market, key, first_day, up_to) "
        "VALUES ('yahoo', 'prices', 'IN', 'INFY', '1990-01-01', %s)", (YESTERDAY,),
    )  # fmt: skip
    web.on(YAHOO, 500)
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])
    assert any(f"between {days[19]:%d %b %Y}" in n for n in found.notes)


def test_no_hole_stays_when_nobody_asked_for_some_weeks(settings, market, web, engine) -> None:
    """Asked in one year, and again in the next for that year only."""
    days = _days_until(YESTERDAY, 300)
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 200, end=days[199]))
    with fetching(settings, web):
        engine.bars("INFY", days[0], days[199])
    market.execute("UPDATE market.requests SET done_at = %s", (days[200],))
    market.execute("UPDATE market.coverage SET up_to = %s", (days[199],))
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 300))
    with fetching(settings, web):
        engine.bars("INFY", days[-5])
        whole = engine.bars("INFY", days[0])
    assert [r.day for r in whole.rows] == days


def test_a_day_file_that_was_cut_off_is_named(settings, market, web, engine) -> None:
    days = _days_until(YESTERDAY, 30)
    names = [f"S{n}" for n in range(20)]
    for n, day in enumerate(days):
        market.cursor().executemany(
            "INSERT INTO market.prices (source, market, symbol, day, open, high, low, close, "
            "volume) VALUES ('nse_files', 'IN', %s, %s, 7, 7, 7, 7, 1)",
            [(s, day) for s in (names[:2] if n == 15 else names)],
        )
    web.on(YAHOO, 500)
    with fetching(settings, web):
        found = engine.bars("S1", days[0])
    assert any(f"{days[15]:%d %b %Y} holds only 2 shares" in n for n in found.notes)


def test_trading_days_are_not_made_from_an_index_that_starts_late(
    settings, market, web, engine
) -> None:
    web.on(YAHOO + "^NSEI", yahoo_chart([100.0] * 5))
    first = date(TODAY.year, 1, 1)
    with fetching(settings, web):
        days = engine.trading_days(first, YESTERDAY)
        with pytest.raises(DataGap, match="holidays"):
            engine.trading_days(date(2019, 1, 1), YESTERDAY)
    assert len(days) > 0.9 * len(_days_until(YESTERDAY, 900)) * (YESTERDAY - first).days / 1260
    assert "list of holidays was used" in days.notes[0]
    assert "not yet compared" in days.notes[-1]


# Dates of companies


def test_dates_nobody_knows_are_a_gap(settings, market, web, engine) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50))
    with fetching(settings, web):
        for symbols in (None, ["INFY"]):
            with pytest.raises(DataGap, match="nobody could say"):
                engine.events(TODAY + timedelta(1), TODAY + timedelta(30), symbols=symbols)
        with pytest.raises(DataGap):
            engine.events(TODAY, TODAY + timedelta(30), market="US")
        past = engine.events(YESTERDAY - timedelta(20), YESTERDAY, symbols=["INFY"])
        with pytest.raises(DataGap, match="nobody could say"):
            engine.events(TODAY, TODAY + timedelta(30), symbols=["INFY"])
    assert past == [] and "No list of company dates" in past.notes[0]


def _list_of_dates(owner, first: date, last: date, kind: str = "company events") -> None:
    owner.execute(
        "INSERT INTO market.files (hash, name, kind, status, first_day, last_day) "
        "VALUES (%s, 'x.csv', %s, 'read', %s, %s)", (f"{kind}{first}", kind, first, last),
    )  # fmt: skip


def test_coming_dates_are_empty_only_when_a_list_holds_every_day(market, engine) -> None:
    until = TODAY + timedelta(20)

    def asked(**more) -> list:
        return engine.events(TODAY, until, **more)

    def unknown(**more) -> bool:
        with pytest.raises(DataGap, match="nobody could say"):
            asked(**more)
        return True

    _list_of_dates(market, TODAY, until, "corporate actions")
    assert unknown()
    _list_of_dates(market, TODAY - timedelta(5), TODAY + timedelta(4))
    assert unknown()
    _list_of_dates(market, TODAY + timedelta(12), until)
    assert unknown()
    _list_of_dates(market, TODAY + timedelta(5), TODAY + timedelta(11))
    assert asked() == [] and asked().notes == ()
    # On that day nobody had the lists yet.
    assert unknown(known_on=YESTERDAY - timedelta(9))


def test_a_list_that_ends_before_the_last_day_still_answers_for_the_next_ones(
    market, engine
) -> None:
    """NSE's list looks 30 days ahead from its own day. On a Saturday it is of Thursday, so a
    question about 30 days ran past its end and nobody got an answer."""
    _list_of_dates(market, TODAY, TODAY + timedelta(28))
    until = TODAY + timedelta(40)
    with pytest.raises(DataGap):
        engine.events(TODAY, until, symbols=["INFY"])
    found = engine.events(TODAY, until, symbols=["INFY"], as_far=True)
    assert found == [] and "No list of company dates is there for" in found.notes[0]
    assert "so there may be more" in found.notes[0]
    # The other way round nobody knows about the next days.
    with pytest.raises(DataGap, match="nobody could say"):
        engine.events(TODAY + timedelta(25), until, symbols=["INFY"], as_far=True)


def test_days_without_a_list_are_named_beside_the_dates_that_were_found(market, engine) -> None:
    _list_of_dates(market, TODAY, TODAY + timedelta(4))
    _list_of_dates(market, TODAY + timedelta(12), TODAY + timedelta(20))
    market.execute(
        "INSERT INTO market.events (source, market, kind, day, symbol, title) "
        "VALUES ('nse_files', 'IN', 'results', %s, 'INFY', 'Results')", (TODAY,),
    )  # fmt: skip
    found = engine.events(TODAY, TODAY + timedelta(20))
    inside = [TODAY + timedelta(n) for n in range(5, 12)]
    first, *_, last = [d for d in inside if d.weekday() != 6]
    assert [e.kind for e in found] == ["results"]
    assert f"{first:%d %b %Y} to {last:%d %b %Y}" in found.notes[0]


def test_a_filing_list_that_could_not_be_read_is_not_an_empty_one(
    settings, market, web, engine
) -> None:
    web.on(YAHOO + "AAPL", yahoo_chart([10.0] * 50, currency="USD", zone="America/New_York"))
    with fetching(settings, web), pytest.raises(DataGap, match="SEC_USER_AGENT"):
        engine.events(YESTERDAY - timedelta(20), YESTERDAY, symbols=["AAPL"], market="US")


def test_a_board_meeting_does_not_hide_the_dividend_of_that_day(
    settings, market, web, engine
) -> None:
    day = _days_until(YESTERDAY, 5)[0]
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50, dividends={day: 3}))
    market.execute(
        "INSERT INTO market.events (source, market, kind, day, symbol, title) "
        "VALUES ('nse_files', 'IN', 'board_meeting', %s, 'INFY', 'Board meeting')", (day,),
    )  # fmt: skip
    with fetching(settings, web):
        found = engine.events(day, day, symbols=["INFY"])
    assert {e.kind for e in found} == {"board_meeting", "dividend"}


# Names


def _renamed(owner, *changes: tuple[str, str, date]) -> None:
    for old, new, day in changes:
        owner.execute("INSERT INTO market.renames VALUES (%s, %s, %s, 'index_history')",
                      (old, new, day))  # fmt: skip


def test_a_name_that_another_company_took_over(settings, market, web, engine) -> None:
    """ABC became XYZ; later a new company was listed as ABC."""
    days = _days_until(YESTERDAY, 60)
    _renamed(market, ("ABC", "XYZ", days[20]))
    saved(market, "ABC", {d: 10 if n < 20 else 77 for n, d in enumerate(days)
                          if n < 20 or n >= 40})  # fmt: skip
    saved(market, "XYZ", dict.fromkeys(days[20:], 11))
    web.on(YAHOO, 500)
    with fetching(settings, web):
        new = engine.bars("ABC", days[40], adjusted=False)
        old = engine.bars("XYZ", days[0], adjusted=False)
        then = engine.bars("ABC", days[0], days[10], adjusted=False, known_on=days[10])
    assert new.symbol == "ABC" and {r.close for r in new.rows} == {77}
    assert [r.close for r in old.rows] == [10] * 20 + [11] * 40
    assert then.symbol == "XYZ" and {r.close for r in then.rows} == {10}
    assert "is called XYZ since" in then.notes[0]


@pytest.mark.parametrize("source", ["yahoo", "nse_files"])
def test_when_two_companies_may_be_meant_nothing_is_guessed(market, engine, source) -> None:
    _renamed(market, ("ABC", "XYZ", date(2020, 1, 1)))
    market.row_factory = dict_row
    keep(market, source, Found(instruments=[
        InstrumentRow(symbol="ABC", market="IN", kind="share", name="Somebody else")
    ]))  # fmt: skip
    with pytest.raises(DataGap) as gap:
        engine.bars("ABC", date(2024, 1, 1))
    assert gap.value.reason_code == "two_companies" and "XYZ" in gap.value.reason


@pytest.mark.parametrize(("isin", "came"), [("INE1", TODAY), ("", date(2019, 12, 1))])
def test_an_old_entry_of_the_same_company_is_no_second_one(market, engine, isin, came) -> None:
    """The same security number, or a row from before the change of the name."""
    _renamed(market, ("ABC", "XYZ", date(2020, 1, 1)))
    market.row_factory = dict_row
    keep(market, "nse_files", Found(instruments=[
        InstrumentRow(symbol=s, market="IN", kind="share", name="Abc Limited", isin=isin)
        for s in ("ABC", "XYZ")
    ]))  # fmt: skip
    market.execute("UPDATE market.instruments SET received_at = %s", (came,))
    assert engine.instrument("ABC").symbol == "XYZ"


def test_a_name_seen_only_in_old_day_files_is_no_second_company(market, engine) -> None:
    """The day files give no company name, only the symbol."""
    _renamed(market, ("ABC", "XYZ", date(2020, 1, 1)))
    market.row_factory = dict_row
    keep(market, "nse_files", Found(instruments=[
        InstrumentRow(symbol=s, market="IN", kind="share", name=s) for s in ("ABC", "XYZ")
    ]))  # fmt: skip
    assert engine.instrument("ABC").symbol == "XYZ"


# Publication days and corrections


def _yahoo_points(kind: str, *ends: str) -> dict:
    name = f"{kind}NetIncome"
    points = [{"asOfDate": e, "reportedValue": {"raw": 5}, "currencyCode": "INR"} for e in ends]
    return {"meta": {"type": [name]}, name: points}


@pytest.mark.parametrize(
    ("market_", "years", "quarter", "days"),
    [
        ("IN", ["2025-03-31"], "2025-03-31", 60), ("IN", ["2025-03-31"], "2025-06-30", 45),
        ("IN", [], "2025-06-30", 60), ("US", ["2024-12-31"], "2024-12-31", 90),
        ("US", ["2024-12-31"], "2025-03-31", 45),
    ],
)  # fmt: skip
def test_a_result_counts_as_public_only_from_the_last_legal_day(
    market_, years, quarter, days
) -> None:
    raw = {"timeseries": {"result": [_yahoo_points("quarterly", quarter)]}}
    if years:
        raw["timeseries"]["result"].append(_yahoo_points("annual", *years))
    held = {f.period: f for f in read_figures(raw, market_, "X", date(2026, 12, 1))}
    row = held["quarter"]
    late = (row.known_on - row.period_end).days
    assert row.guessed and days <= late <= days + 5


def _figure(value: float, known: date, guessed: bool = False) -> Found:
    return Found(figures=[FigureRow(
        market="US", subject="AAPL", name="revenue", period="year", period_end=date(2024, 9, 30),
        value=value, unit="USD", known_on=known, guessed=guessed)])  # fmt: skip


@pytest.mark.parametrize("guessed", [False, True])
def test_a_corrected_figure_is_a_new_row_known_from_today(market, engine, guessed) -> None:
    filed = date(2024, 11, 1)
    market.row_factory = dict_row
    for value in (5, 5, 6, 6):
        keep(market, "sec", _figure(value, filed, guessed))
    held = market.execute("SELECT value, known_on FROM market.figures ORDER BY known_on").fetchall()
    assert [(r["value"], r["known_on"]) for r in held] == [(5, filed), (6, TODAY)]


# Time zones


def test_an_evening_in_india_is_the_morning_in_new_york() -> None:
    evening = datetime(2026, 12, 23, 13, 30, tzinfo=UTC)  # 19:00 in India, 08:30 in New York.
    assert over("IN", evening) == date(2026, 12, 23)
    assert over("US", evening) == date(2026, 12, 22)
    assert over("CRYPTO", evening) == date(2026, 12, 22)
    night = datetime(2026, 12, 23, 19, 0, tzinfo=UTC)  # 00:30 of the next day in India.
    assert over("IN", night) == date(2026, 12, 23)
    assert over("US", datetime(2026, 12, 23, 21, 45, tzinfo=UTC)) == date(2026, 12, 23)


def test_a_day_that_is_not_over_has_no_price(settings, market, web, engine) -> None:
    def answer(request):
        raw = yahoo_chart([10.0] * 30, end=TODAY)(request)
        now = datetime.now(UTC).timestamp()
        raw["chart"]["result"][0]["meta"]["currentTradingPeriod"]["regular"] = {
            "start": datetime.combine(TODAY, datetime.min.time(), UTC).timestamp() + 4 * 3600,
            "end": now + 3600,
        }
        return raw

    web.on(YAHOO + "INFY.NS", answer)
    with fetching(settings, web):
        assert engine.bars("INFY", TODAY - timedelta(20)).last.day < TODAY


def test_a_price_that_came_at_night_was_known_on_that_indian_day(settings, market, engine) -> None:
    """The database may work in another time zone."""
    day = date(2026, 6, 1)
    saved(market, "INFY", {day: 10})
    market.execute("UPDATE market.prices SET received_at = '2026-06-01 20:00+00'")
    saved(market, "INFY", {day: 12})
    from finbuzz.data import reading

    for zone in ("UTC", "America/New_York"):
        market.execute(f"SET timezone = '{zone}'")
        for known, close in ((date(2026, 6, 2), 10), (TODAY, 12)):
            held = reading.prices(market, "nse_files", "IN", ["INFY"], day, day, known)
            assert held["INFY"][0].close == close


@pytest.mark.parametrize("wrong", [0, -37.63, float("nan"), float("inf"), "x"])
def test_a_price_that_is_none_makes_no_day(wrong) -> None:
    if wrong == "x":
        with pytest.raises(ValueError, match="could not convert"):
            found_bar(TODAY, 5, 6, wrong, 5, 1)
        return
    assert found_bar(TODAY, 5, 6, wrong, 5, 1) is None
    assert found_bar(TODAY, 5, 6, 4, 5, -1) is None

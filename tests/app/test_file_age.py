"""A saved file of futures and options has an age. An old one is not used without a yes."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.positioning import size

from .fake_data import FakeData
from .service_help import run_capability
from .test_options_plans import END, TODAY, ask, fact, notes, refused, today  # noqa: F401

FRESH, WEEKS, OLD = D(2026, 12, 23), D(2026, 11, 30), D(2026, 11, 2)
"""1, 24 and 52 days before the day of these tests. The first of 45 days is 9 November."""
YES = {"old_file": True}


@pytest.fixture(autouse=True)
def day_of_size(monkeypatch):
    monkeypatch.setattr(size, "local_day", lambda market: TODAY)


def saved(symbol="BIGIT", day=FRESH, *, lot=400, price=1500.0, ends=END, closes=True):
    fake = FakeData(today=TODAY)
    strikes = [round(price * k, 2) for k in (0.95, 1.0, 1.05)]
    fake.options(symbol, day, price, ends, strikes, lot_size=lot, iv=0.25)
    if closes:
        kind = "index" if symbol == "NIFTY50" else "share"
        fake.share(symbol, kind=kind, start=D(2024, 12, 2), days=538, price=price, wiggle=0.8)
    return fake


def head(result):
    return result["payload"]["headline"]


STRATEGY = {"symbol": "BIGIT", "spot": 1500, "strategy": "bull_call_spread",
            "strikes": "1500; 1575", "premiums": "60; 30", "expiry": END}  # fmt: skip
PROTECT = {"symbol": "BIGIT", "spot": 1500, "shares": 800, "expiry": END, "put_strike": 1425,
           "put_price": 22, "call_strike": 1575, "call_price": 25}  # fmt: skip
EXPIRY = {"symbol": "BIGIT", "spot": 1500, "expiry": END, "positions": "sell, call, 1575, 25, 1"}
ROLL = {"symbol": "BIGIT", "spot": 1500, "futures": "2027-01-26, 1510\n2027-02-23, 1520",
        "lots": 1}  # fmt: skip
WITH_LOT = [("strategy", STRATEGY), ("protect", PROTECT), ("expiry", EXPIRY), ("futures", ROLL)]


@pytest.mark.parametrize(("name", "given"), WITH_LOT)
def test_the_lot_of_a_share_from_an_old_file_needs_a_yes(db, founder, name, given):
    assert ask(db, founder, name, saved(), **given)["status"] != "stale"
    code, why = refused(db, founder, name, saved(day=OLD), **given)
    assert code == "old_lot", why
    assert "02 Nov 2026" in why and "400" in why and "52 days" in why
    result = ask(db, founder, name, saved(day=OLD), **given, **YES)
    assert "02 Nov 2026" in head(result) and result["status"] == "stale", head(result)
    typed = ask(db, founder, name, saved(day=OLD), **given, lot=500)
    assert "02 Nov 2026" not in head(typed) and typed["status"] != "stale"


@pytest.mark.parametrize(("name", "given"), WITH_LOT)
def test_a_file_of_some_weeks_is_used_and_its_day_stands_first(db, founder, name, given):
    result = ask(db, founder, name, saved(day=WEEKS), **given)
    assert "30 Nov 2026" in head(result), head(result)
    fresh = ask(db, founder, name, saved(), **given)
    assert "23 Dec 2026" not in head(fresh)


@pytest.mark.parametrize("given", [{}, YES])
def test_a_newer_lot_in_the_rule_book_always_wins(db, founder, given):
    """Nifty: 75 until 30 December 2025, 65 since. A yes to old prices is no yes to a lot that
    is known to be over."""
    fake = saved("NIFTY50", D(2025, 11, 20), lot=75, price=24000.0, ends=D(2025, 12, 30))
    result = ask(db, founder, "strategy", fake, symbol="NIFTY50", spot=24000, expiry=END,
                 strategy="bull_call_spread", strikes="24000; 24500", premiums="310; 120",
                 **given)  # fmt: skip
    assert fact(result, "Units in one lot") == 65
    assert "31 Dec 2025" in notes(result) and "not verified" in notes(result)


def test_the_futures_size_of_an_old_file(db, founder):
    given = {"contract": "nifty50", "entry": 24000, "stop": 23800, "account": 5_000_000}
    for day, lot in ((D(2024, 10, 17), 25), (D(2025, 11, 20), 75)):
        fake = saved("NIFTY50", day, lot=lot, price=24000.0, ends=D(2025, 12, 30))
        run = run_capability(db, founder, "positioning.futures_size", given, data=fake)["result"]
        assert fact(run, "Money for one point of price") == 65
        # 1% of 50 lakh is 50,000; one lot loses 200 x 65 = 13,000. 3 lots.
        assert fact(run, "Contracts") == 3
    fresh = saved("NIFTY50", WEEKS, lot=60, price=24000.0)
    run = run_capability(db, founder, "positioning.futures_size", given, data=fresh)["result"]
    assert fact(run, "Money for one point of price") == 60 and "30 Nov 2026" in head(run)


def test_a_file_whose_contracts_have_all_ended_is_too_old(db, founder):
    """The next change of a list of contracts is the end of the last one in it."""
    fake = saved(day=WEEKS, ends=D(2026, 12, 22))
    code, why = refused(db, founder, "board", fake, symbol="BIGIT")
    assert code == "old_file" and "30 Nov 2026" in why and "ended" in why
    # The file has no lot for a later month, so a yes would not help and is not offered.
    code, why = refused(db, founder, "protect", fake, **PROTECT)
    assert code == "no_lot" and "Enter it" in why and "tick" not in why


def test_services_that_live_from_the_file_ask_for_a_newer_one(db, founder):
    for name, given in (("board", {}), ("futures", {}), ("volatility", {})):
        code, why = refused(db, founder, name, saved(day=OLD), symbol="BIGIT", **given)
        assert "02 Nov 2026" in why and "52 days" in why, (name, why)
        result = ask(db, founder, name, saved(day=OLD), symbol="BIGIT", **given, **YES)
        assert result["status"] == "stale" and "02 Nov 2026" in head(result), (name, head(result))
        weeks = ask(db, founder, name, saved(day=WEEKS), symbol="BIGIT", **given)
        assert weeks["status"] == "stale" and "30 Nov 2026" in head(weeks), (name, head(weeks))


def test_a_month_that_has_ended_is_not_the_next_future(db, founder):
    fake = saved(day=WEEKS, ends=D(2026, 12, 22))
    fake.options("BIGIT", WEEKS, 1510, END, [1500.0], lot_size=400, iv=0.25)
    result = ask(db, founder, "futures", fake, symbol="BIGIT")
    rows = result["payload"]["tables"][0]["rows"]
    assert [r[0] for r in rows] == [END.isoformat()]
    board = ask(db, founder, "board", fake, symbol="BIGIT")
    assert "26 Jan 2027" in head(board)


def test_prices_of_an_old_file_are_not_the_prices_of_today(db, founder):
    """Without a price typed, the newest close counts and not that of the old file."""
    fake = saved("NIFTY50", OLD, lot=65, price=20000.0, closes=False)
    fake.share("NIFTY50", kind="index", start=D(2024, 12, 2), days=538, price=24000, wiggle=0.8)
    result = ask(db, founder, "strategy", fake, symbol="NIFTY50", expiry=END, volatility=15,
                 strategy="bull_call_spread", strikes="24000; 24500")  # fmt: skip
    assert "02 Nov 2026" in notes(result) and "not used" in notes(result)
    assert result["status"] == "partial"
    last = fake.bars("NIFTY50", D(2026, 12, 1), TODAY).last
    assert last.day.isoformat() == result["as_of"][:10]


def test_a_hedge_with_an_old_file(db, founder):
    fake = saved("NIFTY50", OLD, lot=65, price=24000.0)
    fake.share("INFY", start=D(2024, 12, 2), days=538, price=1500, wiggle=0.8)
    given = {"holdings": "INFY, 4000", "expiry": END, "beta": 1}
    code, why = refused(db, founder, "hedge", fake, **given)
    assert code == "no_price" and "02 Nov 2026" in why, why
    result = ask(db, founder, "hedge", fake, **given, **YES)
    assert "02 Nov 2026" in head(result) and result["status"] == "stale"

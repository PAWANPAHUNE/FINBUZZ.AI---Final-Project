"""The board, volatility, futures and the hedge of a portfolio, on made-up chains."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import numpy as np
import pytest

from finbuzz.data.contracts import Chain

from .fake_data import FakeData
from .test_options_plans import TODAY, ask, fact, notes, refused, table, today  # noqa: F401

NEAR, NEXT, DAY = D(2026, 12, 29), D(2027, 1, 26), D(2026, 12, 23)
STRIKES = [23500.0, 24000.0, 24500.0]


def chain(contracts=None, symbol="NIFTY50", day=DAY, **more):
    fake = FakeData(today=TODAY)
    fake.options(symbol, day, 24000, NEAR, STRIKES, lot_size=65, iv=0.15)
    fake.options(symbol, day, 24000, NEXT, STRIKES, lot_size=65, iv=0.15)
    held = fake._chains[symbol, day]
    if contracts:
        fake._chains[symbol, day] = Chain(
            symbol=symbol, day=day, spot=24000, source=held.source,
            contracts=tuple(contracts(c) for c in held.contracts),
        )  # fmt: skip
    return fake


def test_the_board_by_hand(db, founder):
    """Calls open: 10, 20, 70. Puts: 90, 50, 10. 150 / 100 = 1.5. The day before 140 / 100.
    Max pain at 24,000: calls 10 x 500 + puts 10 x 500 = 10,000, less than at the others."""
    calls, puts = (dict(zip(STRIKES, x, strict=True)) for x in ((10, 20, 70), (90, 50, 10)))

    def open_(c):
        if c.kind == "future":
            return c
        side = calls if c.kind == "call" else puts
        change = 10 if c.kind == "put" and c.strike == 23500 else 0
        return c.model_copy(update={"open_interest": side[c.strike], "oi_change": change})

    result = ask(db, founder, "board", chain(open_), symbol="nifty")
    assert fact(result, "Puts for each call") == 1.5
    assert fact(result, "The day before") == 1.4
    assert fact(result, "Max pain") == 24000
    assert table(result, "Where most is open")[0] == ["Calls", 24500, 70, 0]
    middle = next(r for r in table(result, "By strike") if r[0] == 24000)
    # The made-up options were priced at 15%.
    assert middle[4] == pytest.approx(15, abs=0.2) and middle[8] == pytest.approx(15, abs=0.2)
    assert "no proven power" in notes(result)


def test_without_a_file_the_board_says_how_to_get_one(db, founder):
    code, why = refused(db, founder, "board", symbol="NIFTY50")
    assert code == "no_chain"
    assert refused(db, founder, "board", chain(), symbol="NIFTY50", expiry=D(2027, 3, 30))[0] == (
        "no_expiry"
    )


def test_an_old_file_is_called_old(db, founder):
    result = ask(db, founder, "board", chain(day=D(2026, 12, 15)), symbol="NIFTY50")
    assert result["status"] == "stale"


def test_the_saved_file_gives_prices_and_lots_to_a_strategy(db, founder):
    result = ask(db, founder, "strategy", chain(), symbol="NIFTY50", expiry=NEXT,
                 strategy="long_straddle", strikes="24000")  # fmt: skip
    assert fact(result, "Units in one lot") == 65
    assert fact(result, "Volatility used") == pytest.approx(15, abs=0.2)
    # Typed prices of another day are not mixed with those of the file.
    code, _ = refused(db, founder, "strategy", chain(), symbol="NIFTY50", expiry=NEXT, spot=25000,
                      strategy="long_straddle", strikes="25000")  # fmt: skip
    assert code == "no_volatility"


# Volatility


def vix(values, moves):
    fake = FakeData(today=TODAY)
    days = len(values)
    start = D(2024, 12, 24)
    fake.share("INDIAVIX", kind="index", start=start, closes=list(values))
    prices = 24000 * np.exp(np.cumsum(np.tile([moves, -moves], days // 2 + 1)[:days]))
    fake.share("NIFTY50", kind="index", start=start, closes=[float(p) for p in prices])
    return fake


def test_the_place_of_the_vix_in_its_past(db, founder):
    """500 days from 10 up to 20 and then 12: lower were those of the first fifth."""
    line = [*np.linspace(10, 20, 500), 12]
    result = ask(db, founder, "volatility", vix(line, 0.005), symbol="NIFTY50", years=3)
    assert fact(result, "Volatility of the options now") == 12
    assert fact(result, "Days that were lower") == pytest.approx(20, abs=1)
    assert fact(result, "Place between lowest and highest") == 20
    # Half a percent up and down each day is about 8% a year, below every value of the VIX.
    assert fact(result, "How much it really moved in the last month") == pytest.approx(8.1, abs=0.2)
    assert fact(result, "Days on which options were dearer than what came") == 100
    assert "cheap" in result["payload"]["headline"]


def test_a_share_without_a_past_of_its_options_is_held_against_its_moves(db, founder):
    fake = FakeData(today=TODAY)
    fake.share("INFY", start=D(2025, 1, 1), days=500, price=1500, wiggle=1)
    result = ask(db, founder, "volatility", fake, symbol="INFY", now=60)
    assert result["reason_code"] == "no_past_of_options"
    assert "look dearer than they are" in notes(result) and "dear" in result["payload"]["headline"]
    assert refused(db, founder, "volatility", fake, symbol="INFY")[0] == "no_volatility"


# Futures


def test_the_premium_and_the_roll_by_hand(db, founder):
    """33 days to 26 January: 120 / 24,000 x 365 / 33 = 5.53% a year. The next month is 140 dearer:
    two lots of 65 pay 18,200."""
    result = ask(db, founder, "futures", symbol="NIFTY50", spot=24000, lots=2, lot=65,
                 futures="2027-01-26, 24120\n2027-02-23, 24260")  # fmt: skip
    assert fact(result, "Next future against it") == 120
    assert fact(result, "The same a year") == round(120 / 24000 * 365 / 33 * 100, 2) == 5.53
    assert fact(result, "Next month less this month") == 140
    assert fact(result, "Price difference for your lots") == 18200
    # Selling 31,35,600: STT 0.05% alone is 1,568.
    assert fact(result, "Charges for moving them") > 1568
    short = ask(db, founder, "futures", symbol="NIFTY50", spot=24000, lots=2, lot=65, short=True,
                futures="2027-01-26, 24120\n2027-02-23, 24260")  # fmt: skip
    assert fact(short, "Price difference for your lots") == -18200


def test_futures_from_the_file(db, founder):
    result = ask(db, founder, "futures", chain(), symbol="NIFTY50")
    assert fact(result, "Next future against it") == 0
    assert fact(result, "Already in later months") == 50


def test_a_future_far_from_the_price_is_refused(db, founder):
    code, why = refused(db, founder, "futures", symbol="INFY", spot=750,
                        futures="2027-01-26, 1500")  # fmt: skip
    assert code == "far_off" and "split" in why


# The hedge


def market(beta=1.5, noise=0.0, days=260):
    """A share that moves by beta times the index each day."""
    draw = np.random.default_rng(5)
    moves = draw.normal(0, 0.01, days)
    own = beta * moves + draw.normal(0, noise, days) if noise else beta * moves
    fake = FakeData(today=TODAY)
    for name, line, last, kind in (
        ("NIFTY50", moves, 24000, "index"),
        ("TESTA", own, 1000, "share"),
    ):
        prices = np.cumprod(1 + line)
        fake.share(name, kind=kind, start=D(2025, 12, 25), closes=list(prices / prices[-1] * last))
    return fake


HEDGE = {"holdings": "TESTA, 3120", "expiry": NEXT, "future_price": 24000, "put_strike": 24000,
         "put_price": 300, "lot": 65}  # fmt: skip


def test_a_hedge_by_hand(db, founder):
    """3120 x 1,000 = 31,20,000, beta 1.5: 46,80,000 in index terms = 3 lots of 15,60,000. A fall of
    10% costs 4,68,000 and three futures bring 195 x 2,400 = 4,68,000."""
    result = ask(db, founder, "hedge", market(), **HEDGE)
    assert fact(result, "They follow the index by") == 1.5
    assert (fact(result, "Lots"), fact(result, "Left open or too much")) == (3, 0)
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert "about 100%" in result["payload"]["headline"]
    assert rows["Do nothing"][4:] == [-468000, 0, 468000]
    assert rows["Futures sold"][4:] == [0, 0, 0]
    # Puts cost 195 x 300 = 58,500 whatever comes.
    assert rows["Puts at 24,000"][2] == 58500
    assert rows["Puts at 24,000"][4:] == [-58500, -58500, 409500]


def test_a_small_portfolio_fits_no_lot(db, founder):
    result = ask(db, founder, "hedge", market(), **{**HEDGE, "holdings": "TESTA, 100"})
    assert result["reason_code"] == "less_than_lot"
    assert "No whole lot fits" in result["payload"]["headline"]


def test_the_headline_says_what_whole_lots_really_offset(db, founder):
    """2,000 x 1,000 x 1.5 = 30,00,000 in index terms; two lots of 15,60,000 are 104% of it."""
    result = ask(db, founder, "hedge", market(), **{**HEDGE, "holdings": "TESTA, 2000"})
    said = result["payload"]["headline"]
    assert "2 lots of NIFTY50" in said and "about 104%" in said
    assert "You asked for 100%" in said


def test_a_hedge_that_fits_badly_is_named(db, founder):
    result = ask(db, founder, "hedge", market(beta=0.5, noise=0.02),
                 **{**HEDGE, "holdings": "TESTA, 9000"})  # fmt: skip
    assert "This hedge fits badly" in notes(result)


def test_a_holding_without_prices_is_left_out_by_name(db, founder):
    result = ask(db, founder, "hedge", market(), **{**HEDGE, "holdings": "TESTA, 3120\nGONE, 5"})
    assert result["reason_code"] == "not_all_known"
    assert table(result, "Left out")[0][0] == "GONE"

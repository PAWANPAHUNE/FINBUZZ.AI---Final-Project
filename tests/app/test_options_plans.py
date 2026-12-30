"""Strategies, expiry days, protection of shares and rupee pairs, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.finance import options as formulas
from finbuzz.services.options import board, currency, expiry, hedge, premium, protect, strategy
from finbuzz.services.options import volatility as dear
from finbuzz.services.registry import get
from finbuzz.services.words import show

from .fake_data import FakeData
from .service_help import run_capability

TODAY, END = D(2026, 12, 24), D(2027, 1, 26)


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (board, currency, dear, expiry, hedge, premium, protect, strategy):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def ask(db, founder, name, data=None, **given):
    run = run_capability(db, founder, f"options.{name}", given,
                         data=data or FakeData(today=TODAY))  # fmt: skip
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def refused(db, founder, name, data=None, **given):
    run = run_capability(db, founder, f"options.{name}", given,
                         data=data or FakeData(today=TODAY))  # fmt: skip
    assert run["result"]["payload"] is None
    return run["result"]["reason_code"], run["reason"]


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def notes(result):
    return " ".join(result["payload"]["notes"])


SPREAD = {"symbol": "NIFTY50", "spot": 24000, "expiry": END, "lot": 65, "strikes": "24000; 24500",
          "premiums": "310; 120", "strategy": "bull_call_spread"}  # fmt: skip


def test_a_bull_call_spread_on_the_nifty_by_hand(db, founder):
    """190 paid for one unit, 65 units: 12,350. At best 500 - 190 = 310 x 65 = 20,150."""
    result = ask(db, founder, "strategy", risk_money=26000, **SPREAD)
    assert fact(result, "You pay") == fact(result, "Most loss") * -1 == 12350
    assert fact(result, "Most gain") == 20150
    assert "break-even at 24,190" in result["payload"]["headline"]
    # Premiums of 20,150 bought and 7,800 sold. STT: 0.15% of 7,800 = 12. Stamp: 0.003% = 0.60.
    # Exchange: 0.03553% of both = 7.16 + 2.77. SEBI: 0.02 + 0.01. GST: 18% of these = 1.79.
    charges = fact(result, "Charges to open")
    assert 20 < charges < 30
    assert fact(result, "How many of these fit your risk") == int(26000 // (12350 + 2 * charges))
    assert "end in money" in notes(result) and "margin calculator" in notes(result)


def test_an_unlimited_loss_is_said_and_never_sized(db, founder):
    result = ask(db, founder, "strategy", risk_money=26000, symbol="INFY", spot=1500, lot=400,
                 expiry=END, legs="sell, call, 1600, 20, 1")  # fmt: skip
    assert "no limit to the loss" in result["payload"]["headline"]
    assert fact(result, "Most loss") == "no limit"
    assert show("no limit", "INR") == "no limit"
    assert fact(result, "How many of these fit your risk") is None
    assert "A rise of 20% would cost about" in notes(result)
    # 1,800 at the end: 200 less the 20 taken in, 400 units.
    assert "₹72,000" in notes(result)
    assert "delivery of the shares" in notes(result)


def test_prices_that_are_missing_come_from_the_volatility(db, founder):
    given = {k: v for k, v in SPREAD.items() if k != "premiums"}
    result = ask(db, founder, "strategy", volatility=15, rate=0, **given)
    years = (END - TODAY).days / 365
    fair = [formulas.black_scholes("call", 24000, k, years, 0, 0.15) for k in (24000, 24500)]
    assert fact(result, "You pay") == pytest.approx((fair[0] - fair[1]) * 65, abs=0.01)
    code, why = refused(db, founder, "strategy", spot=24000, lot=65, expiry=END,
                        strategy="long_straddle", strikes="24000")  # fmt: skip
    assert code == "no_volatility" and "enter a volatility" in why


def test_an_american_option_has_a_hundred_shares_and_can_be_called_early(db, founder):
    result = ask(db, founder, "strategy", market="US", symbol="AAPL", spot=180, expiry=END,
                 strategy="bull_call_spread", strikes="180; 185", premiums="5; 2.5")  # fmt: skip
    assert fact(result, "You pay") == 250
    assert "exercised on any day" in notes(result)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"strikes": "24000"}, "strikes"), ({"strikes": "24500; 24000"}, "strikes"),
        ({"premiums": "310"}, "prices"), ({"expiry": D(2026, 12, 1)}, ""),
        ({"legs": "buy, call, 24000, 10"}, ""), ({"strategy": "calendar", "strikes": "24000"}, ""),
        ({"lot": None, "symbol": "INFY"}, "no_lot"),
    ],
)  # fmt: skip
def test_what_does_not_fit_together_is_refused(db, founder, change, code):
    found = refused(db, founder, "strategy", **{**SPREAD, **change})[0]
    assert found == code or not code


def test_results_before_the_end_are_named(db, founder):
    fake = FakeData(today=TODAY)
    fake.event("results", D(2027, 1, 14), symbol="INFY", known_on=TODAY)
    result = ask(db, founder, "strategy", fake, symbol="INFY", spot=1500, lot=400, expiry=END,
                 legs="buy, call, 1500, 50")  # fmt: skip
    assert "Results are due on 14 Jan 2027" in notes(result)


# The last day


def test_an_option_sold_on_its_last_day_by_hand(db, founder):
    """Two lots of the 24,500 call at 12.50 bring at most 1,625. A rise of 5% from 24,480 ends at
    25,704: 1,204 x 130 = 1,56,520 less 1,625 = 1,54,895."""
    result = ask(db, founder, "expiry", symbol="NIFTY50", spot=24480, expiry=TODAY, lot=65,
                 positions="sell, call, 24500, 12.5, 2")  # fmt: skip
    said = result["payload"]["headline"]
    assert "end today" in said and "₹1,625" in said and "₹1,54,895" in said
    assert fact(result, "If the price ends where it is") == 1625
    one = table(result, "One by one")[0]
    # 1% higher is 24,724.80: 224.80 x 130.
    assert one[1:] == [-130, 0, 1625, 29224]
    assert "can cost many times that" in notes(result)


def test_shares_that_must_be_delivered(db, founder):
    """A sold call at 1,500 with the share at 1,520: 400 shares are due and only 100 are there."""
    given = {"symbol": "INFY", "spot": 1520, "expiry": TODAY, "lot": 400,
             "positions": "sell, call, 1500, 22, 1"}  # fmt: skip
    result = ask(db, founder, "expiry", shares=100, **given)
    assert fact(result, "Shares you must deliver") == 400
    assert fact(result, "Money for the shares") == -600000
    assert result["reason_code"] == "shares_missing" and "missing 300" in notes(result)
    assert ask(db, founder, "expiry", shares=400, **given)["status"] == "ok"


def test_money_for_shares_that_come_in(db, founder):
    """A sold put at 1,500: out of the money at 1,510, but 1% lower 6,00,000 are due."""
    given = {"symbol": "INFY", "spot": 1510, "expiry": TODAY, "lot": 400,
             "positions": "sell, put, 1500, 5, 1"}  # fmt: skip
    result = ask(db, founder, "expiry", cash=100000, **given)
    assert result["reason_code"] == "money_missing" and "₹6,00,000" in notes(result)
    assert fact(result, "Shares you must take") == 0


def test_contracts_of_one_share_count_against_each_other(db, founder):
    """Both calls in the money: 400 in at 1,450 and 400 out at 1,500. Nothing is left to deliver."""
    result = ask(db, founder, "expiry", symbol="INFY", spot=1600, expiry=TODAY, lot=400,
                 positions="buy, call, 1450, 150\nsell, call, 1500, 100")  # fmt: skip
    assert fact(result, "Shares you must deliver") == fact(result, "Shares you must take") == 0
    assert fact(result, "Money for the shares") == -20000


def test_a_far_call_is_not_said_to_cost_at_a_move_that_still_gains(db, founder):
    """A call at 36,000 with the index at 24,000: 20% up still gains. 100% up: 48,000 - 36,000 - 5
    = 11,995 x 65 = 7,79,675."""
    result = ask(db, founder, "strategy", spot=24000, lot=65, expiry=END, volatility=20,
                 legs="sell, call, 36000, 5, 1")  # fmt: skip
    assert "A rise of 100% would cost about ₹7,79,675" in notes(result)


def test_on_the_last_day_no_chance_is_named_and_no_price_made_up(db, founder):
    given = {"spot": 24480, "lot": 65, "expiry": TODAY, "volatility": 15}
    result = ask(db, founder, "strategy", legs="sell, call, 24500, 12.5, 1", **given)
    assert fact(result, "Chance of a gain") is None
    assert refused(db, founder, "strategy", legs="sell, call, 24500", **given)[0] == "no_price"
    shares = {"symbol": "INFY", "shares": 400, "spot": 1500, "lot": 400, "expiry": TODAY,
              "put_strike": 1420, "call_strike": 1580, "volatility": 30}  # fmt: skip
    assert refused(db, founder, "protect", **shares)[0] == "no_price"


def test_a_price_that_was_worked_out_is_named(db, founder):
    result = ask(db, founder, "strategy", spot=24000, lot=65, expiry=END, volatility=15,
                 strategy="bull_call_spread", strikes="24000; 24500")  # fmt: skip
    assert (result["status"], result["reason_code"]) == ("partial", "price_worked_out")
    assert "No price is known of: call 24,000, call 24,500" in notes(result)


@pytest.mark.parametrize("given", [{"premiums": "310; 0"}, {"strikes": "0; 24500"},
                                   {"premiums": "99999999999; 5"}])  # fmt: skip
def test_numbers_that_cannot_be_are_refused_in_words(db, founder, given):
    typed = {"strikes": "24000; 24500", "premiums": "310; 120"} | given
    why = refused(db, founder, "strategy", spot=24000, lot=65, expiry=END, volatility=15,
                  strategy="bull_call_spread", **typed)[1]  # fmt: skip
    assert "above zero" in why or "from the lowest up" in why


def test_the_example_of_a_rupee_pair_does_not_declare_the_payment_for_you():
    assert "agreed" not in get("options.currency").example


def test_the_example_of_an_expiry_day_is_about_contracts_that_still_run():
    """The page works out its example by itself, so a date that has passed greets a person with
    an error. Read from the real clock on purpose."""
    assert D.fromisoformat(get("options.expiry").example["expiry"]) > D.today()


# Your own shares


def test_the_ways_to_protect_shares_by_hand(db, founder):
    """900 shares at 1,500, lots of 400: 800 covered. Put 1,420 at 22 = 17,600; call 1,580 at 25 =
    20,000. Worst with the put: 800 x (80 + 22) + 100 x 1,500 = 2,31,600."""
    result = ask(db, founder, "protect", symbol="INFY", shares=900, expiry=END, spot=1500, lot=400,
                 put_strike=1420, put_price=22, call_strike=1580, call_price=25)  # fmt: skip
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert rows["Protective put"][1] == 17600 and rows["Protective put"][3] == -231600
    assert rows["Protective put"][4] == "no limit"
    assert rows["Covered call"][1] == -20000
    assert rows["Covered call"][3] == -900 * 1500 + 20000
    # Collar: 800 x (80 + 25 - 22) = 66,400, and the 100 free shares have no limit.
    assert rows["Collar"][1] == -2400 and rows["Collar"][4] == "no limit"
    assert fact(result, "Shares not covered") == 100
    assert "no lot covers" in result["payload"]["headline"]


def test_a_collar_on_whole_lots_has_two_limits(db, founder):
    result = ask(db, founder, "protect", symbol="INFY", shares=800, expiry=END, spot=1500, lot=400,
                 put_strike=1420, put_price=22, call_strike=1580, call_price=25)  # fmt: skip
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert (rows["Collar"][3], rows["Collar"][4]) == (-800 * 77, 800 * 83)


def test_fewer_shares_than_one_lot_are_refused(db, founder):
    assert refused(db, founder, "protect", symbol="INFY", shares=100, expiry=END, spot=1500,
                   lot=400)[0] == "less_than_lot"  # fmt: skip


# Rupee pairs


FEES = {"pair": "USDINR", "direction": "pay", "amount": 24500, "due": "2027-05-15",
        "agreed": True, "spot": 92, "future": 93}  # fmt: skip


def test_covering_a_payment_by_hand(db, founder):
    """24 contracts of 1,000. At +10% the rate is 101.20: 24,500 x 101.20 = 24,79,400; the contracts
    gain 24,000 x 8.20 = 1,96,800."""
    result = ask(db, founder, "currency", **FEES)
    assert (fact(result, "Contracts"), fact(result, "Not covered")) == (24, 500)
    assert table(result, "What the payment would cost")[-1] == [10, 101.2, 2479400, 196800, 2282600]
    assert fact(result, "Cost of the cover against today's rate") == 24000
    assert result["payload"]["headline"].startswith("Buy 24 contracts")


def test_money_that_comes_in_is_covered_by_selling(db, founder):
    """At -10% it brings 82.80 x 24,500 = 20,28,600, and the contracts 24,000 x 10.20."""
    result = ask(db, founder, "currency", **{**FEES, "direction": "receive"})
    assert table(result, "What the payment would bring")[0][2:] == [2028600, 244800, 2273400]
    assert result["payload"]["headline"].startswith("Sell 24 contracts")


def test_yen_are_quoted_for_a_hundred(db, founder):
    result = ask(db, founder, "currency", pair="JPYINR", direction="pay", amount=1000000,
                 due="2027-05-15", agreed=True, spot=60, future=61, usdinr=92)  # fmt: skip
    assert fact(result, "Contracts") == 10
    assert "₹6,10,000" in result["payload"]["headline"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"agreed": False}, "no_exposure"), ({"hedged": 24500}, "covered_twice"),
        ({"due": "2028-06-01"}, "too_long"), ({"amount": 900}, "less_than_lot"),
        ({"amount": 6000000}, "above_limit"), ({"other_open": 4990000}, "above_limit"),
    ],
)  # fmt: skip
def test_what_the_rbi_does_not_allow_is_refused(db, founder, change, code):
    assert refused(db, founder, "currency", **{**FEES, **change})[0] == code

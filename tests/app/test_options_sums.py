"""Several options together, by hand and against the original scripts."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from finbuzz.finance import options, risk, spreads
from finbuzz.finance.spreads import READY, Market, Part

from .original_scripts import original

FLAT = Market(100)


def test_our_prices_and_greeks_are_those_of_the_original():
    theirs = original("options-strategy-advisor", "black_scholes").OptionPricer
    for spot, strike, years, rate, wide, dividend in (
        (100, 100, 1, 0.0, 0.2, 0), (180, 185, 30 / 365, 0.053, 0.25, 0.01),
        (24000, 23000, 0.02, 0.06, 0.13, 0.012), (50, 80, 2, 0.03, 0.6, 0),
    ):  # fmt: skip
        held = theirs(S=spot, K=strike, T=years, r=rate, sigma=wide, q=dividend)
        for kind in ("call", "put"):
            price = held.call_price() if kind == "call" else held.put_price()
            assert options.black_scholes(kind, spot, strike, years, rate, wide, dividend) == (
                pytest.approx(price, abs=1e-6)
            )
            ours = options.greeks(kind, spot, strike, years, rate, wide, dividend)
            named = held.get_all_greeks(kind)
            for name in ("delta", "gamma", "theta", "vega", "rho"):
                assert getattr(ours, name) == pytest.approx(named[name], rel=1e-6, abs=1e-9), name


def test_our_volatility_of_the_past_differs_from_the_original_only_in_its_divisor():
    """The original divides by the number of changes, ours by one less, as is usual for a sample."""
    theirs = original("options-strategy-advisor", "black_scholes")
    prices = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.01, 60))))
    ours = risk.volatility(np.log(prices).diff().dropna().tail(30), 252)
    named = theirs.calculate_historical_volatility(prices.to_numpy(), window=30)
    assert ours * math.sqrt(29 / 30) == pytest.approx(named, rel=1e-6)


def built(name, strikes, prices, share=100.0):
    """All options of one ready strategy with these prices, one unit each."""
    prices = iter(prices)
    return [
        Part("share", sign, share) if kind == "share"
        else Part(kind, sign, next(prices), strikes[place], 0.5 if later else 0.25, 0.2)
        for sign, kind, place, later in READY[name][1]
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("name", "strikes", "prices", "profit", "loss", "evens"),
    [
        # Share at 100, call 110 sold for 3: most 13, all but 3 can be lost, even at 97.
        ("covered_call", [110], [3], 13, -97, [97]),
        ("cash_secured_put", [90], [2], 2, -88, [88]),
        ("protective_put", [95], [2], None, -7, [102]),
        ("collar", [95, 110], [2, 3], 11, -4, [99]),
        ("bull_call_spread", [100, 105], [4, 2], 3, -2, [102]),
        ("bull_put_spread", [95, 100], [2, 4], 2, -3, [98]),
        ("bear_call_spread", [100, 105], [4, 2], 2, -3, [102]),
        ("bear_put_spread", [95, 100], [2, 4], 3, -2, [98]),
        ("long_straddle", [100], [4, 5], None, -9, [91, 109]),
        ("long_strangle", [95, 105], [2, 3], None, -5, [90, 110]),
        ("short_straddle", [100], [4, 5], 9, None, [91, 109]),
        ("short_strangle", [95, 105], [2, 3], 5, None, [90, 110]),
        # Put 90 bought 1, put 95 sold 2, call 105 sold 3, call 110 bought 1: 3 taken in.
        ("iron_condor", [90, 95, 105, 110], [1, 2, 3, 1], 3, -2, [92, 108]),
        ("iron_butterfly", [90, 100, 110], [1, 4, 5, 1], 7, -3, [93, 107]),
        ("ratio_spread", [100, 110], [5, 2], 9, None, [101, 119]),
    ],
)
def test_ready_strategies_by_hand(name, strikes, prices, profit, loss, evens):
    found = spreads.outcome(built(name, strikes, prices), FLAT)
    assert (found.most_profit, found.most_loss) == (profit, loss)
    assert found.break_evens == pytest.approx(tuple(evens))
    assert spreads.strikes_needed(name) == len(strikes)


def test_two_ends_are_looked_at_on_the_first_one():
    """Sold and bought at the same strike: at the strike the sold one is gone, the other is not."""
    parts = built("calendar", [100], [4, 6])
    end = spreads.first_end(parts)
    assert end == 0.25 and not spreads.one_end(parts)
    left = options.black_scholes("call", 100, 100, 0.25, 0, 0.2)
    assert spreads.result(parts, 100, FLAT, end) == pytest.approx(4 + left - 6)
    found = spreads.outcome(parts, FLAT)
    assert found.most_profit == pytest.approx(left - 2, abs=0.01)
    assert found.most_loss == pytest.approx(-2, abs=0.01)
    assert len(found.break_evens) == 2


def test_the_chance_of_a_gain_by_hand():
    """No rate: the chance to end above K is N(d2). A share bought at its price: N(-spread/2)."""
    wide = 0.2
    spread = wide * math.sqrt(0.25)
    call = [Part("call", 1, 4, 100, 0.25, wide)]
    d2 = (math.log(100 / 104) - spread**2 / 2) / spread
    assert spreads.chance_of_gain(call, FLAT, wide) == pytest.approx(
        0.5 * math.erfc(-d2 / math.sqrt(2))
    )
    sold = [Part("call", -1, 4, 100, 0.25, wide)]
    both = spreads.chance_of_gain(call, FLAT, wide) + spreads.chance_of_gain(sold, FLAT, wide)
    assert both == pytest.approx(1)


def test_a_position_adds_up_its_greeks():
    parts = [Part("share", 100, 100), Part("call", -100, 3, 105, 0.25, 0.2)]
    one = options.greeks("call", 100, 105, 0.25, 0, 0.2)
    found = spreads.greeks(parts, FLAT)
    assert found.delta == pytest.approx(100 - 100 * one.delta)
    assert found.theta == pytest.approx(-100 * one.theta) and found.theta > 0
    ended = spreads.greeks([Part("put", -50, 3, 105, 0, 0.2)], FLAT)
    assert ended.delta == 50


def test_max_pain_by_hand():
    """At 100: puts 110 cost 10 x 5 = 50. At 110: calls 100 cost 10 x 10 = 100."""
    assert spreads.pain({100: 10, 110: 1}, {100: 2, 110: 5}) == 100
    assert spreads.pain({100: 10, 110: 1}, {100: 2, 110: 50}) == 110
    assert spreads.pain({}, {}) is None


def test_the_place_in_the_past():
    """12 in 10, 11, 13, 20: two of four lie below it; between 10 and 20 it stands at a fifth."""
    assert spreads.place_in(12, [10, 11, 13, 20]) == (0.5, 0.2)
    assert spreads.place_in(25, [10, 20]) == (1.0, 1.0)

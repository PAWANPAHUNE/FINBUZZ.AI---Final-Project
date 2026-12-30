"""The rules that people use every day: a stop that follows, a shortest time, a fixed sum, a look at
the index alone. Every result was worked out by hand before the engine knew the rule."""

from __future__ import annotations

from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.finance import indicators
from finbuzz.quant import formula, say, spec, universe
from finbuzz.quant.engine import run
from finbuzz.quant.spec import BadStrategy, look_back
from finbuzz.services.kit import CannotDo

from .quant_help import charges, context, flat, free_rules, no_charges, prices, rules_of
from .test_backtest_engine import CASH, DAYS, held_from_the_second_day, shares, told
from .test_quant_formula import flat as view_of
from .test_quant_formula import give, market

STILL = (100, 101, 99.5, 100)


def stops(tested) -> list[D]:
    return [o.stop for o in tested.orders if o.kind == "stop"]


# A stop that follows the highest close


def test_the_stop_follows_the_highest_close_and_never_falls() -> None:
    # Bought at 100. Closes 100, 110, 105: 10% below the highest so far are 90, 99 and 99 again.
    # The high of 115 on the first day after does not count, only its close.
    rows = [(101, 115, 100, 110), (108, 109, 102, 105), (104, 104, 98, 100)]
    tested, sold = held_from_the_second_day(rows, exit={"trail_percent": 10})
    assert stops(tested) == [D(90), D(99), D(99)]
    assert sold == [(6, "sell", 500, D(99))]


def test_after_a_gap_it_is_filled_at_the_opening() -> None:
    rows = [(101, 111, 100, 110), (97, 98, 95, 96)]
    _, sold = held_from_the_second_day(rows, exit={"trail_percent": 10})
    assert sold == [(5, "sell", 500, D(97))]


def test_the_close_that_moves_the_stop_was_known_the_evening_before() -> None:
    """On the day that closes at 110 the price falls to 98 first. The stop of 99 comes later."""
    _, sold = held_from_the_second_day([(101, 111, 98, 110)], exit={"trail_percent": 10})
    assert sold == []


def test_the_price_that_was_paid_is_the_first_high() -> None:
    """Bought at 100 and closed at 95 on the same day: the stop is 90, not 10% below 95."""
    strategy = free_rules(enter="weekday() == 1", exit={"trail_percent": 10})
    path = [(100, 101, 99, 100), (100, 101, 94, 95), (95, 96, 91, 92)]
    tested = run(strategy, prices({"ONE": path}), cash=CASH, bill=no_charges)
    assert stops(tested) == [D(90)] and len(tested.fills) == 1


def test_a_split_and_a_dividend_leave_the_stop_where_it_was() -> None:
    # The highest close is 1100. One share becomes two, so 550, and 10% below that are 495.
    # The dividend is cash and moves no stop, as with a fixed one.
    rows = [(1000, 1010, 995, 1000)] * 2 + [
        (1000, 1110, 998, 1100), (550, 556, 545, 550), (540, 541, 494, 500)
    ]  # fmt: skip
    strategy = free_rules(enter="weekday() == 1", exit={"trail_percent": 10})
    held = prices({"ONE": rows}, splits={"ONE": {3: 2}}, dividends={"ONE": {4: 5}})
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert stops(tested) == [D(900), D(990), D(495)]
    assert told(tested)[-1] == (6, "sell", 100, D(495))


def test_average_ranges_are_those_of_the_day_of_the_signal() -> None:
    # The range of each day is 1.5, so twice of it are 3 below the highest close: 97, then 101.
    # The wild day before the last does not widen it.
    path = [(100, 100.75, 99.25, 100)] * 92
    more = [(100, 104.5, 99.5, 104), (104, 104, 100.5, 102), (102, 102.5, 101.5, 102)]
    strategy = free_rules(enter="weekday() == 1", exit={"trail_atr": 2})
    tested = run(strategy, prices({"ONE": [*path, *more]}, first=90), cash=CASH, bill=no_charges)
    assert stops(tested)[:2] == [D(97), D(101)]
    assert tested.fills[-1].price == D(101)


def test_of_a_fixed_and_a_following_stop_the_higher_one_counts() -> None:
    both = {"stop_percent": 5, "trail_percent": 10}
    rows = [(101, 111, 100, 110), (108, 109, 102, 105)]
    tested, _ = held_from_the_second_day(rows, exit=both)
    assert stops(tested) == [D(95), D(99)]


def test_a_stop_that_follows_is_the_first_stop_of_a_risk() -> None:
    rows = {"ONE": [STILL, (100, 102, 100, 101), STILL]}
    made = []
    for name in ("stop_percent", "trail_percent"):
        strategy = rules_of(size={"risk_percent": 1}, exit={name: 8})
        tested = run(strategy, prices(rows), cash=CASH, bill=charges(strategy))
        made.append([o.quantity for o in tested.orders if o.side == "buy"])
    assert made[0] == made[1] and made[0][0] > 0


# A shortest time


def test_no_rule_sells_before_the_shortest_time_and_then_at_once() -> None:
    # Bought on Tuesday the 3rd. Three trading days after it is Friday the 6th.
    rows = [STILL] * 5
    _, sold = held_from_the_second_day(rows, exit={"when": "price > 1", "at_least_days": 3})
    assert sold[0] == (6, "sell", 500, D(100))
    _, sold = held_from_the_second_day(rows, exit={"when": "price > 1"})
    assert sold[0] == (4, "sell", 500, D(100))


def test_a_target_waits_as_well_and_a_stop_never_does() -> None:
    exit_ = {"target_percent": 5, "stop_percent": 5, "at_least_days": 3}
    rows = [(104, 106, 103, 104)] * 4
    _, sold = held_from_the_second_day(rows, exit=exit_)
    assert sold == [(6, "sell", 500, D(105))]
    _, sold = held_from_the_second_day([(99, 99, 94, 96)], exit=exit_)
    assert sold == [(4, "sell", 500, D(95))]


# A fixed sum


def test_a_fixed_sum_buys_whole_shares_of_it() -> None:
    strategy = free_rules(enter="weekday() == 1", exit={"after_days": 50},
                          size={"amount": 25_050})  # fmt: skip
    tested = run(strategy, prices({"ONE": [STILL] * 3}), cash=CASH, bill=no_charges)
    assert told(tested) == [(3, "buy", 250, D(100))]


def test_a_fixed_sum_stays_under_the_most_in_one_share_and_under_the_money() -> None:
    def bought(cash: D, **limits) -> list[int]:
        strategy = free_rules(
            enter="weekday() == 1", exit={"after_days": 50}, size={"amount": 25_000},
            limits={"positions": 1} | limits,
        )  # fmt: skip
        tested = run(strategy, prices({"ONE": [STILL] * 3}), cash=cash, bill=no_charges)
        return [f.quantity for f in tested.fills]

    assert bought(CASH, most_in_one_percent=10) == [100]
    assert bought(D(20_000), most_in_one_percent=100) == [200]


def test_a_share_dearer_than_the_sum_is_passed_over() -> None:
    dear = [(60_000, 60_100, 59_900, 60_000)] * 3
    strategy = free_rules(enter="price > 0", size={"amount": 50_000})
    tested = run(strategy, prices({"ONE": dear}), cash=CASH * 10, bill=no_charges)
    assert {p.why for p in tested.passed} == {"too_dear"} and tested.orders == []


# The index alone


def test_the_index_of_the_evening_before_stops_purchases() -> None:
    # Up on Tuesday evening, down on Monday and Wednesday: bought on Wednesday only.
    strategy = free_rules(enter="price > 1", only_when="close > lag(close, 1)",
                          exit={"after_days": 1}, size={"weight_percent": 50})  # fmt: skip
    held = prices({"ONE": [STILL] * 6}, first=1, index=[100, 99, 101, 100, 99, 98])
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert told(tested) == [(5, "buy", 500, D(100)), (6, "sell", 500, D(100))]
    assert [(p.day.day, p.why) for p in tested.passed] == [(3, "market"), (6, "market")]


def test_the_index_of_the_day_itself_changes_nothing() -> None:
    strategy = free_rules(enter="price > 1", only_when="close > lag(close, 1)")
    made = []
    for last in (50, 200):
        held = prices({"ONE": [STILL] * 3}, first=1, index=[100, 101, last])
        made.append(told(run(strategy, held, cash=CASH, bill=no_charges)))
    assert made[0] == made[1] == [(4, "buy", 500, D(100))]


def test_a_fall_of_the_index_sells_everything_at_the_next_opening() -> None:
    strategy = free_rules(
        universe={"symbols": ["ONE", "TWO"]}, enter="weekday() == 1",
        exit={"when_market": "close < lag(close, 1)"}, size={"weight_percent": 25},
        limits={"positions": 2, "most_in_one_percent": 100},
    )  # fmt: skip
    held = prices({"ONE": [STILL] * 5, "TWO": [STILL] * 5}, index=[100, 101, 102, 101, 103])
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert told(tested) == [(3, "buy", 250, D(100))] * 2 + [(6, "sell", 250, D(100))] * 2
    assert [s.rule for s in tested.signals][-2:] == ["exit.when_market"] * 2


def test_the_shortest_time_holds_back_the_index_too() -> None:
    exit_ = {"when_market": "close < lag(close, 1)", "at_least_days": 3}
    strategy = free_rules(enter="weekday() == 1", exit=exit_)
    held = prices({"ONE": [STILL] * 6}, index=[100, 101, 100, 99, 98, 97])
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert told(tested)[1] == (6, "sell", 500, D(100))


def test_an_index_that_is_not_known_buys_and_sells_nothing() -> None:
    strategy = free_rules(enter="price > 1", only_when="close > sma(close, 3)",
                          exit={"when_market": "close < sma(close, 3)"})  # fmt: skip
    held = prices({"ONE": [STILL] * 6}, index=[100, 101, np.nan, np.nan, np.nan, np.nan])
    assert run(strategy, held, cash=CASH, bill=no_charges).fills == []


# What a file may say


@pytest.mark.parametrize("place, changed", [
    ("only_when", {"only_when": "high > lag(high, 1)"}),
    ("only_when", {"only_when": "volume_ratio(20) > 1"}),
    ("only_when", {"only_when": "above_index(20) > 1"}),
    ("only_when", {"only_when": "sma(close, 20)"}),
    ("only_when", {"only_when": "calm", "signals": {"calm": "atr(14) / close < 0.02"}}),
    ("exit.when_market", {"exit": {"when_market": "rank(change(close, 5)) < 3"}}),
    ("exit", {"exit": {"at_least_days": 5}}),
    ("exit", {"exit": {"at_least_days": 5, "stop_percent": 5}}),
    ("exit", {"exit": {"at_least_days": 5, "after_days": 4, "when": "close < open"}}),
    ("size.risk_percent", {"size": {"risk_percent": 1}, "exit": {"after_days": 5}}),
    ("size", {"size": {"amount": 1000, "weight_percent": 5}}),
    ("market_index", {"market_index": "SP500"}),
    ("market_index", {"market_index": "INDIAVIX"}),
])  # fmt: skip
def test_what_makes_no_sense_is_refused_by_its_place(place: str, changed: dict) -> None:
    with pytest.raises(BadStrategy) as caught:
        rules_of(**changed)
    assert place in dict(caught.value.faults), caught.value.faults


WHOLE = {
    "market_index": "NIFTYBANK", "only_when": "close > sma(close, 200)",
    "exit": {"when_market": "close < sma(close, 200)", "trail_percent": 8, "trail_atr": 3,
             "stop_percent": 5, "at_least_days": 5},
    "size": {"amount": 50_000},
}  # fmt: skip


def test_the_rules_are_said_in_whole_sentences_and_read_back_the_same() -> None:
    strategy = rules_of(**WHOLE)
    assert spec.read(spec.write(strategy)) == strategy
    text = " ".join(say.plainly(strategy))
    for said in (
        "Buys only when, read on the Nifty Bank alone, the close is above the average of the close "
        "over 200 days.",
        "Sells everything at the opening of the next trading day when, read on the Nifty Bank "
        "alone, the close is below the average of the close over 200 days.",
        "Sells when the price falls 8% below the highest close since the purchase. The price paid "
        "counts as the first high, and this stop never goes down.",
        "Sells when the price falls 3 times the average daily range (ATR over 14 days before the "
        "purchase) below the highest close since the purchase.",
        "Of these stops the higher price counts.",
        "Sells at the earliest 5 days after the purchase, except at a stop. A reason to sell must "
        "be true on that day or later: one that comes and goes before it, such as a crossing, "
        "sells nothing.",
        "Each purchase takes ₹50,000, in whole shares.",
    ):  # fmt: skip
        assert said in text, text


def test_older_strategies_keep_their_fingerprint() -> None:
    """Tries are counted under it, so a new field may not change what has none."""
    plain = spec.plain(rules_of())
    assert not {"only_when", "market_index"} & plain.keys()
    assert plain["exit"] == {"when": "close < lag(close, 1)"}
    assert plain["size"] == {"weight_percent": "50"}


def test_the_look_back_counts_the_rules_on_the_index_and_the_ranges() -> None:
    assert look_back(rules_of()) == 1
    assert look_back(rules_of(only_when="close > sma(close, 200)")) == 199
    assert look_back(rules_of(exit={"when_market": "close < sma(close, 100)"})) == 99
    assert look_back(rules_of(exit={"trail_atr": 3})) == formula.needs("atr(14)")


# The loader


def test_the_index_that_is_named_is_loaded_and_one_without_prices_is_refused() -> None:
    fake = shares("ONE")
    fake.share("NIFTYBANK", start=DAYS[0], days=300, price=500, wiggle=1)
    strategy = rules_of(only_when="close > sma(close, 5)", market_index="NIFTYBANK")
    held = universe.load(context(fake), strategy, DAYS[100], DAYS[150])
    assert held.index_close[held.first] == pytest.approx(500, rel=0.1)
    with pytest.raises(CannotDo, match="only_when reads the NIFTY50"):
        universe.load(context(shares("ONE")), rules_of(only_when="close > sma(close, 5)"),
                      DAYS[100], DAYS[150])  # fmt: skip


def test_days_without_the_index_are_told() -> None:
    fake = shares("ONE")
    fake.share("NIFTY50", start=DAYS[0], days=300, price=500, wiggle=1)
    rows = [r for r in fake.bars("NIFTY50", DAYS[0]).rows if not DAYS[120] <= r.day <= DAYS[122]]
    fake.bars_of("NIFTY50", rows)
    strategy = rules_of(only_when="close > sma(close, 5)")
    held = universe.load(context(fake), strategy, DAYS[100], DAYS[150])
    assert any("NIFTY50 has no close on 3 days of the test" in n for n in held.notes), held.notes


# What people say every day can be said with the functions that are there


SAYABLE = {
    # Appel's lines: the 12-day less the 26-day average, and the 9-day average of that.
    "macd": "ema(close, 12) - ema(close, 26)",
    "signal": "ema(ema(close, 12) - ema(close, 26), 9)",
    # Bollinger's bands: the 20-day average and two standard deviations beside it.
    "lower band": "sma(close, 20) - 2 * stdev(close, 20)",
    "usual volume": "sma(volume, 20)",
    "gap in percent": "100 * (open / lag(close, 1) - 1)",
}


def test_everyday_figures_agree_with_the_known_indicators() -> None:
    """finance.indicators follows the published formulas; here the same figures come from a rule."""
    view = market(400)
    bars = view.frame(0)
    close, lines = bars["close"], indicators.macd(bars["close"])
    # Each average starts so early that its first days count for less than 1%.
    near = 0.05 * float(close.diff().abs().mean())
    assert give(SAYABLE["macd"], view)[0] == pytest.approx(lines["macd"].iloc[-1], abs=near)
    assert give(SAYABLE["signal"], view)[0] == pytest.approx(lines["signal"].iloc[-1], abs=near)
    band = indicators.bollinger(close)["lower"].iloc[-1]
    assert give(SAYABLE["lower band"], view)[0] == pytest.approx(band)
    assert give(SAYABLE["usual volume"], view)[0] == pytest.approx(bars["volume"].tail(20).mean())
    gap = 100 * (bars["open"].iloc[-1] / close.iloc[-2] - 1)
    assert give(SAYABLE["gap in percent"], view)[0] == pytest.approx(gap)


def test_bands_a_gap_and_higher_highs_by_hand() -> None:
    # The last three of 2, 4, 6, 8 are 6 on average, and spread by the root of 8/3.
    rising = view_of([2.0, 4.0, 6.0, 8.0])
    assert give("sma(close, 3) - 2 * stdev(close, 3)", rising)[0] == pytest.approx(
        6 - 2 * (8 / 3) ** 0.5
    )
    assert give("close > lag(close, 1) and lag(close, 1) > lag(close, 2)", rising)[0]
    gap = view_of([100.0, 103.0], open=[100.0, 102.0])
    assert give("100 * (open / lag(close, 1) - 1)", gap)[0] == pytest.approx(2.0)
    turns = view_of([5.0] * 4, high=[6.0, 7.0, 8.0, 9.0], low=[1.0, 2.0, 3.0, 4.0])
    assert give("highest(high, 2) > lag(highest(high, 2), 2) and "
                "lowest(low, 2) > lag(lowest(low, 2), 2)", turns)[0]  # fmt: skip


def test_flat_prices_never_reach_a_stop_that_follows() -> None:
    strategy = free_rules(enter="weekday() == 1", exit={"trail_percent": 1})
    tested = run(strategy, prices({"ONE": flat(100, 30)}), cash=CASH, bill=no_charges)
    assert len(tested.fills) == 1

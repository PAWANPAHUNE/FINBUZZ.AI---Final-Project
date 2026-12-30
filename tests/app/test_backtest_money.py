"""Splits, dividends, money that is not there yet, and fills that fail. By hand, to the paisa."""

from __future__ import annotations

import random
from decimal import Decimal as D
from itertools import pairwise
from statistics import fmean, stdev

import pytest

from finbuzz.quant.book import Book, as_fraction
from finbuzz.quant.engine import run
from finbuzz.quant.measures import index_returns, summary
from finbuzz.services.backtest.shown import _was_split

from .quant_help import (
    MONDAY,
    charges,
    flat,
    free_rules,
    no_charges,
    prices,
    rules_of,
    walk,
    with_split,
)
from .quant_peer import Peer, average, below, change
from .test_backtest_engine import FIVE

CASH = D(100_000)
STILL = (100, 101, 99.5, 100)
ONCE = {"enter": "weekday() == 1", "exit": {"after_days": 50}}


def counted(tested) -> list[tuple]:
    return [(f.order.symbol, f.order.side, f.quantity, f.price) for f in tested.fills]


def whys(tested) -> list[tuple]:
    return [(r.order.symbol, r.order.side, r.quantity, r.why) for r in tested.refused]


# Splits and dividends


def test_a_split_changes_the_shares_the_price_and_the_stop_on_its_day() -> None:
    # Bought at 1000 on Tuesday, 50 shares. On Thursday one share becomes two.
    rows = [(1000, 1010, 995, 1000)] * 3 + [(500, 505, 498, 500), (480, 481, 470, 474)]
    strategy = free_rules(enter="weekday() == 1", exit={"stop_percent": 5})
    tested = run(strategy, prices({"ONE": rows}, splits={"ONE": {3: 2}}), cash=CASH,
                 bill=no_charges)  # fmt: skip
    assert counted(tested) == [("ONE", "buy", 50, D(1000)), ("ONE", "sell", 100, D(475))]
    # The value does not move on the day of the split, not before and not after.
    assert tested.value == [CASH, CASH, CASH, CASH, D(97_500)]
    [trade] = tested.trades
    assert (trade.quantity, trade.opened.price, trade.gross) == (D(100), D(500), D(-2500))
    assert _was_split(tested)
    stops = [o.stop for o in tested.orders if o.kind == "stop"]
    assert stops == [D(950), D(950), D(475)]


def test_a_part_of_a_share_is_paid_out() -> None:
    # A bonus of one for two: 51 shares become 76 and a half. The half is worth 100.
    rows = [(300, 303, 298, 300)] * 3 + [(200, 202, 199, 200)] * 2
    strategy = free_rules(**ONCE, size={"weight_percent": 15.3})
    tested = run(strategy, prices({"ONE": rows}, splits={"ONE": {3: 1.5}}), cash=CASH,
                 bill=no_charges)  # fmt: skip
    [held] = tested.held
    assert (held.quantity, held.price, tested.received) == (76, D(200), D(100))
    assert set(tested.value) == {CASH}


def test_a_factor_of_four_thirds_loses_no_share() -> None:
    assert as_fraction(1.3333333333333333).denominator == 3
    book = Book(D(10_000))
    book.buy("ONE", 30, D(100), D(0), MONDAY)
    assert book.split("ONE", 1.3333333333333333, MONDAY) == 0
    assert (book.held["ONE"].quantity, book.held["ONE"].price) == (40, D(75))
    # Ten shares become one: 45 are four and a half.
    book.split("ONE", 1.125, MONDAY)
    assert book.held["ONE"].quantity == 45
    book.see("ONE", D(100), MONDAY)
    assert book.split("ONE", 0.1, MONDAY) == D(500) and book.held["ONE"].quantity == 4


def test_a_dividend_is_cash_for_the_shares_of_the_evening_before() -> None:
    rows = [STILL, STILL, STILL, (97, 98, 96, 97), STILL]
    held = {"ONE": {1: 9.0, 3: 3.0}}  # The first one falls on the day of the purchase itself.
    tested = run(free_rules(**ONCE), prices({"ONE": rows}, dividends=held), cash=CASH,
                 bill=no_charges)  # fmt: skip
    assert tested.received == D(1500)
    assert tested.value == [CASH, CASH, CASH, CASH, D(101_500)]


def test_an_order_for_a_share_that_is_split_on_its_day_lapses() -> None:
    rows = [(1000, 1010, 995, 1000), (500, 505, 498, 500), (500, 505, 498, 500)]
    tested = run(free_rules(**ONCE), prices({"ONE": rows}, splits={"ONE": {1: 2}}), cash=CASH,
                 bill=no_charges)  # fmt: skip
    assert tested.fills == [] and whys(tested) == [("ONE", "buy", 50, "split")]


# Money


def test_a_third_of_a_share_is_paid_to_the_exact_paisa() -> None:
    book = Book(D(1000))
    book.buy("ONE", 1, D("0.06"), D(0), MONDAY)
    # One share at 0.06 becomes four thirds at 0.045: a third of a share is 0.015, so 0.02.
    assert book.split("ONE", 1.3333333333333333, MONDAY) == D("0.02")
    assert book.held["ONE"].quantity == 1 and book.cash == D("999.96")


def test_money_of_a_sale_buys_again_from_the_next_trading_day() -> None:
    """All money is in ONE until Thursday's opening, and TWO is wanted from Wednesday on."""
    one = [(100, 102, 100, 101), STILL, (100, 100, 98, 99), STILL, STILL, STILL]
    two = [(50, 51, 49, 50)] * 6
    strategy = free_rules(
        universe={"symbols": ["ONE", "TWO"]}, size={"weight_percent": 100},
        enter="close > open or (weekday() >= 3 and price < 60)",
        exit={"when": "close < open"}, limits={"positions": 2, "most_in_one_percent": 100},
    )  # fmt: skip
    tested = run(strategy, prices({"ONE": one, "TWO": two}), cash=CASH, bill=no_charges)
    # Decided at 101, so 990 shares, for 99,000. 1,000 are left: 20 of TWO on Thursday.
    assert counted(tested)[:3] == [
        ("ONE", "buy", 990, D(100)), ("ONE", "sell", 990, D(100)), ("TWO", "buy", 20, D(50)),
    ]  # fmt: skip
    assert len(tested.fills) == 3  # TWO is held, so the money that came later stays.
    assert tested.cash == D(99_000)


def test_a_dearer_opening_buys_fewer_shares_and_never_on_credit() -> None:
    rows = [STILL, (100, 102, 100, 101), (110, 111, 109, 110), STILL]
    strategy = rules_of(size={"weight_percent": 100}, exit={"after_days": 9})
    bill = charges(strategy)
    tested = run(strategy, prices({"ONE": rows}), cash=CASH, bill=bill)
    [bought] = tested.fills
    spent = bought.quantity * bought.price + bought.bill.total
    one_more = (bought.quantity + 1) * bought.price
    assert spent <= CASH < one_more + bill("buy", bought.price, bought.quantity + 1, MONDAY).total
    assert tested.cash == CASH - spent >= 0
    [refused] = tested.refused
    assert refused.why == "no_money"
    assert refused.quantity + bought.quantity == refused.order.quantity


def test_the_risk_is_what_the_stop_loses_with_charges_and_slippage() -> None:
    strategy = rules_of(size={"risk_percent": 1}, exit={"stop_percent": 8})
    bill = charges(strategy)
    tested = run(strategy, prices({"ONE": [STILL, (100, 102, 100, 101), STILL]}), cash=CASH,
                 bill=bill)  # fmt: skip
    [order] = [o for o in tested.orders if o.side == "buy"]
    # 101 and 0.05% are 101.06, eight percent lower 92.97, and 0.05% less is 92.92.
    price, leave = D("101.06"), D("92.92")

    def lost(shares: int) -> D:
        paid = bill("buy", price, shares, MONDAY).total + bill("sell", leave, shares, MONDAY).total
        return shares * (price - leave) + paid

    assert lost(order.quantity) <= 1000 < lost(order.quantity + 1)


def test_calm_shares_get_more_than_wild_ones() -> None:
    calm = [(100, 101, 99, 100 + n % 2) for n in range(30)]
    wild = [(100, 105, 95, 100 + 4 * (n % 2)) for n in range(30)]
    strategy = free_rules(
        universe={"symbols": ["CALM", "WILD"]}, enter="price > 1", exit={"after_days": 90},
        size={"volatility_target_percent": 3}, limits={"positions": 2, "most_in_one_percent": 60},
    )  # fmt: skip
    tested = run(strategy, prices({"CALM": calm, "WILD": wild}, first=25), cash=CASH,
                 bill=no_charges)  # fmt: skip
    worth = {f.order.symbol: f.quantity * f.price / CASH for f in tested.fills}
    # 3% / 16.0% and 3% / 63.8%, from twenty changes of 1% and of 4%.
    assert worth["CALM"] == pytest.approx(D("0.187"), abs=D("0.004"))
    assert worth["WILD"] == pytest.approx(D("0.047"), abs=D("0.003"))


# Places


def test_the_best_places_are_filled_first_and_the_rest_is_counted() -> None:
    names = {"AAA": 3.0, "BBB": 5.0, "CCC": 5.0, "DDD": 1.0}
    rows = {s: [STILL, (100, 100 + up, 99, 100 + up), *flat(100, 2)] for s, up in names.items()}
    strategy = free_rules(
        universe={"symbols": sorted(names)}, rank_by="change(close, 1)",
        size={"weight_percent": 10}, exit={"after_days": 9},
        limits={"positions": 3, "most_in_one_percent": 100},
    )  # fmt: skip
    tested = run(strategy, prices(rows, first=1), cash=CASH, bill=no_charges)
    assert [f.order.symbol for f in tested.fills] == ["BBB", "CCC", "AAA"]
    assert [(p.symbol, p.why) for p in tested.passed] == [("DDD", "no_place")]


def test_a_share_dearer_than_the_size_is_not_called_a_lack_of_money() -> None:
    dear = [(60_000, 60_100, 59_900, 60_000)] * 3
    strategy = free_rules(enter="price > 0", size={"weight_percent": 5})
    tested = run(strategy, prices({"ONE": dear}), cash=CASH * 10, bill=no_charges)
    assert {p.why for p in tested.passed} == {"too_dear"} and tested.orders == []


def test_purchases_are_chosen_once_a_week_and_sales_every_day() -> None:
    strategy = free_rules(enter="price > 1", exit={"after_days": 2}, rebalance="week")
    tested = run(strategy, prices({"ONE": [STILL] * 12}), cash=CASH, bill=no_charges)
    # Chosen on the two later Mondays, the 9th. The first evening has no day before it.
    assert [(f.day.day, f.order.side) for f in tested.fills] == [
        (3, "buy"), (5, "sell"), (10, "buy"), (12, "sell"), (17, "buy"),
    ]  # fmt: skip


# A second calculation


NAMES = [f"S{n}" for n in range(8)]
INDEX = walk(77, 260, price=20_000, move=0.8)


def eventful(seed: int) -> dict:
    """Eight shares with splits, dividends, halts, a late listing and changing members."""
    chance = random.Random(seed)
    real, splits, dividends = {}, {}, {}
    for n, name in enumerate(NAMES):
        rows = walk(seed * 100 + n, 260, price=chance.choice([12, 100, 900, 2500]),
                    drift=chance.choice([-0.05, 0.05, 0.12]))  # fmt: skip
        if n < 3:
            day, by = chance.randint(120, 240), (2, 1.5, 4 / 3)[n]
            rows, splits[name] = with_split(rows, day, by), {day: by}
        if n in (1, 4):
            dividends[name] = {chance.randint(110, 250): round(rows[150][3] * 0.02, 2)}
        if n in (3, 4):
            rows[chance.randint(110, 200) :][:6] = []
            rows += [None] * (260 - len(rows))
        real[name] = [None] * 130 + rows[130:] if n == 5 else rows
    members = {"S6": (140, 210), "S7": (0, 170)}
    return {"splits": splits, "dividends": dividends, "members": members, "first": 100} | {
        "real": real
    }


STRATEGIES = {
    "trend": (
        {"enter": "close > sma(close, 50)", "exit": {"when": "close < sma(close, 50)"},
         "rank_by": "change(close, 60)", "size": {"weight_percent": 30}, "rebalance": "week"},
        {"enter": lambda own: len(own) >= 50 and below(average(own, 50), own[-1][3]),
         "when": lambda own: len(own) >= 50 and below(own[-1][3], average(own, 50)),
         "rank": lambda own: change(own, 60)},
    ),
    "risk": (
        {"enter": "change(close, 5) < -2", "size": {"risk_percent": 1}, "rebalance": "day",
         "exit": {"stop_percent": 4, "target_percent": 6, "after_days": 12}},
        {"enter": lambda own: len(own) > 5 and below(change(own, 5), -2)},
    ),
    "calm": (
        {"enter": "change(close, 20) > 0", "exit": {"stop_atr": 2, "when": "change(close, 40) < 0"},
         "size": {"volatility_target_percent": 6}, "rebalance": "month"},
        {"enter": lambda own: len(own) > 20 and below(0, change(own, 20)),
         "when": lambda own: len(own) > 40 and below(change(own, 40), 0)},
    ),
    "both": (
        {"enter": "change(close, 3) > 0", "rank_by": "change(close, 10)", "rebalance": "week",
         "exit": {"stop_atr": 1.5, "stop_percent": 5, "target_percent": 5},
         "size": {"risk_percent": 2}},
        {"enter": lambda own: len(own) > 3 and below(0, change(own, 3)),
         "rank": lambda own: change(own, 10)},
    ),
    "following": (
        {"enter": "change(close, 5) > 1", "rank_by": "change(close, 20)", "rebalance": "week",
         "exit": {"trail_percent": 7, "trail_atr": 3, "stop_percent": 5},
         "size": {"risk_percent": 1}},
        {"enter": lambda own: len(own) > 5 and below(1, change(own, 5)),
         "rank": lambda own: change(own, 20)},
    ),
    "a sum, held for a time": (
        {"enter": "change(close, 3) > 0", "size": {"amount": 150_000}, "rebalance": "day",
         "exit": {"when": "change(close, 1) < 0", "target_percent": 2, "stop_percent": 6,
                  "at_least_days": 4}},
        {"enter": lambda own: len(own) > 3 and below(0, change(own, 3)),
         "when": lambda own: len(own) > 1 and below(change(own, 1), 0)},
    ),
    "by the index": (
        {"enter": "change(close, 3) > 0", "only_when": "close > sma(close, 10)",
         "exit": {"when_market": "close < sma(close, 20)", "trail_percent": 10},
         "size": {"weight_percent": 20}, "rebalance": "day"},
        {"enter": lambda own: len(own) > 3 and below(0, change(own, 3)),
         "good": lambda n: below(average(INDEX[: n + 1], 10), INDEX[n][3]),
         "bad": lambda n: below(INDEX[n][3], average(INDEX[: n + 1], 20))},
    ),
}  # fmt: skip


@pytest.mark.parametrize("name", STRATEGIES)
@pytest.mark.parametrize("seed", [1, 5])
def test_a_second_calculation_gives_the_same_trades_and_rupees(name: str, seed: int) -> None:
    rules, own = STRATEGIES[name]
    strategy = rules_of(universe={"symbols": NAMES}, limits={"positions": 4,
                        "most_in_one_percent": 40}, **rules)  # fmt: skip
    market = eventful(seed)
    held = prices(market.pop("real"), **market, index=[row[3] for row in INDEX])
    bill = charges(strategy)
    tested = run(strategy, held, cash=CASH * 10, bill=bill)
    peer = Peer(strategy, eventful(seed)["real"], held.days, bill, CASH * 10, **own, **market).run()
    ours = [(f.day, f.order.symbol, f.order.side, f.quantity, f.price, f.bill.total)
            for f in tested.fills]  # fmt: skip
    assert ours == peer.fills and len(ours) > 15
    assert tested.value == peer.values


# Fills that fail


def test_a_locked_share_is_neither_bought_nor_sold() -> None:
    up, down = (110, 110, 110, 110), (95, 95, 95, 95)
    tested = run(free_rules(**ONCE), prices({"ONE": [STILL, up, up]}), cash=CASH, bill=no_charges)
    assert tested.fills == [] and whys(tested) == [("ONE", "buy", 500, "locked_upper")]
    strategy = free_rules(enter="weekday() == 1", exit={"stop_percent": 2})
    rows = [STILL, STILL, down, (90.25,) * 4, (85, 88, 84, 86)]
    tested = run(strategy, prices({"ONE": rows}), cash=CASH, bill=no_charges)
    # Two days at the lower band: the stop at 98 does not help, and the way out is at 85.
    assert whys(tested) == [("ONE", "sell", 500, "locked_lower")] * 2
    assert counted(tested)[-1] == ("ONE", "sell", 500, D(85))


@pytest.mark.parametrize("factor", [3, 1.1, 7 / 3, 1.2, 10, 0.3])
def test_a_later_split_does_not_change_how_many_shares_a_day_can_fill(factor: float) -> None:
    """1% of 108,900 are 1,089 shares, also when the volume was corrected and turned back."""
    volumes = [108_900, 70_100, 33_300, 999_900, 123_400]
    rows = with_split([*((*STILL, v) for v in volumes), STILL, STILL], 6, factor)
    held = prices({"ONE": rows}, splits={"ONE": {6: factor}})
    assert [held.bar(n, "ONE").volume for n in range(1, 5)] == volumes[1:]


def test_a_held_share_without_a_price_on_the_last_day_is_named() -> None:
    rows = [STILL, STILL, STILL, None, None]
    tested = run(free_rules(**ONCE), prices({"ONE": rows}), cash=CASH, bill=no_charges)
    assert tested.value[-1] == CASH and tested.held and not _was_split(tested)
    [note] = tested.notes
    assert "ONE had no price on 06 Jun 2025, the last day, and is still held" in note
    assert "its price of 04 Jun 2025" in note


def test_a_thin_share_fills_a_part_and_the_rest_lapses() -> None:
    rows = [STILL, (*STILL, 4000), STILL, (100, 100, 97, 97, 1000), (*STILL, 900), STILL]
    strategy = free_rules(enter="weekday() == 1", exit={"when": "close < open"})
    tested = run(strategy, prices({"ONE": rows}), cash=CASH, bill=no_charges)
    # 5% of 4,000 are 200. The sale is asked for once, and 5% of 900 are 45.
    assert counted(tested) == [("ONE", "buy", 200, D(100)), ("ONE", "sell", 45, D(100))]
    assert whys(tested) == [("ONE", "buy", 300, "thin"), ("ONE", "sell", 155, "thin")]
    assert tested.held[0].quantity == 155 and tested.trades[0].quantity == 45


def test_a_halted_share_keeps_its_last_price_and_is_named() -> None:
    rows = [STILL, STILL, (100, 100, 97, 98), *[None] * 12]
    strategy = free_rules(enter="weekday() == 1", exit={"after_days": 1})
    tested = run(strategy, prices({"ONE": rows[:2] + rows[3:]}), cash=CASH, bill=no_charges)
    [note] = tested.notes
    assert "ONE had no price after 03 Jun 2025 for 12 trading days" in note
    assert whys(tested) == [("ONE", "sell", 500, "no_bar")]
    tested = run(free_rules(**ONCE), prices({"ONE": rows}), cash=CASH, bill=no_charges)
    assert tested.value[-1] == D(99_000) and tested.refused == []


def test_a_share_that_left_the_index_is_kept_and_not_bought_again() -> None:
    strategy = free_rules(enter="price > 1", exit={"after_days": 4})
    held = prices({"ONE": [STILL] * 12}, members={"ONE": (0, 2)})
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert [f.order.side for f in tested.fills] == ["buy", "sell"]


# It adds up


def test_every_rupee_is_accounted_for() -> None:
    """The end is the beginning, the finished trades, what is held, and what was received."""
    for seed in range(6):
        names = ["AAA", "BBB", "CCC"]
        rows = {s: walk(seed * 10 + n, 120, price=400) for n, s in enumerate(names)}
        rows["BBB"] = with_split(rows["BBB"], 40, 2)
        rows["CCC"] = with_split(rows["CCC"], 70, 1.5)
        rows["AAA"][50:54] = [None] * 4
        strategy = rules_of(
            universe={"symbols": names}, size={"weight_percent": 45},
            exit={"when": "close < lag(close, 1)", "stop_percent": 2, "target_percent": 3,
                  "trail_percent": 2.5},
            limits={"positions": 2, "most_in_one_percent": 60},
        )  # fmt: skip
        held = prices(rows, splits={"BBB": {40: 2}, "CCC": {70: 1.5}},
                      dividends={"AAA": {30: 4.0, 90: 2.5}, "BBB": {60: 1.0}})  # fmt: skip
        tested = run(strategy, held, cash=CASH, bill=charges(strategy))
        assert len(tested.trades) > 20
        open_ = sum((p.quantity * p.last for p in tested.held), D(0))
        assert tested.value[-1] == tested.cash + open_
        bought = sum((f.quantity * f.price for f in tested.fills if f.order.side == "buy"), D(0))
        sold = sum((f.quantity * f.price for f in tested.fills if f.order.side == "sell"), D(0))
        assert tested.cash == CASH - bought + sold - tested.costs + tested.received
        assert min(tested.value) > 0 and tested.cash >= 0


# A rule without any knowledge


def test_a_coin_toss_ends_near_minus_its_costs() -> None:
    """200 shares that move by pure chance, bought on two days of the week and sold two days
    later. Nothing can be won there, so what is lost on average is what the orders cost."""
    toss = rules_of(enter="weekday() == 1 or weekday() == 4", exit={"after_days": 2},
                    size={"weight_percent": 90})  # fmt: skip
    bill, changes, paid = charges(toss), [], []
    for seed in range(200):
        held = prices({"ONE": walk(seed, 45)})
        done = run(toss, held, cash=CASH, bill=bill)
        opened = {d: D(str(round(float(o), 2))) for d, o in zip(held.days, held.open[:, 0],
                                                                 strict=True)}  # fmt: skip
        slipped = sum(abs(f.price - opened[f.day]) * f.quantity for f in done.fills)
        changes.append(float(done.value[-1] / CASH - 1))
        paid.append(float((done.costs + slipped) / CASH))
    unsure = stdev(changes) / len(changes) ** 0.5
    assert fmean(paid) > 5 * unsure  # Otherwise this test could not see the costs.
    assert abs(fmean(changes) + fmean(paid)) < 2 * unsure


# What the figures of a test mean


def test_every_measure_of_a_small_test_by_hand() -> None:
    """The five days of test_backtest_engine, whose values are known to the paisa."""
    rules = rules_of()
    held = prices({"ONE": FIVE}, first=1, index=[99, 100, 101, 102, 101, 103])
    done = run(rules, held, cash=CASH, bill=charges(rules))
    s = summary(done, index_returns(held, done.days))
    value = [100_000, 100_846.11, 101_824.11, 100_357.11, 99_739.66]
    daily = [b / a - 1 for a, b in pairwise(value)]
    assert (s["final"], s["costs"], s["orders"], s["refused"]) == (99_739.66, 162.54, 2, 0)
    assert s["change"] == pytest.approx(-0.0026034) and s["yearly"] is None  # Not a year.
    assert s["worst_fall"] == pytest.approx(99_739.66 / 101_824.11 - 1)
    assert (s["worst_fall_days"], s["worst_fall_over"]) == (2, None)
    assert (s["worst_fall_from"], s["worst_fall_low"]) == ("2025-06-05", "2025-06-09")
    assert s["sharpe_day"] == pytest.approx(fmean(daily) / stdev(daily))
    assert s["sharpe"] == pytest.approx(s["sharpe_day"] * 252**0.5)
    assert s["volatility"] == pytest.approx(stdev(daily) * 252**0.5)
    below = (sum(min(d, 0) ** 2 for d in daily) / 4) ** 0.5
    assert s["sortino"] == pytest.approx(fmean(daily) / below * 252**0.5)
    assert (s["trades"], s["winning"], s["average_win"], s["average_loss"]) == (1, 0, None, -260.34)
    assert s["turnover"] == pytest.approx(489 * 103 / fmean(value) / (4 / 252))
    assert s["index_change"] == pytest.approx(0.03)
    assert s["index_worst_fall"] == pytest.approx(101 / 102 - 1)


def test_a_purchase_that_was_sold_in_parts_is_one_trade() -> None:
    day = (100, 101, 99, 100, 1_000_000)
    thin = (100, 101, 99, 100, 6_000)  # 5% of it are 300 shares.
    rows = [day, day, day, thin, thin, day]
    rules = free_rules(enter="weekday() == 1", exit={"when": "weekday() >= 3"})
    done = run(rules, prices({"ONE": rows}), cash=CASH, bill=no_charges)
    assert [f.quantity for f in done.fills] == [500, 300, 200] and done.held == []
    s = summary(done)
    assert (len(done.trades), s["trades"], s["winning"], s["average_win"]) == (2, 1, 0, None)
    assert s["sharpe_day"] is None and s["volatility"] == 0 and s["worst_fall"] == 0

"""Walk-forward, worse conditions, kinds of market and one word at the end, on made-up prices."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.quant import engine, spec
from finbuzz.quant.robust import (
    Bench,
    average_share,
    beyond,
    day_ratio,
    doubled,
    luck,
    numbers,
    ratio,
    regimes,
    stress,
    walk,
)
from finbuzz.quant.robust.numbers import dials
from finbuzz.quant.robust.verdict import Parts, judge
from finbuzz.services.kit import CannotDo

from .quant_help import charges, free_rules, no_charges, prices, rules_of
from .quant_help import walk as path

CASH = D(1_000_000)
AVERAGE = rules_of(
    id="average", title="Average", params={"slow": 20}, enter="close > sma(close, slow)",
    exit={"when": "close < sma(close, slow)"},
)  # fmt: skip


def bench(rules: spec.Strategy = AVERAGE, days: int = 300, seed: int = 1, **more) -> Bench:
    held = prices({"ONE": path(seed, days, drift=0.05), "TWO": path(seed + 1, days)}, **more)
    return Bench(rules, held, charges(rules), cash=CASH)


# Runs


def test_a_shorter_run_is_the_beginning_of_a_longer_one() -> None:
    """The walk learns from the beginning of one long run. That is only right because of this."""
    held = bench(spec.build(spec.plain(AVERAGE) | {"universe": {"index": "NIFTY50"}}))
    whole = held.run()
    for n in (60, 143, 211):
        short = held.run(end=held.days[n])
        assert short.returns == pytest.approx(whole.returns[: n + 1], abs=1e-15)


def test_the_same_run_is_done_once() -> None:
    done: list[int] = []
    held = bench()
    held._on_run = lambda: done.append(1)
    held.run(), held.run(AVERAGE), held.run(start=held.days[0], end=held.days[-1])
    assert len(done) == 1
    held.run(bill=no_charges), held.run(start=held.days[5])
    assert len(done) == 3


def test_the_average_share_counts_members_and_dividends() -> None:
    held = prices(
        {"ONE": [(100, 101, 99, 100), (100, 111, 99, 110), (110, 111, 98, 99)],
         "TWO": [(50, 51, 49, 50), None, (50, 56, 49, 55)],
         "OUT": [(10, 11, 9, 10), (10, 31, 9, 30), (30, 31, 29, 30)]},
        dividends={"ONE": {2: 11}}, members={"OUT": (1, 9)},
    )  # fmt: skip
    # Day 1: ONE +10%, TWO did not trade: 0%. OUT was no member the evening before.
    # Day 2: ONE 99 + 11 against 110: 0%. TWO +10%. OUT 0%.
    assert average_share(held) == pytest.approx([0, 0.05, 0.1 / 3])


def test_a_split_does_not_move_the_average_share() -> None:
    held = prices({"ONE": [(100, 101, 99, 100), (50, 51, 49, 50), (50, 51, 49, 50)]},
                  splits={"ONE": {1: 2}}, dividends={"ONE": {1: 1}})  # fmt: skip
    assert average_share(held) == pytest.approx([0, 0.02, 0])


# Numbers


def test_every_number_of_the_rules_gets_a_name_and_the_rules_stay() -> None:
    rules = rules_of(
        enter="close > sma(close, 50) * 1.02 and rsi(close, 14) < 30 and weekday() == 3",
        exit={"when": "close < sma(close, 50) or change(close, 5) < -8", "stop_percent": 7,
              "after_days": 40},
        rank_by="rank(change(close, 120)) + 0",
    )  # fmt: skip
    held = dials(rules)
    assert {d.name: (d.value, d.role) for d in held.held} == {
        "sma_days": (50, "days"), "factor": (1.02, "factor"), "rsi_days": (14, "days"),
        "level": (30, "level"), "change_days": (120, "days"), "level_2": (8, "level"),
        "change_days_2": (5, "days"), "stop_percent": (7, "level"), "after_days": (40, "days"),
    }  # fmt: skip
    assert "weekday() == 3" in held.strategy.enter and "-level_2" in held.strategy.exit.when


def test_rules_with_named_numbers_do_the_very_same() -> None:
    rules = rules_of(
        enter="close > sma(close, 9) * 0.99 and rsi(close, 14) < 65",
        exit={"when": "close < sma(close, 9) * 0.97", "after_days": 8},
        rank_by="change(close, 5) * 1.5",
    )  # fmt: skip
    held = dials(rules).strategy
    one, two = bench(rules).run(), bench(held).run()
    assert held != rules and list(one.returns) == list(two.returns) and one.trades > 5


def test_named_numbers_stay_and_one_that_must_fit_exactly_is_no_choice() -> None:
    rules = rules_of(params={"slow": 20, "day": 2}, enter="close > sma(close, slow) and "
                     "weekday() == day")  # fmt: skip
    held = dials(rules)
    assert held.strategy == rules and [d.name for d in held.held] == ["slow"]


@pytest.mark.parametrize(
    "value, role, moves",
    [(200, "days", [160, 180, 220, 240]), (5, "days", [4, 6]), (14, "days", [11, 13, 15, 17]),
     (2.5, "level", [2.0, 2.25, 2.75, 3.0]), (0.97, "factor", [0.964, 0.967, 0.973, 0.976]),
     (30, "level", [24, 27, 33, 36])],
)  # fmt: skip
def test_how_far_a_number_moves(value: float, role: str, moves: list[float]) -> None:
    dial = numbers.Dial("n", "n", value, role)
    assert sorted({numbers.moved(dial, p) for p in (-20, -10, 10, 20)}) == pytest.approx(moves)


def test_each_number_is_nudged_alone_and_the_impossible_is_left_out() -> None:
    rules = rules_of(params={"few": 2, "slow": 20}, enter="stdev(close, few) > 0 * close and "
                     "close > sma(close, slow)", exit={"stop_percent": 8})  # fmt: skip
    made = stress.nudges(dials(rules))
    seen = {(n.dial.name, n.value) for n in made}
    # A spread of one day does not exist.
    assert seen == {("few", 3), *(("slow", v) for v in (16, 18, 22, 24)),
                    *(("stop_percent", v) for v in (6, 7, 9, 10))}  # fmt: skip
    for nudge in made:
        before, after = spec.plain(rules), spec.plain(nudge.strategy)
        assert sum(before[k] != after[k] for k in before) == 1


# Walking forward


def test_a_walk_chooses_on_the_days_before_and_never_on_those_it_measures() -> None:
    """The planted cheat: a share that is best bought on rises first, and on falls in the fold.
    Whoever looks at the fold chooses falls. The walk must not."""
    rng = np.random.default_rng(4)
    moves = np.empty(360)
    for n in range(360):
        # First a rise follows a rise. From day 120 on a rise follows a fall.
        sign = np.sign(moves[n - 1]) if n else 1
        moves[n] = (sign if n < 120 else -sign) * abs(rng.normal(0.6, 0.2)) * rng.choice(
            [1, 1, 1, -1])  # fmt: skip
    close = 100 * np.cumprod(1 + moves / 100)
    rows = [(a, max(a, b) * 1.001, min(a, b) * 0.999, b)
            for a, b in zip(np.r_[100, close[:-1]], close, strict=True)]  # fmt: skip
    rules = free_rules(params={"way": 1}, enter="change(close, 1) * way > 0",
                       exit={"after_days": 1}, size={"weight_percent": 90})  # fmt: skip
    held = prices({"ONE": rows}, step="0.01")
    found = walk.walk_forward(rules, held, no_charges, cash=CASH, folds=5,
                              tune={"way": [1.0, -1.0]})  # fmt: skip
    at = {f.rows[0]: f.params["way"] for f in found.folds}
    assert at[120] == 1 and found.folds[-1].params["way"] == -1  # It learns, but only afterwards.
    whole = {t.strategy.params["way"]: t.ran.returns for t in found.tried}
    assert day_ratio(whole[-1][120:180]) > day_ratio(whole[1][120:180])  # What a cheat would take.


def test_a_fold_is_a_run_of_its_own_on_the_chosen_numbers() -> None:
    held = bench(days=330)
    found = walk.walk_forward(AVERAGE, held.prices, held.bill, cash=CASH, bench=held)
    assert [f.rows for f in found.folds] == [(n, n + 55) for n in range(55, 330, 55)]
    assert len(found.tried) == 3 and found.tried[0].strategy == AVERAGE
    assert found.rows == (55, 330) and len(found.returns) == 275
    for fold in found.folds:
        rules = spec.with_params(AVERAGE, **fold.params)
        begin, end = fold.rows
        alone = engine.run(rules, held.prices, cash=CASH, bill=held.bill, start=held.days[begin],
                           end=held.days[end - 1])  # fmt: skip
        assert fold.change == pytest.approx(float(alone.value[-1] / CASH) - 1)
        assert fold.after == pytest.approx(ratio(found.returns[begin - 55 : end - 55]))
        before = [ratio(t.ran.returns[:begin]) or 0 for t in found.tried]
        assert max(before) == pytest.approx(fold.before or 0)
        assert fold.learned_to < fold.start


def test_too_many_combinations_are_refused_before_anything_runs() -> None:
    rules = rules_of(params={"a": 5, "b": 6}, enter="close > sma(close, a) and close > "
                     "sma(close, b)")  # fmt: skip
    many = {"a": [*range(5, 25)], "b": [*range(5, 21)]}
    with pytest.raises(CannotDo, match="320 combinations, and at most 300"):
        walk.walk_forward(rules, None, None, cash=CASH, tune=many)
    with pytest.raises(spec.BadStrategy, match="no such number"):
        walk.choices(rules, {"c": [1.0]})
    with pytest.raises(CannotDo, match="too few"):
        walk.cut(100)


def test_all_combinations_of_three_numbers_and_one_at_a_time_of_more() -> None:
    names = ("a", "b", "c", "d")
    for count, wanted in ((1, 3), (2, 9), (3, 27), (4, 9)):
        used = names[:count]
        rules = rules_of(params=dict.fromkeys(used, 20), enter=" and ".join(
            f"close > sma(close, {n})" for n in used))  # fmt: skip
        assert len(walk.choices(rules)) == wanted


# Worse conditions


def test_doubled_costs_are_twice_the_charges_and_twice_the_slippage() -> None:
    held = bench()
    plain_ = engine.run(AVERAGE, held.prices, cash=CASH, bill=held.bill)
    worse = doubled(AVERAGE)
    assert (worse.costs.slippage_bps, worse.costs.most_of_volume_percent) == (10, 5)
    first = plain_.fills[0]
    from finbuzz.quant.robust import twice

    bill = twice(held.bill)("buy", first.price, first.quantity, first.day)
    assert bill.total == 2 * first.bill.total
    assert stress.doubled_costs(held).change < held.run().change


def test_later_starts_are_about_a_month_apart_and_end_on_the_same_day() -> None:
    held = bench(days=600)
    made = stress.later_start(held)
    assert [held.days.index(m.start) for m in made] == [21 * n for n in range(1, 13)]
    assert {m.ran.days[-1] for m in made} == {held.days[-1]}
    alone = engine.run(AVERAGE, held.prices, cash=CASH, bill=held.bill, start=made[4].start)
    assert made[4].ran.change == pytest.approx(float(alone.value[-1] / CASH) - 1)
    assert len(stress.starts(held.days[:60])) == 12 and stress.starts(held.days[:20]) == []


# Kinds of market


def test_a_day_belongs_to_the_market_of_the_evening_before() -> None:
    """300 calm rising days, then a fall of 100 days, by hand."""
    close = np.r_[np.linspace(100, 160, 300), np.linspace(159, 100, 100)]
    returns = np.full(400, 0.001)
    returns[300:] = -0.002
    made = regimes.by_regime(returns, close)
    # 160 to 100 in 100 steps: the close falls under the average of 200 days on day k.
    k = next(n for n in range(300, 400) if close[n] < close[n - 199 : n + 1].mean())
    assert made["fall"].days == 400 - (k + 1)
    assert sum(m.days for m in made.values()) == 400 - 200  # The first 200 belong to none.
    assert made["fall"].change == pytest.approx(0.998 ** (400 - k - 1) - 1)


def test_calm_and_wild_are_told_by_the_middle_spread() -> None:
    chance = np.random.default_rng(1)
    calm, wild = chance.normal(0.002, 0.002, 400), chance.normal(0.004, 0.02, 200)
    close = 100 * np.cumprod(1 + np.r_[calm, wild])
    average, rest = np.full(300, 0.001), np.r_[np.full(100, 0.0), np.full(200, 0.001)]
    made = regimes.by_regime(np.full(300, 0.002), close, average, rest)
    assert made["calm rise"].days > 100 and made["wild rise"].days > 80
    assert made["wild rise"].ahead > made["calm rise"].ahead >= 0
    assert made["calm rise"].average == pytest.approx(1.001 ** made["calm rise"].days - 1)
    without = regimes.by_regime(np.full(300, 0.002), np.full(300, np.nan))
    assert all(m.days == 0 and m.ahead is None for m in without.values())


# From the rules to the word


NAMES = [f"S{n}" for n in range(8)]


def planted(seed: int, edge: float, days: int = 1000) -> dict:
    """Shares by chance. After a day on which a lot is traded a share drifts for ten days, by
    `edge` percent a day."""
    rng, made = np.random.default_rng(seed), {}
    for name in NAMES:
        rows, close, left = [], 100.0, 0
        for _ in range(days):
            busy = rng.random() < 0.03
            open_ = round(close * (1 + rng.normal(0, 0.2) / 100), 2)
            drift = edge if left > 0 else 0.0
            close = max(round(open_ * (1 + rng.normal(drift, 1.0) / 100), 2), 1.0)
            left = 10 if busy else left - 1
            volume = float(rng.integers(900_000, 1_100_000)) * (6 if busy else 1)
            rows.append((open_, max(open_, close) + 0.1, min(open_, close) - 0.1, close, volume))
        made[name] = rows
    return made


BUSY = rules_of(
    id="busy", title="Busy", universe={"symbols": NAMES}, params={"times": 3, "hold": 20},
    enter="volume_ratio(hold) > times", exit={"after_days": 10}, size={"weight_percent": 25},
    limits={"positions": 4, "most_in_one_percent": 25},
)  # fmt: skip


def word(rules: spec.Strategy, real: dict, tried: int = 0, first: int = 30) -> tuple:
    held = prices(real, first=first)
    room = Bench(rules, held, charges(rules), cash=CASH)
    base, average = room.run(), average_share(held)
    walked = walk.walk_forward(rules, held, room.bill, cash=CASH, bench=room)
    moves = stress.nudged(room, dials(rules))
    lines = [t.ran.returns for t in walked.tried] + [m.ran.returns for m in moves]
    ratios = [*[0.02 * (-1) ** n for n in range(tried)], *(day_ratio(line) for line in lines)]
    found = luck.measure(base.returns, luck.Tries(tuple(ratios), len(ratios)), average=average)
    costly = stress.doubled_costs(room)
    begin, end = walked.rows

    def ahead(line, over) -> float:
        return float(beyond(line, over).returns.sum())

    parts = Parts(
        trades=base.trades, years=(held.days[-1] - held.days[first]).days / 365,
        change=base.change, yearly=(1 + base.change) ** (252 / len(base.days)) - 1,
        chance=found.chance, doubled=(costly.change, ahead(costly.returns, average)),
        nudged=[(m.ran.change, (1 + m.ran.change) ** (252 / len(base.days)) - 1) for m in moves],
        later=[r.ran.change for r in stress.later_start(room)],
        walked=(walked.change, ahead(walked.returns, average[begin:end]), walked.after,
                walked.before),
        regimes=[0.1, 0.1, 0.1],
    )  # fmt: skip
    return judge(parts), parts


def test_a_planted_edge_holds() -> None:
    found, parts = word(BUSY, planted(1, 0.4))
    assert found.mark == "holds", (found.reasons, parts)


def test_the_same_edge_with_few_trades_is_not_enough() -> None:
    found, parts = word(BUSY, {"S0": planted(1, 0.4)["S0"]})
    assert 10 < parts.trades < 30 and parts.change > 0 and found.mark == "not_enough"


def test_the_same_rules_without_the_edge_do_not_hold() -> None:
    marks = [word(BUSY, planted(seed, 0.0))[0].mark for seed in (2, 3, 4)]
    assert "holds" not in marks and marks.count("chance") >= 2


def test_the_best_of_many_coin_toss_rules_is_chance() -> None:
    """Rules of all kinds on prices that go nowhere by chance. The best one is picked."""
    real = {name: path(40 + n, 700, move=1.2) for n, name in enumerate(NAMES)}
    held, tossed = prices(real, first=60), []
    for days in (3, 5, 8, 13, 21, 34):
        for enter in ("close > sma(close, n)", "close < sma(close, n)", "rsi(close, n) < 40",
                      "change(close, n) > 0"):  # fmt: skip
            rules = free_rules(
                id="toss", universe={"symbols": NAMES}, params={"n": days}, enter=enter,
                exit={"after_days": 5}, size={"weight_percent": 25},
                limits={"positions": 4, "most_in_one_percent": 25},
            )  # fmt: skip
            tossed.append(Bench(rules, held, no_charges, cash=CASH).run().returns)
    ratios = [day_ratio(line) for line in tossed]
    best = tossed[int(np.argmax(ratios))]
    found = luck.measure(best, luck.Tries(tuple(ratios), 24), average=average_share(held))
    assert found.chance > 0.2 and found.tries == 24


def test_dates_are_real_days() -> None:
    assert isinstance(bench().days[0], date)

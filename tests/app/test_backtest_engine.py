"""The engine against results that were worked out by hand before it was written."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.data.adjust import adjust
from finbuzz.data.contracts import Bar, DataGap
from finbuzz.quant import engine, formula, universe
from finbuzz.quant.cheats import same_when_cut
from finbuzz.quant.engine import run
from finbuzz.quant.spec import Exit, Universe, look_back
from finbuzz.services.kit import CannotDo

from .fake_data import FakeData, weekdays
from .quant_help import charges, context, flat, free_rules, no_charges, prices, rules_of, walk

CASH = D(100_000)
# The day before the test, and its five days.
FIVE = [
    (100, 101, 99, 100), (100, 103, 100, 102), (103, 106, 102, 105), (105, 108, 104, 107),
    (107, 107, 103, 104), (103, 105, 102, 104),
]  # fmt: skip


def told(tested) -> list[tuple]:
    return [(f.day.day, f.order.side, f.quantity, f.price) for f in tested.fills]


def whys(tested) -> list[tuple]:
    return [(r.order.symbol, r.order.first_day.day, r.quantity, r.why) for r in tested.refused]


# One purchase and one sale, to the paisa


def test_five_days_one_purchase_one_sale_to_the_paisa() -> None:
    strategy = rules_of()
    tested = run(strategy, prices({"ONE": FIVE}, first=1), cash=CASH, bill=charges(strategy))

    # The first day closes higher, so it buys on the second. Half of 1,00,000 at 102 and 0.05% are
    # 50,000 / 102.06 = 489 shares. 103 and 0.05% are 103.0515, on steps of 0.05 that is 103.10.
    # The fourth closes lower, so it sells on the fifth: 103 less 0.05% is 102.9485, so 102.90.
    assert told(tested) == [(4, "buy", 489, D("103.10")), (9, "sell", 489, D("102.90"))]
    bought, sold = tested.fills
    # 20 + 50 + 1.50 + 0.05 + 7.56 + 3.88 and 20 + 50 + 1.49 + 0.05 + 3.50 + 4.51.
    assert (bought.bill.total, sold.bill.total) == (D("82.99"), D("79.55"))
    # 1,00,000 - 50,415.90 - 82.99 = 49,501.11, and 489 shares at each close.
    assert tested.value == [
        D(100_000), D("100846.11"), D("101824.11"), D("100357.11"), D("99739.66"),
    ]  # fmt: skip
    [trade] = tested.trades
    assert (trade.gross, trade.charges, trade.net) == (D("-97.80"), D("162.54"), D("-260.34"))
    assert tested.refused == [] and tested.costs == D("162.54")


# The six tests of experiments/e4_backtest, on this engine

E4 = [(100, 102, 100, 102), (103, 105, 103, 105), (104, 104, 101, 101), (100, 100, 99, 99),
      (98, 103, 98, 103)]  # fmt: skip
TEN = free_rules(enter="close > open", exit={"when": "close < open"}, size={"weight_percent": 10.5})


def a_thousandth(side, price, quantity, day):
    return engine.Bill({"Fee": price * quantity / 1000})


def test_a_signal_at_the_close_is_filled_at_the_next_opening() -> None:
    tested = run(TEN, prices({"ONE": E4}), cash=D(10_000), bill=no_charges)
    assert told(tested) == [(3, "buy", 10, D(103)), (5, "sell", 10, D(100))]


def test_the_account_by_hand_with_a_fee() -> None:
    tested = run(TEN, prices({"ONE": E4}), cash=D(10_000), bill=a_thousandth)
    after = D(10_000) - 1030 - D("1.03")
    assert tested.value == [
        D(10_000), after + 1050, after + 1010, after + 1000 - 1, after + 1000 - 1,
    ]  # fmt: skip


def test_other_prices_later_never_change_what_was_before() -> None:
    rows, cut = walk(7, 60), 30
    other = rows[:cut] + [(r[0] * 3, r[1] * 4, r[2] * 0.1, r[3] * 0.2, r[4]) for r in rows[cut:]]
    one = run(rules_of(), prices({"ONE": rows}), cash=CASH, bill=charges(rules_of()))
    two = run(rules_of(), prices({"ONE": other}), cash=CASH, bill=charges(rules_of()))
    assert one.value[:cut] == two.value[:cut] and one.value != two.value
    assert [f for f in one.fills if f.day < one.days[cut]] == [
        f for f in two.fills if f.day < one.days[cut]
    ]


def test_nothing_happens_without_a_signal() -> None:
    tested = run(rules_of(), prices({"ONE": flat(100, 20)}), cash=CASH, bill=charges(rules_of()))
    assert tested.fills == [] and tested.orders == [] and set(tested.value) == {CASH}


def test_the_result_is_the_sum_of_what_each_day_did() -> None:
    """Counted another way: the shares held over night times the jump to the opening, those held in
    the day times the way to the close, less the charges."""
    for seed in range(20):
        rows = walk(seed, 80)
        strategy = rules_of(size={"weight_percent": 40})
        tested = run(strategy, prices({"ONE": rows}), cash=CASH, bill=charges(strategy))
        moved = {f.day: f.quantity * (1 if f.order.side == "buy" else -1) for f in tested.fills}
        fee = {f.day: f.bill.total + abs(f.price - D(str(rows[n][0]))) * f.quantity
               for n, d in enumerate(tested.days) for f in tested.fills if f.day == d}  # fmt: skip
        total, held = D(0), 0
        for n, day in enumerate(tested.days):
            open_, close = D(str(rows[n][0])), D(str(rows[n][3]))
            now = held + moved.get(day, 0)
            if n:
                total += held * (open_ - D(str(rows[n - 1][3])))
            total += now * (close - open_) - fee.get(day, D(0))
            held = now
        assert len(tested.fills) > 10 and tested.value[-1] - CASH == total


def test_a_period_that_is_not_there_is_refused() -> None:
    held = prices({"ONE": FIVE}, first=1)
    for start, end in ((date(2025, 6, 2), None), (date(2024, 1, 1), None),
                       (None, date(2025, 1, 1)), (date(2025, 6, 9), date(2025, 6, 4))):  # fmt: skip
        with pytest.raises(ValueError):
            run(rules_of(), held, cash=CASH, bill=no_charges, start=start, end=end)


# Stops, targets and the number of days


def held_from_the_second_day(rows: list, **more: object) -> tuple:
    """Bought at 100 on the second day, 500 shares. `rows` are the days after it."""
    strategy = free_rules(enter="weekday() == 1", **more)
    path = [(100, 101, 99.5, 100), (100, 101, 99.5, 100), *rows]
    tested = run(strategy, prices({"ONE": path}), cash=CASH, bill=no_charges)
    assert told(tested)[0] == (3, "buy", 500, D(100))
    return tested, told(tested)[1:]


def test_a_stop_sells_at_the_stop_and_after_a_gap_at_the_opening() -> None:
    _, sold = held_from_the_second_day([(99, 99, 94, 96)], exit={"stop_percent": 5})
    assert sold == [(4, "sell", 500, D(95))]
    _, sold = held_from_the_second_day([(93, 94, 92, 94)], exit={"stop_percent": 5})
    assert sold == [(4, "sell", 500, D(93))]
    tested, sold = held_from_the_second_day([(99, 99, 95.05, 96)], exit={"stop_percent": 5})
    # A stop that waits is no refusal.
    assert sold == [] and tested.refused == [] and len(tested.orders) == 2


def test_a_stop_counts_from_the_day_after_the_purchase() -> None:
    """The order goes in after the close, as in the practice account."""
    strategy = free_rules(enter="weekday() == 1", exit={"stop_percent": 5})
    path = [(100, 101, 99, 100), (100, 101, 90, 100), (100, 101, 99, 100)]
    assert len(run(strategy, prices({"ONE": path}), cash=CASH, bill=no_charges).fills) == 1


def test_a_target_sells_at_the_target_or_at_a_better_opening() -> None:
    _, sold = held_from_the_second_day([(104, 111, 103, 108)], exit={"target_percent": 10})
    assert sold == [(4, "sell", 500, D(110))]
    _, sold = held_from_the_second_day([(112, 113, 111, 112)], exit={"target_percent": 10})
    assert sold == [(4, "sell", 500, D(112))]


def test_when_one_day_reached_both_the_stop_counts_unless_the_opening_was_the_target() -> None:
    both = {"stop_percent": 5, "target_percent": 10}
    _, sold = held_from_the_second_day([(101, 112, 94, 100)], exit=both)
    assert sold == [(4, "sell", 500, D(95))]
    _, sold = held_from_the_second_day([(111, 112, 94, 100)], exit=both)
    assert sold == [(4, "sell", 500, D(111))]


def test_of_two_stops_the_higher_one_counts() -> None:
    # The range of each day is 1.5, so twice of it are 3: the stops are 97 and 95.
    path = [(100, 100.75, 99.25, 100)] * 100
    strategy = free_rules(enter="weekday() == 1", exit={"stop_percent": 5, "stop_atr": 2})
    held = prices({"ONE": [*path[:92], (99, 99.75, 94, 96), *path[:3]]}, first=90)
    assert held.days[90].isoweekday() == 1
    tested = run(strategy, held, cash=CASH, bill=no_charges)
    assert [(f.quantity, f.price) for f in tested.fills] == [(500, D(100)), (500, D(97))]
    assert [f.day for f in tested.fills] == list(tested.days[1:3])


def test_the_days_after_the_purchase_are_trading_days() -> None:
    quiet = [(100, 101, 99.5, 100)] * 12
    for days, sold_on in ((1, 4), (2, 5), (5, 10)):
        _, sold = held_from_the_second_day(quiet, exit={"after_days": days})
        assert sold[0] == (sold_on, "sell", 500, D(100))


# The loader


DAYS = weekdays(date(2024, 1, 1), 300)
RISING = free_rules(enter="close > sma(close, 50)", exit={"when": "close < sma(close, 50)"})


def shares(*names: str) -> FakeData:
    fake = FakeData(today=date(2026, 6, 30))
    for n, name in enumerate(names):
        fake.share(name, start=DAYS[0], days=300, price=200, wiggle=1.5, seed=n + 1)
    return fake


def listed(*names: str) -> object:
    return RISING.model_copy(update={"universe": Universe(symbols=list(names))})


def test_the_loader_gives_real_and_corrected_prices_with_enough_days_before() -> None:
    fake = shares("ONE", "TWO")
    fake.split("ONE", DAYS[150], 5)
    held = universe.load(context(fake), listed("ONE", "TWO"), DAYS[100], DAYS[250])
    assert held.days[held.first] == DAYS[100] and held.days[-1] == DAYS[250]
    assert held.panel.status == "PASS" and held.left_out == {}
    assert held.members[held.first :].all() and not held.members[: held.first].any()
    n, real = held.days.index(DAYS[149]), {r.day: r for r in fake.bars("ONE", DAYS[0]).rows}
    before = held.bar(n, "ONE")
    assert float(before.close) == pytest.approx(real[DAYS[149]].close * 5, abs=0.006)
    assert held.close[n, 0] * 5 == pytest.approx(held.price[n, 0])
    after = held.bar(n + 1, "ONE")
    assert float(after.last_close) == pytest.approx(float(before.close) / 5, abs=0.006)
    assert formula.short_of(held.view(held.first), look_back(RISING)) == []


def test_a_share_that_was_halted_gets_older_days() -> None:
    fake = shares("ONE")
    rows = [r for r in fake.bars("ONE", DAYS[0]).rows if not DAYS[110] <= r.day < DAYS[160]]
    fake.bars_of("ONE", rows)
    held = universe.load(context(fake), listed("ONE"), DAYS[170], DAYS[250])
    assert formula.short_of(held.view(held.first), look_back(RISING)) == []


def test_a_young_share_has_no_signal_and_a_renamed_one_its_new_name() -> None:
    fake = shares("ONE", "NEWNAME")
    fake.share("YOUNG", start=DAYS[120], days=180, price=100, trend=0.5)
    fake.renamed("OLDNAME", "NEWNAME")
    held = universe.load(context(fake), listed("ONE", "OLDNAME", "YOUNG"), DAYS[100], DAYS[250])
    assert held.symbols == ("NEWNAME", "ONE", "YOUNG") and held.panel.status == "PASS"
    done = run(RISING, held, cash=CASH, bill=no_charges)
    young = [s.day for s in done.signals if s.symbol == "YOUNG" and s.rule == "enter"]
    assert young[0] == DAYS[120 + 49]  # Its fiftieth day.


@pytest.mark.parametrize("fault, said", [
    ({"high": 1.0}, "its prices are wrong on"), ({"volume": 0}, "nobody trades it"),
])  # fmt: skip
def test_prices_that_cannot_be_right_leave_the_share_out_by_name(fault: dict, said: str) -> None:
    fake = shares("ONE", "TWO")
    rows = fake.bars("TWO", DAYS[0]).rows
    bad = [r.model_copy(update=fault) if "volume" in fault or n == 120 else r
           for n, r in enumerate(rows)]  # fmt: skip
    fake.bars_of("TWO", bad)
    held = universe.load(context(fake), listed("ONE", "TWO"), DAYS[100], DAYS[250])
    assert held.symbols == ("ONE",) and said in held.left_out["TWO"]
    with pytest.raises(CannotDo, match="no share is left to test"):
        universe.load(context(fake), listed("TWO"), DAYS[100], DAYS[250])


def test_prices_are_to_the_paisa_and_small_ones_to_four_digits() -> None:
    fake = shares("ONE")
    close = [1499.949951171875, 0.482345, 0.99999, 1.005]
    rows = [Bar(day=d, open=c, high=c, low=c, close=c, volume=100)
            for d, c in zip(DAYS, close * 75, strict=True)]  # fmt: skip
    fake.bars_of("ONE", rows)
    cells, _ = universe._together(np.array([[c, c, c, c, 100] for c in close]), np.array(close) / 3)
    assert cells[:, -1].tolist() == [1499.95, 0.4823, 1.0, 1.01]


def test_the_money_of_a_sale_comes_by_the_rule_of_its_day() -> None:
    held = universe.load(context(shares("ONE")), RISING, DAYS[100], DAYS[250])
    friday = next(d for d in held.days[held.first :] if d.weekday() == 4)
    assert held.rules.paid_on(friday).weekday() == 0
    assert held.rules.paid_on(held.days[-1]) == date.max  # Not known, so never usable.
    assert held.rules.bands == (2, 5, 10, 20)


def test_what_can_only_be_tested_later_is_refused_in_plain_words() -> None:
    fake = shares("ONE")
    with pytest.raises(CannotDo, match="no trading day in that time"):
        universe.load(context(fake), RISING, date(2024, 3, 2), date(2024, 3, 3))
    with pytest.raises(DataGap, match="NIFTY50"):
        members = RISING.model_copy(update={"universe": Universe(index="NIFTY50")})
        universe.load(context(fake), members, DAYS[100], DAYS[250])
    relative = free_rules(enter="above_index(20) > 0")
    with pytest.raises(CannotDo, match="a rule compares with NIFTY50"):
        universe.load(context(fake), relative, DAYS[100], DAYS[250])


def test_a_split_after_the_last_price_changes_the_shares_and_not_the_money() -> None:
    fake = shares("ONE", "TWO")
    fake.bars_of("TWO", [r for r in fake.bars("TWO", DAYS[0]).rows if r.day < DAYS[200]])
    fake.split("TWO", DAYS[205], 2)
    hold = listed("ONE", "TWO").model_copy(update={"enter": "price > 0", "exit": Exit(
        when="price < 0")})  # fmt: skip
    held = universe.load(context(fake), hold, DAYS[100], DAYS[250])
    assert [a.ex_day for a in held.actions["TWO"]] == [DAYS[205]]
    assert same_when_cut(hold, held) == []
    done = run(hold, held, cash=CASH, bill=no_charges)
    assert [p.symbol for p in done.held] == ["ONE"]  # The only place went to it.
    alone = hold.model_copy(update={"universe": Universe(symbols=["TWO"])})
    done = run(alone, universe.load(context(fake), alone, DAYS[100], DAYS[250]), cash=CASH,
               bill=no_charges)  # fmt: skip
    [two] = done.held
    assert two.quantity == 2 * done.fills[0].quantity and len(set(done.value[-50:])) == 1
    assert "TWO had no price after" in done.notes[0]


def test_a_share_without_one_usable_day_is_left_out_by_name() -> None:
    fake = shares("ONE", "TWO")
    sunday = date(2024, 9, 1)
    fake.bars_of("TWO", [fake.bars("TWO", DAYS[0]).rows[0].model_copy(update={"day": sunday})])
    held = universe.load(context(fake), listed("ONE", "TWO"), DAYS[100], DAYS[250])
    assert held.symbols == ("ONE",) and "no price on any trading day" in held.left_out["TWO"]


def test_every_price_stands_on_its_own_day() -> None:
    """Read again for single days, as they were known then. `same_when_cut` cannot see this."""
    fake = shares("ONE", "NIFTY50")
    fake.split("ONE", DAYS[150], 5)
    held = universe.load(context(fake), listed("ONE"), DAYS[100], DAYS[250])
    for day in (DAYS[100], DAYS[149], DAYS[150], DAYS[233], DAYS[250]):
        n = held.days.index(day)
        [then] = fake.bars("ONE", day, day, adjusted=False, known_on=day).rows
        bar = held.bar(n, "ONE")
        real = [round(v, 2) for v in (then.open, then.high, then.low, then.close, then.volume)]
        assert [float(v) for v in (bar.open, bar.high, bar.low, bar.close, bar.volume)] == real
        assert held.index_close[n] == fake.bars("NIFTY50", day, day, known_on=day).rows[0].close


def test_a_close_that_was_rounded_out_of_its_range_stops_no_test() -> None:
    fake = shares("ONE")
    rows = [r.model_copy(update={"close": r.high * 1.0005, "open": r.low * 0.9995})
            for r in fake.bars("ONE", DAYS[0]).rows]  # fmt: skip
    fake.bars_of("ONE", rows)
    held = universe.load(context(fake), listed("ONE"), DAYS[100], DAYS[250])
    bar = held.bar(held.first, "ONE")
    assert bar.high == bar.close and bar.low == bar.open
    assert run(RISING, held, cash=CASH, bill=no_charges).fills


class EarlyBonus(FakeData):
    """The source dates a bonus one day early and corrects its prices by that wrong day."""

    def actions(self, symbol, *, market="IN", known_on=None):
        found = super().actions(symbol, market=market, known_on=known_on)
        return type(found)(
            [a.model_copy(update={"ex_day": a.ex_day - timedelta(1)}) for a in found]
        )

    def bars(self, symbol, start, end=None, *, market="IN", adjusted=True, known_on=None):
        real = super().bars(symbol, start, end, market=market, adjusted=False, known_on=known_on)
        if not adjusted:
            return real
        factors = [(a.ex_day, a.value) for a in self.actions(symbol, known_on=known_on)]
        rows = tuple(adjust(real.rows, factors, date.max))
        return real.model_copy(update={"rows": rows, "adjusted": True})


@pytest.mark.parametrize("kind, wiggle, stays", [
    (EarlyBonus, 0, False), (EarlyBonus, 1, False), (FakeData, 0, True), (FakeData, 1, True),
])  # fmt: skip
def test_a_bonus_that_its_price_contradicts_leaves_the_share_out(kind, wiggle, stays) -> None:
    """The account would show a fifth more for one day, although the share never moved."""
    fake = kind(today=date(2026, 6, 30))
    for name in ("ONE", "TWO"):
        fake.share(name, start=DAYS[0], days=300, price=100, wiggle=wiggle)
    fake.bonus("TWO", DAYS[152], 1.2)
    held = universe.load(context(fake), listed("ONE", "TWO"), DAYS[100], DAYS[250])
    assert held.symbols == (("ONE", "TWO") if stays else ("ONE",))
    assert stays or "its price looks as if that was another day" in held.left_out["TWO"]


def test_days_on_which_no_rule_could_be_read_are_told() -> None:
    fake = FakeData(today=date(2026, 6, 30))
    fake.share("ONE", start=DAYS[90], days=200, price=100, wiggle=1)
    fake.share("TWO", start=DAYS[120], days=180, price=100, wiggle=1)
    notes = universe.load(context(fake), listed("ONE", "TWO"), DAYS[100], DAYS[250]).notes
    # The rule to buy needs 50 days: ONE has them on DAYS[139], TWO on DAYS[169].
    assert "No share had so many on the first 39 days" in notes[0]
    assert f"TWO from {DAYS[169]:%d %b %Y} on" in notes[1] and "ONE" not in notes[1]
    at_once = listed("ONE").model_copy(update={"enter": "price > 0"})  # Only the sale needs 50.
    for held in (universe.load(context(shares("ONE")), listed("ONE"), DAYS[100], DAYS[250]),
                 universe.load(context(fake), at_once, DAYS[100], DAYS[250])):  # fmt: skip
        assert not [n for n in held.notes if "rule to buy" in n]


def test_a_part_of_the_period_is_a_test_of_its_own() -> None:
    """Walking forward and the days that were held back rest on this."""
    held = universe.load(context(shares("ONE")), RISING, DAYS[100], DAYS[250])
    part = run(RISING, held, cash=CASH, bill=no_charges, start=DAYS[180], end=DAYS[220])
    alone = universe.load(context(shares("ONE")), RISING, DAYS[180], DAYS[220])
    same = run(RISING, alone, cash=CASH, bill=no_charges)
    assert (part.days[0], part.days[-1]) == (DAYS[180], DAYS[220]) and part.fills
    assert (part.days, part.value, part.fills) == (same.days, same.value, same.fills)
    with pytest.raises(ValueError, match="do not cover"):
        run(RISING, held, cash=CASH, bill=no_charges, start=DAYS[90])

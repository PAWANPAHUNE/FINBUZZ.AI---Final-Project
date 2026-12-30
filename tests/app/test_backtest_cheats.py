"""No figure from the future. Each cheat is planted on purpose, and must be impossible or found."""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.quant import engine, universe
from finbuzz.quant.book import Book
from finbuzz.quant.cheats import same_when_cut
from finbuzz.quant.engine import answer, run
from finbuzz.quant.prices import Prices
from finbuzz.quant.spec import BadStrategy

from .fake_data import FakeData, weekdays
from .quant_help import charges, context, free_rules, no_charges, prices, rules_of, walk, with_split

CASH = D(1_000_000)
SHARES = ["AAA", "BBB", "CCC", "DDD"]


def trend_rules(**changed: object):
    """Reads as many functions as fit: averages, ranks, ranges, the index."""
    return rules_of(**{
        "universe": {"symbols": SHARES}, "signals": {"rising": "close > sma(close, 10)"},
        "enter": "rising and zscore(close, 15) < 1.5 and above_index(10) > -20",
        "rank_by": "change(close, 10)", "exit": {"when": "rsi(close, 5) < 35", "stop_atr": 2,
                                                "target_percent": 12, "after_days": 25},
        "size": {"risk_percent": 1}, "limits": {"positions": 2, "most_in_one_percent": 45},
    } | changed)  # fmt: skip


def busy(seed: int, days: int = 160) -> Prices:
    """Four shares with a split, a bonus, dividends, days without a trade and a late member."""
    real = {s: walk(seed * 10 + n, days, 120 + 80 * n, 0.05) for n, s in enumerate(SHARES)}
    real["AAA"] = with_split(real["AAA"], 90, 5)
    real["BBB"] = with_split(real["BBB"], 60, 1.5)
    real["CCC"][70:74] = [None] * 4
    return prices(
        real, first=40, splits={"AAA": {90: 5}, "BBB": {60: 1.5}},
        dividends={"CCC": {80: 2.5}, "AAA": {100: 1}}, members={"DDD": (75, 130)},
        index=[100 + n * 0.1 + 3 * math.sin(n / 4) for n in range(days)],
    )  # fmt: skip


EVERYDAY = {
    "following stops": {"exit": {"trail_percent": 6, "trail_atr": 3, "after_days": 40}},
    "a shortest time": {"exit": {"when": "rsi(close, 5) < 45", "stop_atr": 3, "at_least_days": 6,
                                 "target_percent": 4}},
    "a sum, the index first": {
        "size": {"amount": 200_000}, "only_when": "close > sma(close, 10)",
        "exit": {"when_market": "close < sma(close, 20)", "trail_percent": 9},
    },
}  # fmt: skip
"""The rules that people use every day, each held to the same questions as the older ones."""


@pytest.fixture(scope="module")
def held() -> Prices:
    return busy(1)


# The strongest check: the past does not change when the future is taken away


@pytest.mark.parametrize("seed", range(1, 5))
@pytest.mark.parametrize("name", ["", *EVERYDAY])
def test_prices_read_anew_each_evening_give_the_same_account(seed: int, name: str) -> None:
    """As the practice account works: on no evening does it have a price corrected for later."""
    changed = EVERYDAY.get(name, {"exit": {"stop_atr": 3, "after_days": 40}})
    held, rules = busy(seed), trend_rules(**changed)
    bill = charges(rules)
    whole = run(rules, held, cash=CASH, bill=bill)
    book, orders, values, fills = Book(CASH), [], [], []
    for n in range(held.first, len(held.days)):
        now = held.cut(n)
        bars = {s: bar for s in held.symbols if (bar := now.bar(n, s))}
        done = engine.work_day(rules, book, orders, bars, held.days[n], bill, held.rules,
                               now.on(n) if n > held.first else {})  # fmt: skip
        values.append(done.value)
        fills += done.fills
        if n + 1 < len(held.days):
            orders = engine.decide(rules, now.view(n, book.held), book, held.days[n + 1], bill)
    assert (fills, values) == (whole.fills, whole.value) and len(fills) > 5
    assert any(o.kind == "stop" for o in whole.orders)


@pytest.mark.parametrize("seed", range(1, 5))
@pytest.mark.parametrize("size", [{"risk_percent": 1}, {"weight_percent": 30},
                                  {"volatility_target_percent": 10}])  # fmt: skip
def test_a_test_that_ends_earlier_had_the_same_past(seed: int, size: dict) -> None:
    _same_past(busy(seed), trend_rules(size=size))


@pytest.mark.parametrize("seed", range(1, 5))
@pytest.mark.parametrize("name", EVERYDAY)
def test_everyday_rules_that_end_earlier_had_the_same_past(seed: int, name: str) -> None:
    _same_past(busy(seed), trend_rules(**EVERYDAY[name]))


@pytest.mark.parametrize("name", ["", *EVERYDAY])
def test_a_shuffled_future_changes_nothing_before_it(name: str) -> None:
    """From day 100 on the days of the shares and of the index stand in another order."""
    held, rules = busy(3), trend_rules(**EVERYDAY.get(name, {}))
    order = np.r_[np.arange(100), 100 + np.random.default_rng(5).permutation(60)]
    other = replace(held, **{n: getattr(held, n)[order] for n in (
        "open", "high", "low", "close", "volume", "price", "index_close")})  # fmt: skip
    one, two = (run(rules, p, cash=CASH, bill=charges(rules)) for p in (held, other))
    known = 100 - held.first
    assert one.value[:known] == two.value[:known] and one.value != two.value
    day = held.days[99]
    assert [f for f in one.fills if f.day <= day] == [f for f in two.fills if f.day <= day]
    # The orders for the first new day were made before it.
    assert [o for o in one.orders if o.first_day <= held.days[100]] == [
        o for o in two.orders if o.first_day <= held.days[100]
    ]


def _same_past(held: Prices, rules) -> None:
    whole = run(rules, held, cash=CASH, bill=charges(rules))
    assert len(whole.fills) > 8
    for n in (62, 91, 118):
        cut = run(rules, held.cut(n), cash=CASH, bill=charges(rules))
        last = held.days[n]
        assert cut.days[-1] == last and cut.value == whole.value[: len(cut.value)]
        assert cut.fills == [f for f in whole.fills if f.day <= last]
        assert cut.orders == [o for o in whole.orders if o.first_day <= last]


@pytest.mark.parametrize("name", EVERYDAY)
def test_honest_prices_pass_with_everyday_rules(held: Prices, name: str) -> None:
    assert same_when_cut(trend_rules(**EVERYDAY[name]), held, sample=200) == []


def test_an_index_of_tomorrow_is_found(held: Prices) -> None:
    """Planted: each evening already holds the next close of the index."""

    class Knowing(Prices):
        def view(self, n: int, held=()):
            seen = super().view(n, held)
            if n + 1 < len(self.days):
                seen._held["index_close"] = self.index_close[1 : n + 2]
            return seen

    rules = trend_rules(**EVERYDAY["a sum, the index first"])
    found = same_when_cut(rules, as_kind(Knowing, held))
    assert found and "the closes of the index are other ones" in found[0]
    honest, cheated = (run(rules, p, cash=CASH, bill=no_charges)
                       for p in (held, as_kind(Knowing, held)))  # fmt: skip
    assert honest.fills != cheated.fills  # The cheat would have paid.


def test_ranges_corrected_for_a_later_split_are_found_with_a_following_stop(held: Prices) -> None:
    late = {n: getattr(held, n) / 2 for n in ("open", "high", "low", "close")}
    rules = trend_rules(**EVERYDAY["following stops"])
    assert same_when_cut(rules, replace(held, **late, volume=held.volume * 2))


def test_honest_prices_pass(held: Prices) -> None:
    assert same_when_cut(trend_rules(), held) == []
    assert same_when_cut(trend_rules(), held, sample=200) == []


# 1. A rule that reads the close of the day on which it is filled


class Peeking(Prices):
    """Shows the evening of the next day and calls it today."""

    def view(self, n: int, held=()):
        seen = super().view(min(n + 1, len(self.days) - 1), held)
        seen.day, seen.days = self.days[n], self.days[: n + 1]
        return seen


def as_kind(kind: type, held: Prices, **changed: object) -> Prices:
    return kind(**{**{f: getattr(held, f) for f in Prices.__dataclass_fields__}, **changed})


def test_an_order_is_never_for_a_day_that_is_known(held: Prices) -> None:
    class Late(Prices):
        def view(self, n: int, held=()):
            return super().view(n + 1, held)

    with pytest.raises(ValueError, match="never for a day that is known"):
        run(trend_rules(), as_kind(Late, held), cash=CASH, bill=no_charges)


def test_corrected_prices_of_the_next_day_beside_real_ones_of_today_are_found(held) -> None:
    """Only this mixture shows. When all prices stand a day early, no look at them can tell."""
    with pytest.raises(Exception):  # noqa: B017 (days and prices do not fit together any more)
        run(trend_rules(), as_kind(Peeking, held), cash=CASH, bill=no_charges)
    early = {n: np.vstack([getattr(held, n)[1:], getattr(held, n)[-1:]])
             for n in ("open", "high", "low", "close", "volume")}  # fmt: skip
    found = same_when_cut(free_rules(universe={"symbols": SHARES}), replace(held, **early))
    assert found and "corrected" in found[0]


def test_a_rule_cannot_name_the_next_day() -> None:
    for text in ("close > lag(close, -1)", "close > lag(close, 0)", "close < close[1]"):
        with pytest.raises(BadStrategy) as caught:
            rules_of(enter=text)
        assert caught.value.faults[0][0] == "enter"


# 2. A figure that was revised later


class Revised(FakeData):
    """The close of one day was corrected by its source on a later day."""

    asked: set

    def bars(self, symbol, start, end=None, *, market="IN", adjusted=True, known_on=None):
        self.asked.add(known_on)
        found = super().bars(symbol, start, end, market=market, adjusted=adjusted,
                             known_on=known_on)  # fmt: skip
        if known_on and known_on < date(2025, 1, 1):
            return found
        rows = [r.model_copy(update={"close": r.high}) for r in found.rows]
        return found.model_copy(update={"rows": tuple(rows)})

    def actions(self, symbol, *, market="IN", known_on=None):
        self.asked.add(known_on)
        return super().actions(symbol, market=market, known_on=known_on)


def test_prices_are_read_as_they_were_known_on_the_last_day() -> None:
    fake = Revised(today=date(2025, 6, 30))
    fake.asked = set()
    fake.share("ONE", start=date(2024, 1, 1), days=300, price=100, wiggle=2)
    fake.split("ONE", date(2024, 3, 1), 2)
    fake.split("ONE", date(2024, 11, 4), 10)
    end = date(2024, 9, 30)
    held = universe.load(context(fake), free_rules(), date(2024, 2, 1), end)
    assert fake.asked == {end}
    # The split of November was not known in September: the last price is not corrected for it.
    assert held.price[-1, 0] == pytest.approx(held.close[-1, 0]) and held.days[-1] == end
    assert [a.ex_day for a in held.actions["ONE"]] == [date(2024, 3, 1)]
    assert same_when_cut(free_rules(), held) == []


def test_a_correction_for_a_later_split_is_found(held: Prices) -> None:
    late = {n: getattr(held, n) / 2 for n in ("open", "high", "low", "close")}
    found = same_when_cut(trend_rules(), replace(held, **late, volume=held.volume * 2))
    assert found and "a split after the last day" in found[0]


# 3. The members of tomorrow


def test_a_member_of_tomorrow_is_found(held: Prices) -> None:
    shifted = np.vstack([held.members[1:], held.members[-1:]])
    found = same_when_cut(trend_rules(), replace(held, members=shifted))
    assert (
        "DDD counted as a member and was none" in found[0]
        and f"{held.days[74]:%d %b %Y}" in (found[0])
    )


def test_a_new_member_counts_from_its_day_and_an_old_one_until_its_day() -> None:
    fake, days = FakeData(today=date(2025, 6, 30)), weekdays(date(2024, 1, 1), 200)
    for name in ("STAY", "COME", "LEAVE"):
        fake.share(name, start=days[0], days=200, price=100, wiggle=1, seed=len(name))
    fake.index("NIFTY50", ["STAY"], since=days[0])
    fake.index("NIFTY50", ["LEAVE"], since=days[0], until=days[101])
    fake.index("NIFTY50", ["COME"], since=days[102])
    asked = []
    real = fake.members
    fake.members = lambda index, on=None: asked.append(on) or real(index, on)
    rules = free_rules(universe={"index": "NIFTY50"})
    held = universe.load(context(fake), rules, days[20], days[180])
    at = held.column
    member = {s: [d for n, d in enumerate(held.days) if held.members[n, at[s]]] for s in at}
    assert member["STAY"] == [d for d in held.days if d >= days[20]]
    assert member["LEAVE"][-1] == days[101] and member["COME"][0] == days[102]
    assert len(asked) < 25  # Not once for each of 160 days.
    assert same_when_cut(rules, held) == []


# 4. A z-score over the whole period


def test_a_score_over_the_whole_period_cannot_be_written(held: Prices) -> None:
    for text in ("zscore(close) < 1", "zscore(close, 100000) < 1", "zscore(close, close) < 1"):
        with pytest.raises(BadStrategy):
            rules_of(enter=text)
    rules = rules_of(universe={"symbols": SHARES}, enter="zscore(close, 20) < 0")
    wild = held.close.copy()
    wild[81:] *= 3
    other = replace(held, close=wild)
    for n in (60, 80):
        a, b = (answer(rules, "zscore(close, 20)", p.view(n)) for p in (held, other))
        assert np.array_equal(a, b, equal_nan=True)


# 5. A split that is applied a day early


def test_a_split_a_day_early_is_found(held: Prices) -> None:
    [split, *rest] = held.actions["AAA"]
    early = split.model_copy(update={"ex_day": held.days[89]})
    found = same_when_cut(trend_rules(), replace(held, actions={**held.actions,
                                                               "AAA": [early, *rest]}))  # fmt: skip
    assert "AAA" in found[0] and f"{held.days[89]:%d %b %Y}" in found[0]


def test_old_prices_corrected_a_day_too_long_are_found(held: Prices) -> None:
    at = held.column["AAA"]
    wrong = {n: getattr(held, n).copy() for n in ("open", "high", "low", "close")}
    for cells in wrong.values():
        cells[90, at] /= 5
    assert "AAA" in same_when_cut(trend_rules(), replace(held, **wrong))[0]


def test_a_split_that_sources_date_differently_counts_when_the_price_shows_it() -> None:
    """The account must not hold five times the shares while the price is still the old one."""

    class Early(FakeData):
        def actions(self, symbol, *, market="IN", known_on=None):
            found = super().actions(symbol, market=market, known_on=known_on)
            return type(found)(
                [a.model_copy(update={"ex_day": a.ex_day - timedelta(1)}) for a in found]
            )

    fake = Early(today=date(2025, 6, 30))
    fake.share("ONE", start=date(2024, 1, 1), days=120, price=100)
    ex = date(2024, 4, 10)
    fake.split("ONE", ex, 5)
    rules = free_rules(enter="price > 0", exit={"when": "price < 0"})
    held = universe.load(context(fake), rules, date(2024, 2, 1), date(2024, 6, 14))
    assert [a.ex_day for a in held.actions["ONE"]] == [ex]
    done = run(rules, held, cash=CASH, bill=no_charges)
    assert len(done.fills) == 1 and set(done.value) == {CASH}


# The rules themselves


def test_the_first_order_follows_the_first_evening(held: Prices) -> None:
    """Nothing is bought on the first day: no rule was read before it."""
    rules = free_rules(universe={"symbols": SHARES}, enter="price > 0", exit={"after_days": 5})
    done = run(rules, held, cash=CASH, bill=no_charges)
    assert done.fills[0].day == held.days[41] and done.signals[0].day == held.days[40]
    assert all(f.order.first_day == f.day for f in done.fills)
    assert all(o.key.startswith(f"{held.days[held.days.index(o.first_day) - 1]}:")
               for o in done.orders)  # fmt: skip
    assert engine.rule_of(done.orders[0]) == "enter"

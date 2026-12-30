"""The reader of rules: what it takes, what it refuses, and what each function gives."""

from __future__ import annotations

import math
import random
import tracemalloc
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from finbuzz.finance import indicators
from finbuzz.quant import formula
from finbuzz.quant.formula import BadFormula, evaluate, needs, parse, short_of, tidy, written

GOOD = [
    "close > sma(close, 200) and rsi(close, 14) < 30", "close > lag(highest(high, 20), 1)",
    "close < lowest(low, 10) * 1.02", "ema(close, 12) > ema(close, 26)",
    "change(close, 120) > 0", "volume_ratio(50) >= 1.5", "zscore(close, 20) < -2",
    "above_index(60) > 5", "weekday() == 1", "month() != lag(month(), 1)", "price > 100",
    "atr(14) / close < 0.03", "close * volume > 10000000", "not close > open",
    "30 < rsi(close, 14) < 70", "(close > open or volume_ratio(20) > 2) and price >= 50",
    "stdev(close, 20) / sma(close, 20) < 0.05", "rank(change(close, 120)) <= 10",
    "close > open and not lag(close > open, 1)", "-change(close, 5) > 3",
    "sma(close * volume, 20) > 5e7", "close - sma(close, 50) > 0",
]  # fmt: skip
HOSTILE = [
    "__import__('os')", "__import__('os').system('ls')", "close.shape", "close.__class__",
    "().__class__.__bases__", "lag(close, -1)", "lag(close, 0)", "lag(close, 1.5)",
    "lag(close, 1 - 2)", "lag(close, True)", "lag(close, close)",
    "tomorrow > close", "lambda: close", "(lambda x: x)(close)", "'close'", "close > '5'",
    "b'x'", "f'{close}'", "None", "True", "close > True", "...", "[close]", "{close}", "(close, 1)",
    "{'a': close}", "close[0]", "close[-1] > 1", "[x for x in close]", "close if open else high",
    "(x := close) > 1", "eval('1')", "exec('1')", "open('x')", "open()", "close()", "close(1)",
    "sma", "sma > 3", "sma(close)", "sma(close, 5, 6)", "sma(close, n=5)", "sma(*close)",
    "sma(5, close)", "sma(close, 5)(1)", "sma.x(close, 5)", "2 ** 9999 > close", "9 ** 9 ** 9 > 1",
    "close % 2 > 1", "close // 2 > 1", "close @ open", "close << 2", "close & open", "~close > 1",
    "+close > open", "close is open", "close in open", "1e999 > change(close, 5)",
    "-1e999 < change(close, 5)", "1j > 2", "nan > 1", "inf > 1", "", "   ", "close >",
    "close > 1; 2",
    "import os", "x = 1", "close\n> open\nor 1", "yield", "await close", "close > open)", "\0",
    "close > sma(close, 1001)", "sma(sma(sma(close, 1000), 1000), 1000) > close",
    "ema(close, 1000) > close", "stdev(close, 1) > 1", "zscore(close, 1) > 1",
    "99999999999999999999 > volume_ratio(5)",
    "\uff43lose > open", "\u0441lose > open", "close > open # and volume_ratio(5) > 2",
]  # fmt: skip


@pytest.mark.parametrize("text", GOOD)
def test_a_good_rule_is_read_and_written_the_same_way(text: str) -> None:
    node = parse(text)
    assert parse(written(node)) == node
    assert tidy(tidy(text)) == tidy(text) == written(node)


@pytest.mark.parametrize("text", HOSTILE)
def test_everything_else_is_refused(text: str) -> None:
    with pytest.raises(BadFormula):
        parse(text)


def test_a_long_or_deep_text_is_refused_at_once() -> None:
    for text in (
        "close" + " + close" * 1000 + " > 0", "(" * 398 + "1", "-" * 390 + "1 > 0",
        "not " * 90 + "close > open", "abs(" * 80 + "close", "close > " + "9" * 380, "a" * 5000,
        "close" + "+close" * 60 + ">0", "[" * 399,
    ):  # fmt: skip
        with pytest.raises(BadFormula):
            parse(text)


def test_spaces_brackets_and_ways_to_write_a_number_do_not_change_a_rule() -> None:
    one = "close > sma(close, 200) and rsi(close, 14) < 30"
    for other in (
        "close>sma(close,200)and rsi( close,14 )<30.0", "((close > (sma(close, 200.0)))) and "
        "(rsi(close, 1_4) < 3e1)", " close > sma(close, 200)\tand rsi(close, 14) < 30  ",
    ):  # fmt: skip
        assert tidy(other) == one
    assert tidy("close > open and (high > low and price > 5)").count("(") == 0
    assert tidy("close - (open - high) > 0") == "close - (open - high) > 0"
    assert tidy("(close - open) - high > 0") == "close - open - high > 0"
    assert tidy("30 < rsi(close, 14) < 70") == "30 < rsi(close, 14) and rsi(close, 14) < 70"


def test_a_rule_that_grows_when_it_is_written_out_says_so() -> None:
    """`0 < x < 5` is x twice. It must be refused where it is read, not later without a place."""
    text = "0<(" + "+".join(f"change(close,{n})" for n in range(10, 22)) + ")/12<5"
    assert len(text) < 250
    with pytest.raises(BadFormula, match="written out.*signal"):
        tidy(text)


def test_a_random_rule_survives_writing_and_reading() -> None:
    chance = random.Random(5)

    def number(deep: int) -> str:
        kind = chance.randrange(6 if deep else 2)
        if kind == 0:
            return chance.choice(["change(close, 5)", "weekday()", "rsi(volume, 7)"])
        if kind == 1:
            return chance.choice(["-3", "0.25", "17", "-0.5"])
        if kind == 2:
            return f"-({number(deep - 1)})"
        return f"({number(deep - 1)}) {chance.choice('+-*/')} ({number(deep - 1)})"

    def rule(deep: int) -> str:
        kind = chance.randrange(4 if deep else 1)
        if kind == 1:
            return f"not ({rule(deep - 1)})"
        if kind > 1:
            word = chance.choice(["and", "or"])
            return f"({rule(deep - 1)}) {word} ({rule(deep - 1)})"
        return f"({number(2)}) {chance.choice(['<', '<=', '>', '>=', '==', '!='])} ({number(2)})"

    read = 0
    while read < 300:
        text = rule(2)
        try:
            tidy(text)
        except BadFormula as problem:
            assert "400 characters" in str(problem)
            continue
        node = parse(text)
        assert parse(written(node)) == node
        read += 1


def test_names_of_your_own_must_be_named() -> None:
    with pytest.raises(BadFormula, match="fast"):
        parse("sma(close, fast) > close")
    parse("sma(close, fast) > close", {"fast"})
    # The value is only known later, and is checked then.
    node = parse("lag(close, fast) > close", {"fast"})
    for wrong in (0, -1, 2.5, 1001, math.nan):
        with pytest.raises(BadFormula):
            formula.check(node, {"fast": wrong}, {})
    # A signal is no number of days.
    with pytest.raises(BadFormula):
        formula.check(parse("sma(close, up) > close", {"up"}), {}, {"up": "close"})


@pytest.mark.parametrize(
    "text",
    ["close and volume", "not close", "close > open > volume and close", "(close > open) + 1 > 0",
     "(close > open) > 1", "sma(close > open, 5) > 0", "rank(close > open) > 1", "-(close > open)",
     "highest(close > open, 5)"],
)  # fmt: skip
def test_a_figure_is_no_rule_and_a_rule_is_no_figure(text: str) -> None:
    with pytest.raises(BadFormula):
        parse(text)


@pytest.mark.parametrize(
    "text",
    ["close > 100", "volume > 100000", "close - open > 2", "close + 1 > open", "atr(14) > 5",
     "price > sma(close, 200)", "rank(close) <= 5", "rank(volume) <= 5", "price * volume > 1e7",
     "sma(price, 20) > 5", "lag(price, 1) < price", "change(price, 5) > 0", "rsi(price, 14) < 30",
     "close * close > open", "close / price > 1"],
)  # fmt: skip
def test_a_rule_that_a_later_split_would_change_is_refused(text: str) -> None:
    """Old prices are corrected for every split since. `close > 100` in 2018 would then depend on a
    split of 2022, which is a figure from the future."""
    with pytest.raises(BadFormula, match="split"):
        parse(text)


def test_a_place_among_others_is_only_known_for_the_day_itself() -> None:
    for text in ("lag(rank(change(close, 5)), 1) > 1", "sma(rank(change(close, 5)), 5) > 1"):
        with pytest.raises(BadFormula, match="rank"):
            parse(text)
    with pytest.raises(BadFormula, match="rank"):
        formula.check(parse("lag(top, 1)", {"top"}), {}, {"top": "rank(change(close, 5)) < 9"})


def test_signals_may_use_signals_but_never_in_a_circle() -> None:
    node = parse("dip and trend", {"dip", "trend"})
    signals = {"dip": "rsi(close, 14) < 30 and trend", "trend": "close > sma(close, 200)"}
    formula.check(node, {}, signals)
    assert needs(node, {}, signals) == 199
    with pytest.raises(BadFormula, match="itself"):
        formula.check(node, {}, signals | {"trend": "not dip"})
    # Doubling at each step would be a million million steps if a signal were worked out each time.
    chain = {"s0": "change(close, 1)"} | {f"s{n}": f"s{n - 1} + s{n - 1}" for n in range(1, 40)}
    formula.check(parse("s39 > 1", chain), {}, chain)


def test_signals_that_pile_up_are_refused_before_they_cost_anything() -> None:
    """Files of one or two thousand characters that pass every other limit."""

    def sums(count: int, before: str) -> str:
        return " + ".join(f"lag({before}, {k})" for k in range(count, 0, -1))

    # 22 x 22 x 22 ways lead to the first signal, and it is worked out once.
    pile = {"s0": "change(close, 1)"} | {f"s{n}": sums(22, f"s{n - 1}") for n in range(1, 9)}
    view = market(260, 100)
    tracemalloc.start()
    top = give("s3", view, {}, pile)
    most = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert most < 20e6 and np.isfinite(top).all()
    moved = pd.DataFrame(view.held["close"]).pct_change() * 100
    for _ in range(2):
        moved = sum(moved.shift(k) for k in range(1, 23))
    assert np.allclose(give("s2", view, {}, pile), moved.iloc[-1], rtol=1e-9)
    with pytest.raises(BadFormula, match="on top of each other"):
        give("s8", view, {}, pile)
    # Deep in each other: Python itself would give up in the middle.
    deep = {"s0": "change(close, 1)"} | {
        f"s{n}": "-(" * 20 + f"s{n - 1}" + ")" * 20 for n in range(1, 24)
    }
    with pytest.raises(BadFormula, match="on top of each other"):
        formula.check(parse("s23 > 0", deep), {}, deep)
    # Long averages of long averages: hundreds of thousands of figures for one share on one day.
    for text in ("sma(sma(close, 1000), 1000) > close", "highest(ema(close, 300), 900) > close"):
        with pytest.raises(BadFormula, match="shorter periods"):
            parse(text)
    parse("sma(ema(close, 200), 200) > close")


def test_how_many_earlier_days_a_rule_needs() -> None:
    for text, days in {
        "close > open": 0, "lag(close, 3) > close": 3, "sma(close, 200) > close": 199,
        "lag(sma(close, 50), 1) > close": 50, "change(close, 20) > 1": 20,
        "volume_ratio(50) > 1": 50, "above_index(60) > 0": 60, "highest(high, 20) > close": 19,
        "zscore(close, 20) > 1 or weekday() == 1": 19, "month() != lag(month(), 1)": 1,
    }.items():  # fmt: skip
        assert needs(parse(text)) == days, text
    assert needs(parse("sma(close, n) > close", {"n"}), {"n": 30}) == 29
    # Smoothed figures never forget; so many days leave the first ones less than 1 part in 100.
    assert needs(parse("rsi(close, 14) > 50")) == 14 + 63
    assert needs(parse("ema(close, 1) > open")) == 0


# What the functions give


@dataclass
class Seen:
    """Made-up prices up to and including one day."""

    days: list[date]
    symbols: list[str]
    held: dict[str, np.ndarray]
    members: np.ndarray = field(default=None)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.members is None:
            self.members = np.ones(len(self.symbols), dtype=bool)

    @property
    def day(self) -> date:
        return self.days[-1]

    def series(self, name: str) -> np.ndarray:
        return self.held[name]

    def cut(self, first: int, last: int) -> Seen:
        held = {k: v[first:last] for k, v in self.held.items()}
        return Seen(self.days[first:last], self.symbols, held, self.members)

    def frame(self, at: int) -> pd.DataFrame:
        names = ("open", "high", "low", "close", "volume")
        return pd.DataFrame({n: self.held[n][:, at] for n in names}).dropna()


def weekdays(count: int, start: date = date(2023, 1, 2)) -> list[date]:
    days = [start + timedelta(n) for n in range(count * 2)]
    return [d for d in days if d.weekday() < 5][:count]


def market(count: int = 400, symbols: int = 4, seed: int = 3) -> Seen:
    chance = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(chance.normal(0, 0.02, (count, symbols)), axis=0))
    opened = close * (1 + chance.normal(0, 0.005, close.shape))
    high = np.maximum(opened, close) * (1 + abs(chance.normal(0, 0.004, close.shape)))
    low = np.minimum(opened, close) * (1 - abs(chance.normal(0, 0.004, close.shape)))
    held = {
        "open": opened, "high": high, "low": low, "close": close, "price": close * 3,
        "volume": chance.integers(1000, 9000, close.shape).astype(float),
        "index_close": 100 * np.exp(np.cumsum(chance.normal(0, 0.01, count))),
    }  # fmt: skip
    return Seen(weekdays(count), [f"S{n}" for n in range(symbols)], held)


def flat(values: list[float], **others: list[float]) -> Seen:
    """One share whose four prices are equal each day."""
    column = np.array(values, dtype=float)[:, None]
    held = dict.fromkeys(("open", "high", "low", "close", "price"), column)
    held |= {"volume": np.full_like(column, 1000), "index_close": np.full(len(values), 50.0)}
    held |= {k: np.array(v, dtype=float)[:, None] for k, v in others.items()}
    return Seen(weekdays(len(values)), ["ONE"], held)


def give(text: str, view: Seen, params: dict | None = None, signals: dict | None = None):
    params, signals = params or {}, signals or {}
    return evaluate(parse(text, {*params, *signals}), view, params, signals)


def test_the_functions_give_what_the_known_indicators_give() -> None:
    view = market()
    for at in range(len(view.symbols)):
        bars = view.frame(at)
        close, volume = bars["close"], bars["volume"]
        wanted = {
            "sma(close, 50)": indicators.sma(close, 50),
            "ema(close, 10)": indicators.ema(close.tail(24 + 9), 10),
            "highest(high, 20)": bars["high"].rolling(20).max(),
            "lowest(low, 20)": bars["low"].rolling(20).min(),
            "stdev(close, 20)": close.rolling(20).std(ddof=0),
            "change(close, 30)": close.pct_change(30) * 100,
            "volume_ratio(20)": indicators.volume_ratio(bars, 20),
            "zscore(volume, 20)": (volume - volume.rolling(20).mean())
            / volume.rolling(20).std(ddof=0),
            "lag(close, 7)": close.shift(7), "close - open": close - bars["open"],
            "-close * 2 / open": -close * 2 / bars["open"],
        }  # fmt: skip
        for text, known in wanted.items():
            if text.startswith("ema"):
                assert needs(parse(text)) + 1 == 33
            assert give(text, view)[at] == pytest.approx(known.iloc[-1], rel=1e-9), text
        # On the same days exactly the same; on all days nearly.
        w = needs(parse("rsi(close, 14)"))
        assert give("rsi(close, 14)", view)[at] == pytest.approx(
            indicators.rsi(close.tail(w + 1), 14).iloc[-1], rel=1e-9
        )
        assert give("rsi(close, 14)", view)[at] == pytest.approx(
            indicators.rsi(close, 14).iloc[-1], abs=0.5
        )
        ranges = indicators.true_range(bars).tail(needs(parse("atr(14)")))
        assert give("atr(14)", view)[at] == pytest.approx(
            indicators.wilder(ranges, 14).iloc[-1], rel=1e-9
        )
        index = pd.Series(view.held["index_close"])
        gain = close.pct_change(60).iloc[-1] - index.pct_change(60).iloc[-1]
        assert give("above_index(60)", view)[at] == pytest.approx(gain * 100, rel=1e-9)


ALL = [
    "ema(close, 20)", "rsi(close, 14)", "atr(14)", "zscore(close, 30)", "sma(ema(close, 5), 10)",
    "stdev(change(close, 1), 20)", "volume_ratio(20)", "above_index(40)", "lag(rsi(close, 5), 3)",
]  # fmt: skip


@pytest.mark.parametrize("text", ALL)
def test_the_answer_does_not_depend_on_how_much_history_was_loaded(text: str) -> None:
    """A test loads ten years, the practice account a few months. Both must act alike."""
    view = market()
    need = needs(parse(text)) + 1
    whole, short = give(text, view), give(text, view.cut(400 - need, 400))
    assert np.isfinite(whole).all() and np.allclose(whole, short, rtol=1e-12, atol=0)
    assert np.isnan(give(text, view.cut(400 - need + 1, 400))).all()


@pytest.mark.parametrize("text", ALL)
def test_a_day_is_worked_out_from_itself_and_earlier_days(text: str) -> None:
    """The figure of five days ago, asked today with five more days in view, is the one that was
    given then."""
    view = market()
    then, now = give(text, view.cut(0, 295)), give(f"lag({text}, 5)", view.cut(0, 300))
    assert np.isfinite(then).all() and np.allclose(then, now, rtol=1e-12, atol=0)
    for held in view.held.values():
        held[295:] *= np.linspace(1, 7, 105).reshape(-1, *[1] * (held.ndim - 1))
    assert np.allclose(give(f"lag({text}, 5)", view.cut(0, 300)), then, rtol=1e-12, atol=0)


@pytest.mark.parametrize("text", ALL)
def test_a_share_with_holes_needs_more_days_of_the_market_and_that_is_told(text: str) -> None:
    """Halted on three days, it has three days fewer than the market in the same stretch."""
    view, need = market(), needs(parse(text))
    for held in ("open", "high", "low", "close", "volume", "price"):
        view.held[held][[380, 396, 397], 2] = np.nan
    whole = give(text, view)
    early = view.cut(400 - need - 1, 400)
    assert short_of(early, need) == ["S2"] and np.isnan(give(text, early)[2])
    enough = view.cut(400 - need - 4, 400)
    assert short_of(enough, need) == [] and np.allclose(give(text, enough), whole, rtol=1e-12)
    # Nothing is asked of a share that does not trade today.
    view.held["close"][-1, 2] = np.nan
    assert short_of(view.cut(400 - need - 1, 400), need) == []


def test_a_view_that_reaches_past_its_day_is_refused() -> None:
    view = market(50)

    class Ahead(Seen):
        @property
        def day(self) -> date:
            return self.days[-2]

    with pytest.raises(ValueError, match="day"):
        evaluate(parse("close > open"), Ahead(view.days, view.symbols, view.held), {}, {})


def test_a_day_without_a_trade_does_not_exist_for_that_share() -> None:
    view = market(300, 3)
    gone = [250, 270, 298]
    for held in ("open", "high", "low", "close", "volume", "price"):
        view.held[held][gone, 1] = np.nan
    bars = view.frame(1)
    assert len(bars) == 297
    assert give("sma(close, 100)", view)[1] == pytest.approx(bars["close"].tail(100).mean())
    assert give("lag(close, 1)", view)[1] == view.held["close"][297, 1]
    # The index is compared over the same days as the share.
    then = np.flatnonzero(~np.isnan(view.held["close"][:, 1]))[-6]
    index = view.held["index_close"]
    own = view.held["close"][299, 1] / view.held["close"][then, 1]
    assert give("above_index(5)", view)[1] == pytest.approx((own - index[299] / index[then]) * 100)
    # The others are as before.
    fresh = market(300, 3)
    assert give("sma(close, 100)", view)[0] == give("sma(close, 100)", fresh)[0]


def test_a_share_that_does_not_trade_today_gives_no_signal_and_takes_no_place() -> None:
    view = market(60, 3)
    for held in ("open", "high", "low", "close", "volume", "price"):
        view.held[held][-1, 2] = np.nan
    assert not give("close > 0", view)[2] and give("close > 0", view)[:2].all()
    assert not give("not close > 0", view)[2]
    assert np.isnan(give("close / open", view)[2])
    places = give("rank(change(close, 5))", view)
    assert sorted(places[:2]) == [1, 2] and np.isnan(places[2])


def test_what_is_not_known_is_never_taken_for_a_no() -> None:
    """A share listed last month has no 200-day average. "Not above it" must not buy it."""
    view = market(100, 2)
    for text in ("close > sma(close, 200)", "not close > sma(close, 200)",
                 "close <= sma(close, 200)", "close != sma(close, 200)",
                 "not (close > sma(close, 200) and close > 0)",
                 "change(close, 1) / 0 > 1", "not weekday() / 0 > 1"):  # fmt: skip
        answer = give(text, view)
        assert answer.dtype == bool and not answer.any(), text
    # Where the other half decides alone, there is an answer.
    assert give("close > sma(close, 200) or close > 0", view).all()
    assert give("not (close > sma(close, 200) and close < 0)", view).all()


def test_equal_prices_are_equal_also_when_the_computer_rounds() -> None:
    view = flat([100.1 / 3] * 300)
    assert (
        not give("close > sma(close, 200)", view)[0] and give("close >= sma(close, 200)", view)[0]
    )
    assert not give("close - sma(close, 21) > 0", view)[0]
    assert not give("close - sma(close, 21) < 0", view)[0]
    assert give("close == ema(close, 20)", view)[0] and not give("close != ema(close, 20)", view)[0]
    assert give("rsi(close, 14)", view)[0] == 50 and give("stdev(close, 20)", view)[0] == 0
    assert np.isnan(give("zscore(close, 20)", view)[0])
    many = Seen(view.days, ["A", "B"], {
        k: np.repeat(v, 2, axis=1) if v.ndim == 2 else v for k, v in view.held.items()
    })  # fmt: skip
    assert list(give("rank(change(close, 5))", many)) == [1, 1]


def test_places_are_counted_among_the_members_of_that_day() -> None:
    view = market(30, 5)
    view.held["close"][-1] = view.held["close"][-2] * np.array([1.05, 1.04, 1.03, 1.02, 1.01])
    assert list(give("rank(change(close, 1))", view)) == [1, 2, 3, 4, 5]
    assert list(give("rank(-change(close, 1))", view)) == [5, 4, 3, 2, 1]
    # The second left the index: it takes no place, but still has one, so that a rule which sells
    # by the place can sell it.
    view.members = np.array([True, False, True, True, True])
    assert list(give("rank(change(close, 1))", view)) == [1, 2, 2, 3, 4]


def test_the_calendar_and_your_own_names() -> None:
    view = market(25, 2)  # The last day is Friday, 3 February 2023.
    assert view.day == date(2023, 2, 3)
    assert list(give("weekday()", view)) == [5, 5] and list(give("month()", view)) == [2, 2]
    assert not give("month() != lag(month(), 1)", view).any()
    assert give("month() != lag(month(), 3)", view).all()
    params, signals = (
        {"n": 3, "least": 0.0},
        {"up": "close > lag(close, n)", "move": "change(close, n)"},
    )
    known = view.held["close"][-1] > view.held["close"][-4]
    assert list(give("up", view, params, signals)) == list(known)
    assert list(give("move > least and up", view, params, signals)) == list(known)
    crossed = give("up and not lag(up, 1)", view, params, signals)
    before = view.held["close"][-2] > view.held["close"][-5]
    assert list(crossed) == list(known & ~before)


def test_a_rule_is_checked_again_when_it_is_worked_out() -> None:
    view = market(30)
    node = parse("lag(close, n) > close", {"n"})
    with pytest.raises(BadFormula):
        evaluate(node, view, {"n": -1}, {})
    with pytest.raises(BadFormula):
        evaluate(node, view, {}, {})

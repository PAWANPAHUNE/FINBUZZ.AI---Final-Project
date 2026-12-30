"""The list of readings: each is exact, says where it comes from, and recommends nothing."""

from __future__ import annotations

import re

import pytest

from finbuzz.data.symbols import INDICES
from finbuzz.quant import formula, say, spec
from finbuzz.quant.formula import parse, tidy, written
from finbuzz.services.strategy import readings
from finbuzz.services.strategy.said import plain

from .quant_help import rules_of

ALL = readings.all_of_them()
FORMULAS = [(r, o) for r in ALL.values() for o in r.options if r.kind in ("rule", "figure")]
WANTED = {
    "golden-cross", "death-cross", "macd-cross", "oversold", "overbought", "breakout", "near-high",
    "more-volume", "pullback", "uptrend", "downtrend", "momentum", "low-volatility",
    "small-companies", "mid-companies", "large-companies", "hold-long", "equal-money",
}  # fmt: skip
PAST = {"NIFTY50", "NIFTYBANK", "NIFTYNEXT50", "NIFTY100", "NIFTY500", "NIFTYMIDCAP150",
        "NIFTYSMALLCAP250"}  # fmt: skip
"""Lists whose members on past days the source has (build_report.json, looked at on 2026-12-26)."""


def filled(option) -> str:
    return readings.written(option, n=5, before=4)


def test_the_words_that_must_be_there_are_there() -> None:
    assert ALL.keys() >= WANTED
    # Weekly candles and short sales cannot be had here at all, so one thing is left to choose.
    alone = {"weekly-chart", "opposite-bet"}
    assert {r.id for r in ALL.values() if len(r.options) == 1} == alone
    assert all(len(r.options) <= 5 for r in ALL.values())


@pytest.mark.parametrize("reading, option", FORMULAS, ids=[f"{r.id}:{o.id}" for r, o in FORMULAS])
def test_every_formula_is_one_the_tester_takes(reading, option) -> None:
    text = filled(option)
    kind = formula.check(parse(text))
    assert kind.rule == (reading.kind == "rule") and tidy(text) == text
    if reading.kind == "figure":
        assert not kind.scale  # So that shares can be compared by it.
        rules_of(enter=f"rank({text}) <= 3")
    else:
        rules_of(enter=text)
    assert say.rule(text, {}, {})


def test_no_two_readings_of_a_word_are_the_same_and_none_is_praised() -> None:
    praise = re.compile(r"\b(best|better|recommend\w*|safe\w*|should|proven|profitable|good)\b")
    for reading in ALL.values():
        gives = [str(o.gives) + o.needs + o.id for o in reading.options]
        assert len(set(gives)) == len(gives)
        assert len({o.name for o in reading.options}) == len(reading.options)
        assert all(o.source and o.name for o in reading.options)
        for option in reading.options:
            assert not praise.search(f"{option.name} {option.source} {reading.question}".lower())


def test_every_index_has_its_members_of_past_days() -> None:
    for reading in ALL.values():
        for option in reading.options if reading.kind == "index" else ():
            if option.market == "IN":
                assert option.gives in PAST
            elif option.market == "US":
                assert INDICES[option.gives][2] == "US"
            else:
                assert option.needs == "symbols"


@pytest.mark.parametrize("id, yes, no", [
    ("golden-cross", ["golden cross on infy", "after a Golden Crossover"], ["gold crosses 100"]),
    ("death-cross", ["death cross pe becho"], ["the golden cross"]),
    ("macd-cross", ["macd crossover", "MACD ka bullish cross"],
     ["macd crosses above signal", "macd crosses above zero", "macd > 0"]),
    ("oversold", ["they are oversold", "over sold"], ["sold over the counter"]),
    ("overbought", ["when overbought"], ["bought over 3 days"]),
    ("breakout", ["breakout of the range", "breaks out"], ["break even"]),
    ("near-high", ["near its 52 week high", "52 week high ke paas"], ["at a 52-week high"]),
    ("more-volume", ["volume is higher than usual", "with high volume", "volume zyada ho"],
     ["volume at least double its average", "at a 52-week high and the volume is double",
      "volume above average"]),
    ("pullback", ["on a pull back", "buy the dip"], ["pull the order"]),
    ("uptrend", ["in uptrend", "an up-trend"], ["up 5% in 3 days"]),
    ("downtrend", ["in a downtrend"], ["down 5%"]),
    ("momentum", ["momentum strategy"], ["moment"]),
    ("low-volatility", ["low volatility stocks", "the lowest volatility"], ["volume is low"]),
    ("small-companies", ["small cap stocks", "smallcaps"], ["a small stop"]),
    ("mid-companies", ["midcap stocks", "mid-cap"], ["middle band"]),
    ("large-companies", ["largecap stocks", "bluechip"], ["a large fall"]),
    ("hold-long", ["hold long", "long term investment"], ["hold 5 days", "as long as",
                                                             "the long term average"]),
    ("equal-money", ["equal money", "equal weight"], ["equal to the average"]),
    ("weekly-chart", ["on weekly chart", "weekly rsi below 30"], ["choose weekly", "weekly check"]),
])  # fmt: skip
def test_the_words_find_their_reading_and_others_do_not(id: str, yes: list, no: list) -> None:
    said = ALL[id].said
    assert all(said.search(plain(text)) for text in yes), yes
    assert not [text for text in no if said.search(plain(text))]


def test_a_reading_is_put_into_a_rule_and_taken_out_of_one() -> None:
    known = readings.names()
    tree = parse("golden_cross and volume_ratio(20) > 2", known)
    assert readings.used(tree) == ["golden_cross"]
    cross = parse(filled(ALL["golden-cross"].options[0]))
    whole = readings.swap(tree, formula.Name("golden_cross"), cross)
    assert written(whole).startswith("sma(close, 50) > sma(close, 200) and lag(")
    # And back again, also when its two parts stand between others.
    assert readings.swap(whole, cross, formula.Name("golden_cross")) == tree
    assert written(readings.without(tree, "golden_cross")) == "volume_ratio(20) > 2"
    assert readings.without(parse("oversold", known), "oversold") is None
    assert readings.without(parse("rank(momentum) <= 5", known), "momentum") is None


@pytest.mark.parametrize("rule, turned", [
    ("close > sma(close, 200)", "close <= sma(close, 200)"),
    ("rank(change(close, 126)) <= 10", "rank(change(close, 126)) > 10"),
    ("sma(close, 50) > sma(close, 200) and lag(sma(close, 50), 1) <= lag(sma(close, 200), 1)",
     "sma(close, 50) < sma(close, 200)"),
    ("rsi(close, 14) > 60 and lag(rsi(close, 14), 1) <= 60", "rsi(close, 14) < 60"),
    ("close > lag(highest(high, 20), 1)", "close < lag(lowest(low, 20), 1)"),
    ("close >= highest(close, 252)", "close <= lowest(close, 252)"),
    # The volume of one day is no state, so only the average can turn.
    ("close > sma(close, 50) and volume_ratio(20) > 2", "close <= sma(close, 50)"),
    ("close > sma(close, 50) and rsi(close, 14) < 30",
     "close <= sma(close, 50) or rsi(close, 14) >= 30"),
    ("weekday() == 1", None), ("close > open", None), ("volume_ratio(20) > 2", None),
    ("close > sma(close, 5) or close > open", None),
])  # fmt: skip
def test_the_opposite_of_a_rule_to_buy(rule: str, turned: str | None) -> None:
    found = readings.opposite(parse(rule))
    assert (written(found) if found else None) == turned
    if turned:
        rules_of(enter=rule, exit={"when": turned})


def test_parts_name_fields_that_a_strategy_has() -> None:
    fields = {"after_days", "stop_percent", "trail_percent"}
    for reading in ALL.values():
        for option in reading.options if reading.kind == "part" else ():
            if isinstance(option.gives, dict):
                assert option.gives.keys() <= fields | {"sell_when"}
                assert fields <= spec.Exit.model_fields.keys()

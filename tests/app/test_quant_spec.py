"""The strategy file: read, refused, written, and what is worked out from it."""

from __future__ import annotations

import copy
import importlib.util
import sys
import textwrap
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

import finbuzz.services
from finbuzz.finance import charges
from finbuzz.quant import formula, say, spec
from finbuzz.quant.spec import BadStrategy, Strategy, digest, look_back, read, with_params, write

BASE = {
    "id": "dip-in-a-rise", "title": "Dips in a rising share", "market": "IN",
    "universe": {"index": "NIFTY50"}, "params": {"slow": 200, "oversold": 30},
    "signals": {"rising": "close > sma(close, slow)", "dip": "rsi(close, 14) < oversold"},
    "enter": "rising and dip", "rank_by": "-rsi(close, 14)",
    "exit": {"when": "close > sma(close, 20)", "stop_percent": 8, "after_days": 20},
    "size": {"risk_percent": 1}, "limits": {"positions": 10, "most_in_one_percent": 15},
}  # fmt: skip


def made(**changed: object) -> Strategy:
    return spec.build(copy.deepcopy(BASE) | changed)


def faults(values: dict) -> dict[str, str]:
    with pytest.raises(BadStrategy) as caught:
        spec.build(values)
    assert str(caught.value)
    return dict(caught.value.faults)


def test_the_example_in_the_module_is_a_whole_strategy() -> None:
    shown = spec.__doc__.split("Example:\n", 1)[1].split("\n\n\n")[0]
    strategy = read(shown)
    assert strategy == read(textwrap.dedent(shown))
    assert strategy.universe.index == "NIFTY50" and strategy.exit.stop_percent == 8
    assert say.plainly(strategy)


def test_what_is_written_reads_back_the_same() -> None:
    full = made(
        market="IN", segment="delivery", universe={"symbols": ["tcs", "INFY.NS", "M&M", "NO"]},
        title='On "the" way: up # 100 %', rebalance="week",
        exit={"stop_atr": 2.5, "target_percent": 12.25, "when": "dip and not rising"},
        size={"volatility_target_percent": 15},
        costs={"broker": {"percent": "0.030", "most": 20, "depository": "15.93"},
               "slippage_bps": 7.5, "most_of_volume_percent": 1},
    )  # fmt: skip
    odd = made(
        params={"slow": 1e-7 + 200, "oversold": -0.125},
        signals={"rising": "change(close, 200) > slow", "dip": "change(close, 5) < oversold"},
    )
    for strategy in (made(), full, odd):
        again = read(write(strategy))
        assert again == strategy and digest(again) == digest(strategy)
        assert write(again) == write(strategy)
    assert full.universe.symbols == ["INFY", "M&M", "NO", "TCS"]
    assert full.costs.broker.percent == Decimal("0.03")
    # A file says everything, also what nobody chose.
    assert "slippage_bps: 5" in write(made()) and "segment: delivery" in write(made())


def test_the_digest_is_of_the_meaning_not_of_the_writing() -> None:
    text = write(made())
    same = text.replace("rising and dip", "((rising)   and dip)").replace("slow: 200", "slow: 2e2")
    assert same != text and digest(read(same)) == digest(made())
    turned = BASE | {"signals": dict(reversed(BASE["signals"].items()))}
    assert digest(spec.build(turned)) == digest(made())
    one = made(universe={"symbols": ["INFY", "TCS"]})
    assert digest(one) == digest(made(universe={"symbols": ["TCS", "INFY", "TCS"]}))
    assert digest(made(costs={"broker": {}})) == digest(made())
    other = {digest(with_params(made(), oversold=n)) for n in (29, 30, 31)}
    assert len(other) == 3 and digest(made()) in other
    assert len(digest(made())) == 64


@pytest.mark.parametrize(
    ("place", "changed"),
    [
        ("id", {"id": "Two words"}), ("title", {"title": ""}), ("title", {"title": "a\nb"}),
        ("market", {"market": "UK"}), ("segment", {"segment": "intraday"}),
        ("universe", {"universe": {}}), ("universe", {"universe": {"symbols": []}}),
        ("universe", {"universe": {"index": "NIFTY50", "symbols": ["INFY"]}}),
        ("universe.symbols", {"universe": {"symbols": ["not a/symbol"]}}),
        ("universe.index", {"universe": {"index": "SP500"}}),
        ("universe.index", {"universe": {"index": "BANANA"}}),
        ("universe.index", {"universe": {"index": "INFY"}}),
        ("universe.index", {"universe": {"index": "INDIAVIX"}}),
        ("universe.symbols", {"universe": {"symbols": ["NIFTY50"]}}),
        ("params.close", {"params": {**BASE["params"], "close": 5}}),
        ("params.lag", {"params": {**BASE["params"], "lag": 5}}),
        ("params.2x", {"params": {**BASE["params"], "2x": 5}}),
        ("params.slow", {"params": {"slow": "many", "oversold": 30}}),
        ("params.slow", {"params": {"slow": float("inf"), "oversold": 30}}),
        ("params.dip", {"params": {**BASE["params"], "dip": 5}}),
        ("params.spare", {"params": {**BASE["params"], "spare": 5}}),
        ("signals.spare", {"signals": {**BASE["signals"], "spare": "close > open"}}),
        ("signals.rising", {"signals": {**BASE["signals"], "rising": "close > sma(close, -5)"}}),
        ("signals.rising", {"signals": {**BASE["signals"], "rising": "not dip or rising"}}),
        ("signals.and", {"signals": {**BASE["signals"], "and": "close > open"}}),
        ("enter", {"enter": "rising and dip and later"}), ("enter", {"enter": "sma(close, slow)"}),
        ("enter", {"enter": "rising and dip and close > 100"}),
        ("enter", {"enter": "close > lag(close, -1)"}), ("enter", {"enter": ""}),
        ("rank_by", {"rank_by": "rising"}), ("rank_by", {"rank_by": "close"}),
        ("rank_by", {"rank_by": "volume"}),
        ("exit", {"exit": {}}), ("exit.when", {"exit": {"when": "close"}}),
        ("exit.stop_percent", {"exit": {"stop_percent": 0}}),
        ("exit.stop_percent", {"exit": {"stop_percent": 100}}),
        ("exit.stop_atr", {"exit": {"stop_atr": -2}}),
        ("exit.after_days", {"exit": {"stop_percent": 8, "after_days": 0}}),
        ("exit.after_days", {"exit": {"stop_percent": 8, "after_days": 2.5}}),
        ("size", {"size": {}}), ("size", {"size": {"risk_percent": 1, "weight_percent": 10}}),
        ("size.risk_percent", {"size": {"risk_percent": 101}}),
        ("size.risk_percent", {"exit": {"when": "dip", "after_days": 20}}),
        ("size.weight_percent", {"size": {"weight_percent": 20}}),
        ("limits.positions", {"limits": {"positions": 0, "most_in_one_percent": 15}}),
        ("limits.most_in_one_percent", {"limits": {"positions": 5}}),
        ("rebalance", {"rebalance": "hour"}),
        ("costs.slippage_bps", {"costs": {"slippage_bps": -1}}),
        ("costs.most_of_volume_percent", {"costs": {"most_of_volume_percent": 0}}),
        ("costs.broker", {"costs": {"broker": {"per_share": 0.01}}}),
        ("costs.broker.fee", {"costs": {"broker": {"fee": 5}}}),
        ("costs.broker", {"costs": {"broker": {"percent": 0.1, "flat": 20}}}),
        ("costs.broker", {"costs": {"broker": {"most": 20}}}),
        ("costs.broker", {"costs": {"broker": {"most": 20, "flat": 5}}}),
        ("enter", {"enter": "rising and dip and 0<(" + "+".join(
            f"change(close,{n})" for n in range(10, 22)) + ")/12<5"}),
        ("code", {"code": "print(1)"}),
    ],
)  # fmt: skip
def test_what_a_strategy_may_not_say_is_refused_by_its_place(place: str, changed: dict) -> None:
    assert place in faults(copy.deepcopy(BASE) | changed)


def test_us_strategies_have_their_own_limits() -> None:
    us = {"market": "US", "universe": {"index": "S&P500"}}
    with pytest.raises(BadStrategy):
        made(**us, segment="future")
    assert "costs.broker" in faults(BASE | us | {"costs": {"broker": {"percent": 0.1}}})
    assert made(**us, costs={"broker": {"per_share": 0.005}}).market == "US"
    assert made(**us).universe.index == "SP500"
    assert "universe.index" in faults(BASE | {"market": "US"})
    for index in ("VIX", "BANANA", "NIFTY500"):
        assert "universe.index" in faults(BASE | {"market": "US", "universe": {"index": index}})


def test_the_index_that_shares_are_compared_with() -> None:
    assert spec.index_of(made()) == "NIFTY50"
    assert spec.index_of(made(universe={"index": "NIFTY MIDCAP 150"})) == "NIFTYMIDCAP150"
    assert spec.index_of(made(universe={"symbols": ["INFY"]})) == "NIFTY50"
    assert spec.index_of(made(market="US", universe={"symbols": ["AAPL"]})) == "SP500"
    text = " ".join(say.plainly(made(universe={"symbols": ["INFY"]}, rank_by="above_index(60)")))
    assert "minus that of the Nifty 50" in text


def test_an_index_can_only_be_traded_as_a_future() -> None:
    held = made(segment="future", universe={"symbols": ["NIFTY50"]})
    assert held.universe.symbols == ["NIFTY50"]


def test_every_fault_is_named_at_once() -> None:
    found = faults(BASE | {"enter": "tomorrow > close", "rank_by": "close", "exit": {"when": "5"}})
    assert {"enter", "rank_by", "exit.when"} <= found.keys()
    assert "tomorrow" in found["enter"]


@pytest.mark.parametrize(
    "text",
    [
        "", "just words", "- a\n- list", "id: [", "a: b: c", "\0",
        "id: &x one\ntitle: *x", "id: !!python/object/apply:os.system ['ls']",
        "id: !!str one", "&a [*a]", "[" * 5000, "{a: " * 3000, "id: x\n---\nid: y",
        "a: " + "x" * 30_000, 'title: "\\UFFFFFFFF"', 'title: "\\U00110000"', "a: \ud800",
    ],
)  # fmt: skip
def test_a_file_that_is_no_strategy_is_refused(text: str) -> None:
    with pytest.raises(BadStrategy):
        read(text)


def test_a_rule_written_twice_is_refused() -> None:
    """YAML itself would keep the last one without a word."""
    text = write(made()) + "enter: dip\n"
    with pytest.raises(BadStrategy, match="enter.*twice"):
        read(text)
    inner = write(made()).replace("  slow: 200", "  slow: 200\n  slow: 20")
    with pytest.raises(BadStrategy, match="slow.*twice"):
        read(inner)


def test_a_file_means_what_a_person_reads() -> None:
    """In YAML `NO` is false, 010 is eight and 1:30 is ninety. Not here."""
    text = write(made(universe={"symbols": ["ON", "NO", "TRUE"]}))
    assert read(text).universe.symbols == ["NO", "ON", "TRUE"]
    assert read(text.replace("after_days: 20", "after_days: 010")).exit.after_days == 10
    with pytest.raises(BadStrategy, match="after_days"):
        read(text.replace("after_days: 20", "after_days: 1:30"))
    # A field that is left empty is not there.
    empty = write(made()).replace("rank_by: -rsi(close, 14)", "rank_by:")
    assert read(empty) == made(rank_by=None)


def test_a_strategy_cannot_be_changed_in_place() -> None:
    strategy = made()
    with pytest.raises(ValidationError):
        strategy.enter = "dip"
    with pytest.raises(ValidationError):
        strategy.exit.stop_percent = 50


def test_only_named_numbers_can_be_tuned() -> None:
    strategy = made()
    changed = with_params(strategy, slow=100)
    assert (changed.params, strategy.params) == (
        {"slow": 100, "oversold": 30}, {"slow": 200, "oversold": 30}
    )  # fmt: skip
    assert changed.enter == strategy.enter and with_params(strategy) == strategy
    for wrong in ({"fast": 5}, {"slow": -5}, {"slow": 100.5}, {"enter": 1}, {"slow": 5000}):
        with pytest.raises(BadStrategy):
            with_params(strategy, **wrong)


def test_the_look_back_is_the_longest_of_all_rules() -> None:
    assert look_back(made()) == 199
    assert look_back(with_params(made(), slow=30)) == formula.needs(formula.parse("rsi(close, 14)"))
    simple = {"params": {}, "signals": {}, "enter": "close > open", "rank_by": None}
    stop = simple | {"exit": {"after_days": 5}, "size": {"weight_percent": 10}}
    assert look_back(made(**stop)) == 0
    assert look_back(made(**stop | {"rank_by": "change(close, 60)"})) == 60
    assert look_back(made(**stop | {"exit": {"when": "close < lag(close, 9)"}})) == 9
    average = formula.needs(formula.parse(spec.STOP_RANGE))
    assert look_back(made(**stop | {"exit": {"stop_atr": 2}})) == average == 77
    steady = {"size": {"volatility_target_percent": 15}}
    assert look_back(made(**stop | steady)) == spec.VOLATILITY_DAYS


def test_on_which_days_purchases_are_chosen() -> None:
    friday, monday, tuesday = date(2024, 5, 31), date(2024, 6, 3), date(2024, 6, 4)
    assert all(spec.decides_on("day", d, friday) for d in (monday, tuesday))
    assert spec.decides_on("week", monday, friday) and not spec.decides_on("week", tuesday, monday)
    assert spec.decides_on("month", monday, friday)
    assert not spec.decides_on("month", friday, date(2024, 5, 30))
    # The same week number a year later, and a holiday on Monday.
    assert spec.decides_on("week", date(2024, 1, 2), date(2023, 1, 3))
    assert spec.decides_on("week", tuesday, friday)
    assert spec.decides_on("month", tuesday, None)


# In plain words


def test_every_function_has_its_sentence() -> None:
    assert set(say.SENTENCES) == set(formula.FUNCTIONS)
    assert set(say.PRICES) == set(formula.SCALES)
    for name in formula.FUNCTIONS:
        shape = {"xn": "change(close, 3), 20", "n": "20", "x": "change(close, 3)", "": ""}
        text = say.rule(f"{name}({shape[formula.FUNCTIONS[name].takes]}) > 0", {}, {})
        assert "20 days" in text or "n" not in formula.FUNCTIONS[name].takes
        assert "3 days" in text or "x" not in formula.FUNCTIONS[name].takes


def test_the_rules_read_as_sentences() -> None:
    assert say.plainly(made()) == [
        "Looks at the members of NIFTY50, as they were on each day, in India. Buys shares to keep "
        "and never sells short.",
        "“rising” means: the close is above the average of the close over 200 days [slow].",
        "“dip” means: the RSI of the close over 14 days is below 30 [oversold].",
        "Buys at the opening of the next trading day when “rising” and “dip”.",
        "When more shares fit than there are free places, the lowest value of the RSI of the close "
        "over 14 days comes first.",
        "Purchases are chosen after the close of every trading day.",
        "Sells at the opening of the next trading day when the close is above the average of the "
        "close over 20 days.",
        "Sells when the price falls 8% below the purchase price.",
        "Sells 20 days after the purchase.",
        "Each purchase is so large that 1% of the account is lost if the stop is hit.",
        "Holds at most 10 positions at a time, each worth at most 15% of the account when bought.",
        "Counts taxes and charges by the rule book.",
        "The broker's fee for an order was not given, so it counts as zero.",
        "Assumes that orders are filled 5 hundredths of a percent worse than the market shows, and "
        "trades at most 5% of a day's volume.",
        "Days are trading days.",
    ]


def test_brackets_stay_where_they_change_the_meaning() -> None:
    def words(text: str) -> str:
        return say.rule(text, {}, {})

    a = words("(close > open or price > 5) and volume_ratio(20) > 2")
    b = words("close > open or price > 5 and volume_ratio(20) > 2")
    assert a != b and a.startswith("(the close is above the opening price or ")
    assert words("not (close > open and price > 5)").startswith("it is not true that (")
    # Without a bracket "not" and "1 day before" would seem to reach over the "and".
    signals = {"up": "close > open", "cheap": "rsi(close, 14) < 30"}
    for text, said in {
        "not up and cheap": "(it is not true that “up”) and “cheap”",
        "lag(up, 1) and cheap": "(1 day before, “up”) and “cheap”",
        "up or not lag(cheap, 3)": "“up” or (it is not true that (3 days before, “cheap”))",
        "not (up and cheap)": "it is not true that (“up” and “cheap”)",
    }.items():
        assert say.rule(text, {}, signals) == said
    assert words("change(close, 5) - (weekday() - month()) > 0") != words(
        "change(close, 5) - weekday() - month() > 0"
    )
    assert words("lag(close > open, 1)") == "1 day before, (the close is above the opening price)"
    assert "the day itself included" in words("close >= highest(high, 20)")
    assert say.rule("lag(up, 2)", {}, {"up": "close > open"}) == "2 days before, “up”"
    # A number is never rounded in what a person confirms.
    assert words("change(close, 5) > 0.0125").endswith("0.0125")
    assert words("close * volume > 12500000").endswith("1,25,00,000")


def test_other_exits_sizes_and_costs_are_said_too() -> None:
    text = " ".join(say.plainly(made(
        universe={"symbols": ["INFY", "TCS"]}, rebalance="month", rank_by=None,
        exit={"stop_atr": 2, "stop_percent": 10, "target_percent": 25},
        size={"volatility_target_percent": 15}, params={}, signals={}, enter="close > open",
        costs={"broker": {"flat": 20, "depository": 15.93}, "slippage_bps": 0},
    )))  # fmt: skip
    for part in (
        "INFY, TCS", "first trading day of each month", "alphabet",
        "falls 2 times the average daily range (ATR over 14 days) below the purchase price",
        "the higher price counts", "rises 25% above the purchase price", "times 15%",
        "exactly at the price", "₹20 for each order, ₹15.93 for each name sold in a day",
    ):  # fmt: skip
        assert part in text, part
    future = " ".join(say.plainly(made(segment="future", size={"weight_percent": 10})))
    assert "futures" in future and "10% of the account" in future
    american = " ".join(say.plainly(made(market="US", universe={"symbols": ["AAPL"]},
                                         costs={"broker": {"per_share": "0.005"}})))  # fmt: skip
    assert "the United States" in american and "$0.005 for each share" in american
    assert "zero" not in american


def test_the_fees_in_words_are_the_fees_that_are_charged() -> None:
    """Against the bills of finance.charges, with every other charge at zero."""

    def fees(market: str, segment: str = "delivery", **broker: object) -> str:
        held = made(market=market, segment=segment, universe={"symbols": ["ONE"]},
                    costs={"broker": broker})  # fmt: skip
        [said] = [s for s in say.plainly(held) if s.startswith("Counts taxes")]
        return said.partition("the broker's fees: ")[2]

    def charged(quantity: int, **rates: object) -> Decimal:
        return charges.us("buy", 100, quantity, charges.UsRates(**rates)).total

    assert fees("IN", percent=0.03, most=20) == "0.03% of each order, but at most ₹20."
    assert charges.Plan(percent=0.03, most=20).fee(Decimal(10_000)) == 3
    assert charges.Plan(percent=0.03, most=20).fee(Decimal(1_000_000)) == 20
    assert fees("US", per_share="0.005", flat=1) == "$0.005 for each share, but at least $1."
    assert [charged(n, commission="0.005", least=1) for n in (10, 1000)] == [1, 5]
    assert fees("US", flat=1) == "$1 for each order."
    # A figure that is never used is never said.
    assert fees("IN", "future", flat=20, depository=15) == "₹20 for each order."
    assert fees("IN", percent=0, flat=20) == "₹20 for each order."
    assert fees("US", percent=0, depository=0, per_share=0) == "$0 for each share."


@pytest.mark.parametrize("name", ["strategy", "backtest", "practice", "quant"])
def test_a_service_package_loads_every_module_beside_it(name: str, tmp_path: Path) -> None:
    """The next jobs only add files."""
    source = Path(finbuzz.services.__file__).parent / name / "__init__.py"
    package = tmp_path / f"copy_of_{name}"
    package.mkdir()
    (package / "__init__.py").write_text(source.read_text())
    (package / "added_later.py").write_text("LOADED = True\n")
    found = importlib.util.spec_from_file_location(
        package.name, package / "__init__.py", submodule_search_locations=[str(package)]
    )
    module = importlib.util.module_from_spec(found)
    sys.modules[package.name] = module
    try:
        found.loader.exec_module(module)
        assert sys.modules[f"{package.name}.added_later"].LOADED
    finally:
        for held in [n for n in sys.modules if n.startswith(package.name)]:
            del sys.modules[held]

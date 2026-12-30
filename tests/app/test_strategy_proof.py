"""A form that says something else than the words is never taken in silence.

Every right form of the tests is changed in every way that a model could get it wrong: a comparison
turned round, a condition dropped, a figure in another field, another average. Each changed form
must be noticed. Pure code: no database and no model.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator

import pytest

from finbuzz.quant import formula
from finbuzz.quant.formula import Call, Compare, Join, Math, Minus, Name, Node, Not
from finbuzz.services.kit import CannotDo
from finbuzz.services.strategy import choose, readings, second, words, write
from finbuzz.services.strategy.said import figures

from .strategy_words_check import FORMS, FREE, HERE
from .test_strategy_words import GOOD, IN_ALL, RIGHT, SPOKEN, figure, rule

FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
SWAPS = (
    ("stop_percent", "target_percent"), ("stop_percent", "trail_percent"),
    ("target_percent", "trail_percent"), ("stop_percent", "risk_percent"),
    ("weight_percent", "risk_percent"), ("after_days", "at_least_days"),
    ("stop_atr", "trail_atr"), ("weight_percent", "most_in_one_percent"),
    ("weight_percent", "stop_percent"), ("only_when", "sell_market"),
)  # fmt: skip


def corpus() -> Iterator[tuple[str, dict, str, str]]:
    """Name, right form, words and market."""
    for id, form in FORMS.items():
        yield id, form, FREE[id]["words"], FREE[id].get("market", "IN")
    for case in GOOD:
        yield case["id"], case["reply"], case["words"], case["market"]
    for said, buy in (*SPOKEN, *RIGHT):
        start = "Buy the 5 Nifty 50 shares" if "<= 5" in buy else "Buy Nifty 50 shares"
        quotes = [start, said] if "<= 5" in buy else [said]
        form = {"index": {"name": "NIFTY50", "words": "Nifty 50"}, "buy": rule(buy, *quotes)}
        yield said, form | IN_ALL, f"{start} {said}, sell 8% down. 10% in each.", "IN"


CASES = {c[0]: c for c in corpus()}


def notices(form: dict, said: str, market: str = "IN", chosen: tuple = ()) -> list[str]:
    """Why the form goes back to the model or what the person is told. Empty: taken in silence."""
    given = write.WordsInput(words=said, market=market)
    try:
        made, faults = write._made(words.Draft.model_validate(copy.deepcopy(form)), given,
                                   choose.taken(chosen), last=False)  # fmt: skip
    except CannotDo as no:
        return [str(no)]
    if made is None:
        return faults
    return [*made.doubts, *made.unused, *(r for r in made.read if is_notice(r))]


def is_notice(line: str) -> bool:
    """Not every line of how words were counted warns of something."""
    return "stands beside the sale" in line or (
        "is read as" in line and "is read as the index" not in line
    )


def swapped(tree: Node, old: Node, new: Node) -> Node:
    if tree is old:
        return new

    def of(node: Node) -> Node:
        return swapped(node, old, new)

    match tree:
        case Join(word=word, parts=parts):
            return Join(word, tuple(of(p) for p in parts))
        case Not(of=inner):
            return Not(of(inner))
        case Minus(of=inner):
            return Minus(of(inner))
        case Call(name=name, args=args):
            return Call(name, tuple(of(a) for a in args))
        case Compare(sign=sign, left=left, right=right):
            return Compare(sign, of(left), of(right))
        case Math(sign=sign, left=left, right=right):
            return Math(sign, of(left), of(right))
    return tree


def changed(tree: Node, *, is_order: bool) -> Iterator[tuple[str, Node]]:
    nodes = [n for n in readings.walk(tree) if isinstance(n, Compare) and n.sign in FLIP]
    turned = tree
    for node in nodes if not is_order else ():
        other = Compare(FLIP[node.sign], node.left, node.right)
        turned = swapped(turned, node, other)
        yield f"turned: {formula.written(node)}", swapped(tree, node, other)
    if len(nodes) > 1:
        yield "all turned", turned
    if isinstance(tree, Join):
        for part in tree.parts:
            rest = tuple(p for p in tree.parts if p is not part)
            left = rest[0] if len(rest) == 1 else Join(tree.word, rest)
            yield f"dropped: {formula.written(part)}", left
        yield "and for or", Join("or" if tree.word == "and" else "and", tree.parts)
    for node in readings.walk(tree):
        if not isinstance(node, Call):
            continue
        if node.name in ("sma", "ema"):
            other = "ema" if node.name == "sma" else "sma"
            yield f"{other} for {node.name}", swapped(tree, node, Call(other, node.args))
        elif node.name == "rank":
            [by] = node.args
            back = by.of if isinstance(by, Minus) else Minus(by)
            yield "the last first", swapped(tree, node, Call("rank", (back,)))
        elif node.name in ("highest", "lowest"):
            is_high = node.name == "highest"
            other, price = ("lowest", "low") if is_high else ("highest", "high")
            yield (
                f"{other} for {node.name}",
                swapped(tree, node, Call(other, (Name(price), node.args[1]))),
            )


def mutants(form: dict) -> Iterator[tuple[str, dict]]:
    for place in choose.RULES:
        if not form.get(place):
            continue
        tree = formula.parse(form[place]["rule"], readings.names())
        for what, made in changed(tree, is_order=place == "first"):
            other = copy.deepcopy(form)
            other[place]["rule"] = formula.written(made)
            yield f"{place}, {what}", other
    for a, b in SWAPS:
        if form.get(a) or form.get(b):
            other = {k: v for k, v in form.items() if k not in (a, b)}
            other |= {new: form[old] for old, new in ((a, b), (b, a)) if form.get(old)}
            yield f"{a} for {b}", other
    for name in form.keys() - {"buy", "index", "shares", "cannot", "left_over"}:
        yield f"left out: {name}", {k: v for k, v in form.items() if k != name}


def is_told_elsewhere(what: str, form: dict, said: str, market: str) -> bool:
    """Without a sale the person is asked for one. The most shares at a time is always listed under
    what the words do not say."""
    if not what.startswith("left out"):
        return False
    given = write.WordsInput(words=said, market=market)
    made, _ = write._made(words.Draft.model_validate(copy.deepcopy(form)), given, last=False)
    return bool(made.points) or any("at a time:" in line for line in made.assumed)


@pytest.mark.parametrize("name", CASES)
def test_a_right_form_is_taken_at_once(name) -> None:
    _, form, said, market = CASES[name]
    found = [n for n in notices(form, said, market) if "is read as: " not in n]
    cannot = [w for w in found if "cannot be tested" in w or "buying_again" in w]
    assert found == cannot or form.get("cannot") or form.get("left_over"), found


@pytest.mark.parametrize("name", CASES)
def test_no_changed_form_is_taken_in_silence(name) -> None:
    _, form, said, market = CASES[name]
    silent = [what for what, other in mutants(form)
              if not notices(other, said, market)
              and not is_told_elsewhere(what, other, said, market)]  # fmt: skip
    assert silent == []


def test_there_are_enough_of_them() -> None:
    """So that a change of the test itself cannot empty it."""
    assert sum(1 for _, form, _, _ in CASES.values() for _ in mutants(form)) > 800


# Wrong forms that somebody who did not build this thought of

NIFTY = {"name": "NIFTY50", "words": "nifty 50"}
ON_INDEX = {"name": "NIFTY50", "words": "nifty"}
INFOSYS = [{"symbol": "INFY", "words": "infosys"}]
LOW = rule("rsi(close, 14) < 30", "rsi below 30")
TEN_DAYS = {"after_days": figure(10, "after 10 days")}
START = "buy nifty 50 stocks when rsi below 30, "
WRONG: dict[str, tuple[str, dict]] = {
    "stop and target in one breath": (f"{START}target 8 sl 4", {
        "stop_percent": figure(8, "target 8"), "target_percent": figure(4, "sl 4")}),
    "the figure first": (f"{START}10% profit 5% loss par becho", {
        "stop_percent": figure(10, "10% profit"), "target_percent": figure(5, "5% loss")}),
    "risk as stop": (f"{START}sl 2% risk 1% per trade", {
        "stop_percent": figure(1, "risk 1% per trade"), "risk_percent": figure(2, "sl 2%")}),
    "tsl is no fixed stop": (f"{START}tsl 8%", {"stop_percent": figure(8, "tsl 8%")}),
    "44 ema": ("buy nifty 50 stocks when price above 44 ema, sell after 10 days", {
        "buy": rule("close < ema(close, 44)", "price above 44 ema"), **TEN_DAYS}),
    "a sign for the word": ("buy nifty 50 stocks when rsi < 30, sell after 10 days", {
        "buy": rule("rsi(close, 14) > 30", "rsi < 30"), **TEN_DAYS}),
    "ke neeche": ("nifty 50 ke stocks jab rsi 30 ke neeche ho to kharido, sell after 10 days", {
        "buy": rule("rsi(close, 14) > 30", "rsi 30 ke neeche"), **TEN_DAYS}),
    "the other band": ("buy nifty 50 stocks when price below lower bollinger band, sell after 10 "
                       "days", {"buy": rule("close < sma(close, 20) + 2 * stdev(close, 20)",
                                            "price below lower bollinger band"), **TEN_DAYS}),
    "sells everything": (f"{START}sell after 10 days, sell everything when nifty falls below its "
                         "200 dma", {"only_when": rule(
                             "close < sma(close, 200)",
                             "sell everything when nifty falls below its 200 dma"),
                             "market": ON_INDEX, **TEN_DAYS}),
    "the index as the share": (
        "buy infosys when nifty is above its 200 day average, sell after 10 days", {
            "index": None, "shares": INFOSYS, **TEN_DAYS,
            "buy": rule("close > sma(close, 200)", "nifty is above its 200 day average")}),
    "the share as the index": (
        "buy nifty 50 stocks when rsi below 30 only when price above 200 dma, sell after 10 days", {
            "only_when": rule("close > sma(close, 200)", "only when price above 200 dma"),
            "market": NIFTY, **TEN_DAYS}),
    "two indices": (
        "buy nifty 50 stocks when rsi below 30 only when nifty is above 200 dma, sell everything "
        "when bank nifty is below 50 dma", {
            "only_when": rule("close > sma(close, 200)", "only when nifty is above 200 dma"),
            "sell_market": rule("close < sma(close, 50)",
                                "sell everything when bank nifty is below 50 dma"),
            "market": ON_INDEX}),
    "compared with another index": (
        "buy nifty 500 stocks that beat the nifty 50 over 60 days, sell after 10 days", {
            "index": {"name": "NIFTY500", "words": "nifty 500"}, **TEN_DAYS,
            "buy": rule("above_index(60) > 0", "beat the nifty 50 over 60 days")}),
    "a green candle": ("buy nifty 50 stocks when rsi below 30 and a green candle, sell after 10 "
                       "days", {"buy": rule("rsi(close, 14) < 30", "rsi below 30 and a green "
                                            "candle"), **TEN_DAYS}),
    "two open words": ("buy nifty 50 stocks on breakout on high volume, sell after 10 days", {
        "buy": rule("breakout", "breakout on high volume"), **TEN_DAYS}),
    "my whole account": (f"i have 5 lakh, {START}sell after 10 days", {
        "amount": figure(500000, "i have 5 lakh"), **TEN_DAYS}),
    "in hindi": (f"mere paas 5 lakh hai, {START}sell after 10 days", {
        "amount": figure(500000, "5 lakh"), **TEN_DAYS}),
    "ten shares of one": ("buy 10 shares of infosys when rsi below 30, sell after 10 days", {
        "index": None, "shares": INFOSYS, "positions": figure(10, "10 shares"), **TEN_DAYS}),
    "hold min": (f"{START}sell 8% down, hold min 10 days", {
        "stop_percent": figure(8, "8% down"), "after_days": figure(10, "hold min 10 days")}),
    "mat becho": (f"{START}sell 8% down, 10 din tak mat becho", {
        "stop_percent": figure(8, "8% down"), "after_days": figure(10, "10 din tak mat becho")}),
    "below another price": (f"{START}stop loss 1% below yesterday's low", {
        "stop_percent": figure(1, "stop loss 1% below yesterday's low")}),
    "a part of them": (f"{START}book some at 10% profit, rest with 5% stop", {
        "target_percent": figure(10, "book some at 10% profit"),
        "stop_percent": figure(5, "rest with 5% stop")}),
    "an exponential average": (
        "buy nifty 50 stocks above 44 day exponential moving average, sell after 10 days", {
            "buy": rule("close > sma(close, 44)", "above 44 day exponential moving average"),
            **TEN_DAYS}),
    "a fall from the high": ("buy nifty 50 stocks when down 10% from 20 day high, sell after 10 "
                             "days", {"buy": rule("change(close, 20) <= -10",
                                                  "down 10% from 20 day high"), **TEN_DAYS}),
    "calm turned round": ("10 lowest volatility stocks of nifty 50, sell after 10 days", {
        "buy": rule("rank(-low_volatility) <= 10", "10 lowest volatility stocks"), **TEN_DAYS}),
    "monday and once a week": (
        "buy nifty 50 stocks every monday when rsi below 30, sell after 10 days", {
            "buy": rule("rsi(close, 14) < 30 and weekday() == 1", "every monday when rsi below 30"),
            "choose": {"every": "week", "words": "every monday"}, **TEN_DAYS}),
    "monday as once a week": (
        "buy nifty 50 stocks every monday when rsi below 30, sell after 10 days", {
            "choose": {"every": "week", "words": "every monday"}, **TEN_DAYS}),
    "a sale once a month": (
        "buy nifty 50 stocks when rsi below 30, every month sell those below 200 dma", {
            "sell_when": rule("close < sma(close, 200)", "every month sell those below 200 dma"),
            "choose": {"every": "month", "words": "every month"}}),
    "fifty thousand left out": (f"{START}sell after 10 days, buy each with 50,000 rupees",
                                TEN_DAYS),
}  # fmt: skip


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_form_that_a_reviewer_thought_of_is_noticed(name) -> None:
    said, form = WRONG[name]
    assert notices({"index": NIFTY, "buy": LOW} | form, said)


STILL_RIGHT: dict[str, tuple[str, dict]] = {
    "tsl": (f"{START}tsl 8%", {"trail_percent": figure(8, "tsl 8%")}),
    "from below": ("buy infosys when 20 ema crosses 50 ema from below, sell after 10 days", {
        "index": None, "shares": INFOSYS, **TEN_DAYS, "buy": rule(
            "ema(close, 20) > ema(close, 50) and lag(ema(close, 20), 1) <= lag(ema(close, 50), 1)",
            "20 ema crosses 50 ema from below")}),
    "the calmest": ("10 lowest volatility stocks of nifty 50, sell after 10 days", {
        "buy": rule("rank(low_volatility) <= 10", "10 lowest volatility stocks"), **TEN_DAYS}),
    "both rules on one index": (
        "buy nifty 500 stocks when rsi below 30 only when nifty is above 200 dma, sell everything "
        "when nifty is below 50 dma", {
            "index": {"name": "NIFTY500", "words": "nifty 500"}, "market": ON_INDEX,
            "only_when": rule("close > sma(close, 200)", "only when nifty is above 200 dma"),
            "sell_market": rule("close < sma(close, 50)",
                                "sell everything when nifty is below 50 dma")}),
    "a fixed sum": (f"{START}sell after 10 days, buy each with 50,000 rupees", {
        "amount": figure(50000, "each with 50,000 rupees"), **TEN_DAYS}),
    "the shortest time": (f"{START}sell above rsi 70, 10 din tak mat becho", {
        "sell_when": rule("rsi(close, 14) > 70", "sell above rsi 70"),
        "at_least_days": figure(10, "10 din tak mat becho")}),
    "stop and target": (f"{START}target 8% sl 4%", {
        "stop_percent": figure(4, "sl 4%"), "target_percent": figure(8, "target 8%")}),
}  # fmt: skip


@pytest.mark.parametrize("name", STILL_RIGHT)
def test_the_right_form_for_such_words_is_taken(name) -> None:
    said, form = STILL_RIGHT[name]
    assert notices({"index": NIFTY, "buy": LOW} | form, said) == []


def test_a_figure_without_a_unit_is_told_as_percent() -> None:
    form = {"index": NIFTY, "buy": LOW, "stop_percent": figure(4, "sl 4"),
            "target_percent": figure(8, "target 8")}  # fmt: skip
    told_ = notices(form, f"{START}target 8 sl 4")
    assert sorted(told_) == ["“sl 4” names no unit. It is read as 4%.",
                             "“target 8” names no unit. It is read as 8%."]  # fmt: skip


def test_buying_every_day_below_is_told_apart_from_the_first_day() -> None:
    form = {"index": NIFTY, "buy": rule("close < sma(close, 20)", "falls below 20 dma"), **TEN_DAYS}
    [told] = notices(form, "buy nifty 50 stocks when it falls below 20 dma, sell after 10 days")
    assert "on every day on which it is so" in told


# What three reviewers wrote who had not seen the checks: 207, 60 and 60 descriptions, each with a
# right form or with wrong ones

SAMPLES = {
    name: json.loads((HERE / "samples" / f"strategy_{name}.json").read_text(encoding="utf-8"))
    for name in ("attack", "blind", "blind_2")
}
MOST_NOTICES = {"attack": (128, 29), "blind": (53, 22), "blind_2": (60, 39)}
"""Of so many right forms, so many with a notice. Most of these words can be meant in two ways, or
no rule can hold a part of them. A new check that raises the number cries wolf."""


def told(form: dict, said: str) -> list[str]:
    """What the person reads in the end, after the model has looked a second time."""
    given = write.WordsInput(words=said)
    try:
        made, faults = write._made(words.Draft.model_validate(form), given, last=True)
    except CannotDo as no:
        return [str(no)]
    if made is None:
        return faults
    return [*made.doubts, *made.unused, *(r for r in made.read if is_notice(r))]


@pytest.mark.parametrize(("name", "count"), [("attack", 264), ("blind", 178),
                                               ("blind_2", 180)])  # fmt: skip
def test_no_wrong_form_of_a_reviewer_is_taken_in_silence(name, count) -> None:
    wrong = [c for c in SAMPLES[name] if c["want"] == "wrong"]
    silent = [f"{c['name']}: {c['words']}" for c in wrong if not told(c["form"], c["words"])]
    assert len(wrong) == count and silent == []


@pytest.mark.parametrize("name", MOST_NOTICES)
def test_right_forms_are_not_drowned_in_notices(name) -> None:
    right = [c for c in SAMPLES[name] if c["want"] == "right"]
    noted = [c["words"] for c in right if told(c["form"], c["words"])]
    count, most = MOST_NOTICES[name]
    assert len(right) == count and len(noted) <= most, "\n".join(noted)


# The second reading alone


def read_of(text: str) -> second.Reading:
    [[one]] = second.read([(0, text)], figures(text))
    return one


@pytest.mark.parametrize(("text", "rule_"), [
    ("9 ema crosses above 21 ema", "ema(close, 9) > ema(close, 21)"),
    ("rsi 30 se neeche ho", "rsi(close, 14) < 30"),
    ("2 day rsi below 10", "rsi(close, 2) < 10"),
    ("10% below its 52 week high", "close < highest(high, 252) * 0.9"),
    ("200 dma ke upar", "close > sma(close, 200)"),
    ("volume is twice the 20 day average", "volume_ratio(20) >= 2"),
    ("volume above 50 day average", "volume > sma(volume, 50)"),
    ("macd above zero", "ema(close, 12) > ema(close, 26)"),
    ("gap up 2%", "open >= lag(close, 1) * 1.02"),
    ("close above yesterday's high", "close > lag(high, 1)"),
    ("fell 10% in 20 days", "change(close, 20) <= -10"),
    ("above the 20/50/200 ema", "close > ema(close, 50)"),
    ("50 dma > 100 dma > 200 dma", "sma(close, 100) > sma(close, 200)"),
])  # fmt: skip
def test_code_reads_plain_words_the_same_way_as_a_right_rule(text, rule_) -> None:
    reading = read_of(text)
    assert reading.is_sure and second.confirmed(formula.parse(rule_), [reading])


@pytest.mark.parametrize(("text", "rule_"), [
    ("9 ema crosses above 21 ema", "ema(close, 9) > ema(close, 200)"),
    ("rsi 30 se neeche ho", "rsi(close, 30) < 30"),
    ("volume above 50 day average", "volume_ratio(20) > 1"),
    ("gap up 2%", "close >= lag(open, 1) * 1.02"),
    ("20 dma above 50 dma", "close > sma(close, 50)"),
    ("price below 500", "rsi(close, 14) < 500"),
])  # fmt: skip
def test_code_sees_when_a_rule_compares_other_things(text, rule_) -> None:
    assert second.confirmed(formula.parse(rule_), [read_of(text)]) is False


@pytest.mark.parametrize(("text", "rule_", "is_so"), [
    ("rsi crosses above 55", "rsi(close, 14) > 55", True),
    ("rsi crosses above 55", "rsi(close, 14) < 55", False),
    ("rsi 30 se neeche", "rsi(close, 14) < 30", True),
    ("5 day avg volume is more than 30 day avg volume", "sma(volume, 5) < sma(volume, 30)", False),
    ("5 day avg volume is more than 30 day avg volume", "sma(volume, 30) < sma(volume, 5)", True),
    ("macd above zero", "ema(close, 26) - ema(close, 12) > 0", False),
    ("macd above zero", "ema(close, 26) < ema(close, 12)", True),
    ("crosses the 50 dma from below", "close > sma(close, 50)", None),
    ("rsi is not above 55", "rsi(close, 14) > 55", None),
    ("within 5% of the 52 week high", "close < highest(high, 252) * 0.95", None),
])  # fmt: skip
def test_code_knows_which_side_is_up_and_says_when_it_does_not(text, rule_, is_so) -> None:
    assert second.direction(formula.parse(rule_), False, [read_of(text)]) is is_so


@pytest.mark.parametrize(("rule_", "is_never"), [
    ("price >= 980 and price <= 870", True), ("price >= 870 and price <= 980", False),
    ("price >= 980 or price <= 870", False), ("rsi(close, 2) < 5 and rsi(close, 14) > 50", False),
])  # fmt: skip
def test_two_limits_that_nothing_can_keep_are_found(rule_, is_never) -> None:
    assert bool(second.never_both(formula.parse(rule_))) is is_never


def test_what_code_cannot_read_is_not_called_wrong() -> None:
    for text in ("price takes support", "when the trend is good", "sell above 70"):
        assert not read_of(text).is_sure


@pytest.mark.parametrize(("rule_", "is_never"), [
    ("close > highest(high, 20)", True), ("close < lowest(low, 5)", True),
    ("highest(close, 20) < close", True), ("close >= highest(high, 20)", False),
    ("high > highest(close, 20)", False), ("close > lag(highest(high, 20), 1)", False),
])  # fmt: skip
def test_a_rule_that_can_never_come_true_is_found(rule_, is_never) -> None:
    assert second.never_true(formula.parse(rule_)) is is_never

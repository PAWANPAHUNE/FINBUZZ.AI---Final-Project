"""A strategy in plain English, put together by code from fixed sentences.

This is what a person reads and confirms. No model writes any of it, so it says what the rules do
and not what somebody meant.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from finbuzz.data.symbols import INDICES
from finbuzz.quant import formula
from finbuzz.quant.formula import (
    FUNCTIONS,
    Call,
    Compare,
    Join,
    Math,
    Minus,
    Name,
    Node,
    Not,
    Number,
)  # fmt: skip
from finbuzz.quant.spec import VOLATILITY_DAYS, Strategy, index_of
from finbuzz.services.words import grouped, many

PRICES = {
    "open": "the opening price", "high": "the highest price of the day",
    "low": "the lowest price of the day", "close": "the close",
    "volume": "the volume", "price": "the real price at the close",
}  # fmt: skip
SENTENCES = {
    "lag": "{x} {days} before",
    "sma": "the average of {x} over {days}",
    "ema": "the smoothed average (EMA) of {x} over {days}",
    "rsi": "the RSI of {x} over {days}",
    "atr": "the average daily range (ATR) over {days}",
    "highest": "the highest value of {x} over {days}, the day itself included",
    "lowest": "the lowest value of {x} over {days}, the day itself included",
    "stdev": "the standard deviation of {x} over {days}",
    "change": "the change of {x} over {days} in percent",
    "volume_ratio": "the volume divided by the average volume of the {days} before",
    "zscore": "the distance of {x} from its average over {days}, in standard deviations",
    "rank": "the place of the share by {x} among the members of the day, 1 for the highest,",
    "above_index": "the change of the close over {days} minus that of {index}, in percentage "
    "points,",
    "weekday": "the day of the week (1 is Monday)",
    "month": "the month (1 is January)",
}
SIGNS = {
    "<": "is below", "<=": "is at or below", ">": "is above", ">=": "is at or above",
    "==": "equals", "!=": "is not",
    "+": "plus", "-": "minus", "*": "times", "/": "divided by",
}  # fmt: skip
CHOSEN = {
    "day": "every trading day", "week": "the first trading day of each week",
    "month": "the first trading day of each month",
}  # fmt: skip


def called(name: str) -> str:
    """The name of a rule of the person as words: “golden cross”, not golden_cross."""
    return f"“{name.replace('_', ' ')}”"


def number(value: float) -> str:
    """As people in India write it, and never rounded."""
    return grouped(value, 0) if value == int(value) else formula.figure(value)


def rule(
    text: str, params: Mapping[str, float], signals: Mapping[str, str], index: str = "the index"
) -> str:  # fmt: skip
    """One formula in words. `[slow]` after a number is its name in the strategy."""
    tree = formula.parse(formula.tidy(text), {*params, *signals})
    return _Words(params, signals, index).of(tree)


class _Words:
    def __init__(self, params: Mapping[str, float], signals: Mapping[str, str], index: str) -> None:
        self._params, self._signals, self._index = params, signals, index

    def of(self, node: Node) -> str:
        match node:
            case Number(value=value):
                return number(value)
            case Name(name=name) if name in self._params:
                return f"{number(self._params[name])} [{name}]"
            case Name(name=name):
                return PRICES.get(name) or called(name)
            case Minus(of=of):
                return f"minus {self._whole(of)}"
            case Not(of=of):
                return f"it is not true that {self._whole(of)}"
            case Join(word=word, parts=parts):
                # "not" and "1 day before" would seem to reach over the next "and".
                return f" {word} ".join(
                    self.of(p) if isinstance(p, (Name, Compare)) else f"({self.of(p)})"
                    for p in parts
                )
            case Compare(sign=sign, left=a, right=b):
                return f"{self.of(a)} {SIGNS[sign]} {self.of(b)}"
            case Math(sign=sign, left=a, right=b):
                return f"{self._part(a)} {SIGNS[sign]} {self._part(b)}"
            case Call():
                return self._call(node)
        raise TypeError(node)

    def _whole(self, node: Node) -> str:
        """In brackets unless it is a single name, so that nobody can read it another way."""
        return self.of(node) if isinstance(node, (Name, Number)) else f"({self.of(node)})"

    def _part(self, node: Node) -> str:
        plain = isinstance(node, Call) and FUNCTIONS[node.name].takes == ""
        return self.of(node) if plain else self._whole(node)

    def _call(self, node: Call) -> str:
        takes, said = FUNCTIONS[node.name].takes, {"index": self._index}
        if takes.endswith("n"):
            days = formula.period(node, self._params)
            named = f" [{node.args[-1].name}]" if isinstance(node.args[-1], Name) else ""
            said["days"] = many(days, "day") + named
        if takes.startswith("x"):
            said["x"] = self._whole(node.args[0])
            held = {n: formula.check(t, self._params, self._signals).rule
                    for n, t in self._signals.items()}  # fmt: skip
            x = node.args[0]
            if isinstance(x, (Compare, Not, Join)) or (isinstance(x, Name) and held.get(x.name)):
                return f"{said['days']} before, {said['x']}"
        return SENTENCES[node.name].format(**said)


def plainly(strategy: Strategy) -> list[str]:
    """The whole strategy, one sentence for each thing it does. Nothing of it is left out."""
    return [text for _, text in parts(strategy)]


def parts(strategy: Strategy) -> list[tuple[str, str]]:
    """The same sentences, each with the part of the strategy that it is about."""

    index = named(index_of(strategy))

    def words(text: str) -> str:
        return rule(text, strategy.params, strategy.signals, index)

    held = [
        ("universe", _universe(strategy)),
        *(
            (f"signals.{name}", f"{called(name)} means: {words(text)}.")
            for name, text in strategy.signals.items()
        ),
        ("enter", f"Buys at the opening of the next trading day when {words(strategy.enter)}."),
    ]
    if strategy.only_when:
        told = f"Buys only when, read on {index} alone, {words(strategy.only_when)}."
        held.append(("only_when", told))
    return [
        *held,
        ("rank_by", _order(strategy, words)),
        (
            "rebalance",
            f"Purchases are chosen after the close of {CHOSEN[strategy.rebalance]}.",
        ),
        *(("exit", text) for text in _exits(strategy, words, index)),
        ("size", _size(strategy)),
        (
            "limits",
            f"Holds at most {many(strategy.limits.positions, 'position')} at a time, each worth "
            f"at most {number(strategy.limits.most_in_one_percent)}% of the account when bought.",
        ),
        *(("costs", text) for text in _costs(strategy)),
        ("", "Days are trading days."),
    ]


def named(index: str) -> str:
    return f"the {INDICES[index][0]}" if index in INDICES else index


def _universe(strategy: Strategy) -> str:
    held, land = strategy.universe, {"IN": "India", "US": "the United States"}[strategy.market]
    if held.index:
        looks = f"the members of {held.index}, as they were on each day, in {land}"
    else:
        looks = f"{', '.join(held.symbols)}, in {land}"
    buys = "futures on them in whole lots" if strategy.segment == "future" else "shares to keep"
    return f"Looks at {looks}. Buys {buys} and never sells short."


def _order(strategy: Strategy, words) -> str:
    start = "When more shares fit than there are free places, "
    if strategy.rank_by is None:
        return f"{start}they are taken by the alphabet."
    tree = formula.parse(strategy.rank_by, {*strategy.params, *strategy.signals})
    if isinstance(tree, Minus):
        return f"{start}the lowest value of {words(formula.written(tree.of))} comes first."
    return f"{start}the highest value of {words(strategy.rank_by)} comes first."


def _exits(strategy: Strategy, words, index: str) -> list[str]:
    held, made = strategy.exit, []
    if held.when:
        made.append(f"Sells at the opening of the next trading day when {words(held.when)}.")
    if held.when_market:
        made.append("Sells everything at the opening of the next trading day when, read on "
                    f"{index} alone, {words(held.when_market)}.")  # fmt: skip
    if held.stop_percent:
        made.append(f"Sells when the price falls {number(held.stop_percent)}% below the purchase "
                    "price.")  # fmt: skip
    if held.stop_atr:
        made.append(f"Sells when the price falls {number(held.stop_atr)} times the average daily "
                    "range (ATR over 14 days) below the purchase price.")  # fmt: skip
    below = [f"{number(held.trail_percent)}%"] if held.trail_percent else []
    if held.trail_atr:
        below.append(f"{number(held.trail_atr)} times the average daily range (ATR over 14 days "
                     "before the purchase)")  # fmt: skip
    for far in below:
        made.append(f"Sells when the price falls {far} below the highest close since the "
                    "purchase. The price paid counts as the first high, and this stop never goes "
                    "down.")  # fmt: skip
    if (stops := len(held.stops)) > 1:
        made.append(f"Of these {'two ' if stops == 2 else ''}stops the higher price counts.")
    if held.target_percent:
        made.append(f"Sells when the price rises {number(held.target_percent)}% above the "
                    "purchase price.")  # fmt: skip
    if held.after_days:
        made.append(f"Sells {many(held.after_days, 'day')} after the purchase.")
    if held.at_least_days:
        made.append(f"Sells at the earliest {many(held.at_least_days, 'day')} after the purchase, "
                    "except at a stop. A reason to sell must be true on that day or later: "
                    "one that comes and goes before it, such as a crossing, sells "
                    "nothing.")  # fmt: skip
    return made


def _size(strategy: Strategy) -> str:
    held = strategy.size
    if held.amount:
        return f"Each purchase takes {_money(strategy, held.amount)}, in whole shares."
    if held.risk_percent:
        return (f"Each purchase is so large that {number(held.risk_percent)}% of the account is "
                "lost if the stop is hit.")  # fmt: skip
    if held.weight_percent:
        return f"Each purchase takes {number(held.weight_percent)}% of the account."
    return (
        f"Each purchase takes 100% of the account times {number(held.volatility_target_percent)}% "
        f"divided by the share's own yearly volatility over {VOLATILITY_DAYS} days: calm shares "
        "get more, wild ones less."
    )


def _money(strategy: Strategy, value: float) -> str:
    return f"{'$' if strategy.market == 'US' else '₹'}{number(value)}"


def _fees(strategy: Strategy) -> list[str]:
    """What finance.charges takes of the broker's plan, and nothing that it leaves out."""
    broker = strategy.costs.broker
    if broker is None:
        return []

    def money(value: Decimal) -> str:
        return _money(strategy, float(value))

    fees = []
    if strategy.market == "US" and broker.per_share is not None:
        least = f", but at least {money(broker.flat)}" if broker.flat else ""
        fees.append(f"{money(broker.per_share)} for each share{least}")
    elif broker.flat is not None:
        fees.append(f"{money(broker.flat)} for each order")
    elif strategy.market == "IN" and broker.percent is not None:
        most = "" if broker.most is None else f", but at most {money(broker.most)}"
        fees.append(f"{number(float(broker.percent))}% of each order{most}")
    if strategy.market == "IN" and strategy.segment == "delivery" and broker.depository is not None:
        fees.append(f"{money(broker.depository)} for each name sold in a day")
    return fees


def _costs(strategy: Strategy) -> list[str]:
    held, broker, fees = strategy.costs, strategy.costs.broker, _fees(strategy)
    made = ["Counts taxes and charges by the rule book"
            + (f", and the broker's fees: {', '.join(fees)}." if fees else ".")]  # fmt: skip
    if broker is None or not broker.told(strategy.market):
        made.append("The broker's fee for an order was not given, so it counts as zero.")
    slips = (f"{number(held.slippage_bps)} hundredths of a percent worse than the market shows"
             if held.slippage_bps else "exactly at the price the market shows")  # fmt: skip
    made.append(f"Assumes that orders are filled {slips}, and trades at most "
                f"{number(held.most_of_volume_percent)}% of a day's volume.")  # fmt: skip
    return made

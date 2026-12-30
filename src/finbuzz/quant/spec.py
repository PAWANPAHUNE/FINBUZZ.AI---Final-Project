"""One strategy: a file of data, never code. The same file is tested and practised with.

`read` takes the text and `write` gives it back. Everything is checked while reading, so every
rule of a `Strategy` that exists can be worked out. `digest` is its fingerprint: the same rules,
whatever the spaces, give the same one.

Example:
    id: dip-in-a-rise
    title: Dips in a rising share
    market: IN                # IN or US
    segment: delivery         # delivery, or future for India
    universe:
      index: NIFTY50          # or symbols: [INFY, TCS]
    params:                   # named numbers, the only thing that tuning may change
      slow: 200
      oversold: 30
    signals:                  # named rules, to be used below
      rising: close > sma(close, slow)
    enter: rising and rsi(close, 14) < oversold
    rank_by: -rsi(close, 14)  # the highest is bought first
    exit:                     # at least one; the first that comes true sells
      when: close < sma(close, slow) * 0.97
      stop_percent: 8         # or stop_atr: 2.5
      target_percent: 25
      after_days: 20          # trading days
    size:                     # exactly one, see Size
      risk_percent: 1
    limits:
      positions: 10
      most_in_one_percent: 15
    rebalance: day            # how often purchases are chosen: day, week or month
    costs:
      broker: {flat: 20}
      slippage_bps: 5         # hundredths of a percent
      most_of_volume_percent: 5


All percentages are percent: 8 means 8%.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from finbuzz.data.found import Problem
from finbuzz.data.symbols import INDICES, clean
from finbuzz.quant import formula
from finbuzz.quant.formula import BadFormula
from finbuzz.services.kit import CannotDo
from finbuzz.services.risk.rates import Broker, fits_market

MOST_TEXT = 20_000
MOST_DEPTH = 6
MOST_NAMES = 30
STOP_RANGE = "atr(14)"
"""The average daily range that `exit.stop_atr` and `exit.trail_atr` count in."""
VOLATILITY_DAYS = 20
"""Daily changes behind `size.volatility_target_percent`, as in the service Size by volatility."""

MARKET_INDEX = {"IN": "NIFTY50", "US": "SP500"}
"""What shares are compared with when the strategy names no index."""
NO_MEMBERS = frozenset({"INDIAVIX", "VIX"})

Rebalance = Literal["day", "week", "month"]
Percent = Annotated[float, Field(gt=0, le=100)]
Rule = Annotated[str, AfterValidator(formula.tidy)]


class BadStrategy(ValueError):
    """`faults` holds every place in the file and what is wrong there, in plain words."""

    def __init__(self, faults: list[tuple[str, str]]) -> None:
        super().__init__(". ".join(f"{place}: {what}" if place else what for place, what in faults))
        self.faults = faults


class _Fixed(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )

    def _given(self) -> set[str]:
        return {n for n in type(self).model_fields if getattr(self, n) not in (None, [])}


def _symbol(text: str) -> str:
    try:
        return clean(text)
    except Problem as problem:
        raise ValueError(problem.reason) from None


def _index(text: str) -> str:
    return _symbol(text.replace("&", ""))  # S&P 500 is SP500 here.


class Universe(_Fixed):
    """The shares that may be bought. Of an index, always its members of that day."""

    index: Annotated[str, AfterValidator(_index)] | None = None
    symbols: list[Annotated[str, AfterValidator(_symbol)]] = Field([], max_length=500)

    @field_validator("symbols")
    @classmethod
    def _once(cls, held: list[str]) -> list[str]:
        return sorted(set(held))

    @model_validator(mode="after")
    def _one(self) -> Self:
        if len(self._given()) != 1:
            raise ValueError("name an index or a list of symbols, one of the two")
        return self


class Exit(_Fixed):
    """The first one that comes true sells. With several stops the highest price counts."""

    when: Rule | None = None
    when_market: Rule | None = None
    """Read on the index alone (see Strategy.only_when). When it is true everything is sold."""
    stop_atr: Annotated[float, Field(gt=0, le=50)] | None = None
    """So many average daily ranges (STOP_RANGE on the day of the signal) below the purchase."""
    stop_percent: Annotated[float, Field(gt=0, lt=100)] | None = None
    trail_atr: Annotated[float, Field(gt=0, le=50)] | None = None
    """A stop that follows: the same ranges below the highest close since the purchase, where the
    price paid counts as the first one. So it never falls."""
    trail_percent: Annotated[float, Field(gt=0, lt=100)] | None = None
    target_percent: Annotated[float, Field(gt=0, le=10_000)] | None = None
    after_days: Annotated[int, Field(ge=1, le=formula.MOST_LOOK_BACK)] | None = None
    """Trading days after the purchase."""
    at_least_days: Annotated[int, Field(ge=1, le=formula.MOST_LOOK_BACK)] | None = None
    """No sale before so many trading days after the purchase, except at a stop."""

    @property
    def ranges(self) -> bool:
        """Whether a stop counts in average daily ranges."""
        return bool(self.stop_atr or self.trail_atr)

    @property
    def stops(self) -> list[str]:
        return [n for n in ("stop_percent", "stop_atr", "trail_percent", "trail_atr")
                if getattr(self, n)]  # fmt: skip

    @model_validator(mode="after")
    def _some(self) -> Self:
        given = self._given() - {"at_least_days"}
        if not given:
            raise ValueError("say when to sell: when, when_market, a stop (stop_atr, stop_percent, "
                             "trail_atr, trail_percent), target_percent or after_days")  # fmt: skip
        if self.at_least_days:
            if self.after_days and self.after_days < self.at_least_days:
                raise ValueError("after_days sells before at_least_days are over")
            if not given & {"when", "when_market", "target_percent"}:
                raise ValueError("at_least_days holds back when, when_market and target_percent, "
                                 "and none of them is there")  # fmt: skip
        return self


class Size(_Fixed):
    """How much one purchase takes, in percent of the account's value on that day, or a sum."""

    risk_percent: Percent | None = None
    """What is lost, charges included, if the stop is hit."""
    weight_percent: Percent | None = None
    volatility_target_percent: Percent | None = None
    """The weight is 100 x this / the share's own yearly volatility over VOLATILITY_DAYS."""
    amount: Annotated[float, Field(gt=0, le=1e12)] | None = None
    """Money for each purchase, in rupees or for US shares dollars. The only one that does not grow
    and shrink with the account."""

    @model_validator(mode="after")
    def _one(self) -> Self:
        if len(self._given()) != 1:
            raise ValueError("choose exactly one of risk_percent, weight_percent, "
                             "volatility_target_percent and amount")  # fmt: skip
        return self


class Limits(_Fixed):
    positions: int = Field(ge=1, le=500)
    most_in_one_percent: Percent


class Costs(_Fixed):
    broker: Broker | None = None
    slippage_bps: float = Field(5, ge=0, le=1000)
    """Hundredths of a percent by which each market and stop order fills worse."""
    most_of_volume_percent: Percent = 5

    @field_validator("broker")
    @classmethod
    def _empty(cls, held: Broker | None) -> Broker | None:
        """A plan without any figure is no plan."""
        return held if held and any(v is not None for _, v in held) else None


class Strategy(_Fixed):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,59}$")
    """Small letters, digits and hyphens. Tries are counted together under it."""
    title: str = Field(pattern=r"^[^\x00-\x1f\x7f]{1,120}$")
    market: Literal["IN", "US"]
    segment: Literal["delivery", "future"] = "delivery"
    universe: Universe
    params: dict[str, float] = Field({}, max_length=MOST_NAMES)
    signals: dict[str, Rule] = Field({}, max_length=MOST_NAMES)
    enter: Rule
    """Read after the close of a day; it buys at the next opening at the earliest."""
    rank_by: Rule | None = None
    """The highest first when there are more shares than places. Equal ones by the alphabet."""
    only_when: Rule | None = None
    """A rule read on the index alone, on the same evening as `enter`. When it is not true nothing
    is bought. Of an index only the closes are known here."""
    market_index: Annotated[str, AfterValidator(_index)] | None = None
    """The index that only_when, exit.when_market and above_index read. Without it: index_of."""
    exit: Exit
    size: Size
    limits: Limits
    rebalance: Rebalance = "day"
    """How often purchases are chosen (see decides_on). Sales are looked at every day."""
    costs: Costs = Costs()

    @model_validator(mode="after")
    def _fits(self) -> Self:
        if faults := [*self._names(), *self._rules(), *self._market(), *self._size()]:
            raise BadStrategy(faults)
        return self

    def rules(self) -> dict[str, str]:
        """Every formula by its place in the file, apart from the signals."""
        held = {"enter": self.enter, "exit.when": self.exit.when, "rank_by": self.rank_by}
        return {place: text for place, text in held.items() if text is not None}

    def market_rules(self) -> dict[str, str]:
        """Those that are read on the index alone."""
        held = {"only_when": self.only_when, "exit.when_market": self.exit.when_market}
        return {place: text for place, text in held.items() if text is not None}

    def _names(self) -> Iterator[tuple[str, str]]:
        for kind, held in (("params", self.params), ("signals", self.signals)):
            for name in held:
                if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", name):
                    yield f"{kind}.{name}", "a name has small letters, digits and _ only"
                elif name in formula.TAKEN or (kind == "params" and name in self.signals):
                    yield f"{kind}.{name}", "this name is already used for something else"
        used = set().union(*(formula.uses(t) for t in (
            *self.rules().values(), *self.market_rules().values(), *self.signals.values()
        )))  # fmt: skip
        for name in self.params.keys() - used:
            yield f"params.{name}", "no rule uses this number"
        for name in self.signals.keys() - used:
            yield f"signals.{name}", "no rule uses this signal"

    def _rules(self) -> Iterator[tuple[str, str]]:
        for place, text in {**{f"signals.{n}": t for n, t in self.signals.items()},
                            **self.rules(), **self.market_rules()}.items():  # fmt: skip
            try:
                kind = formula.check(text, self.params, self.signals)
            except BadFormula as problem:
                yield place, str(problem)
                continue
            if place in ("enter", "exit.when", *self.market_rules()) and not kind.rule:
                yield place, "this is a figure; write a rule that is true or false, such as "\
                             "close > open"  # fmt: skip
            elif place in self.market_rules() and (
                strange := formula.reads(text, self.signals) - formula.OF_AN_INDEX
            ):
                yield place, (f"{min(strange)} is not known of an index, only its closes are: use "
                              "close, and averages and changes of it")  # fmt: skip
            elif place == "rank_by" and kind.rule:
                yield place, "this is true or false; write a figure, such as change(close, 120)"
            elif place == "rank_by" and kind.scale:
                yield place, formula.SPLIT

    def _market(self) -> Iterator[tuple[str, str]]:
        if self.market == "US" and self.segment != "delivery":
            yield "segment", "US futures have fees that are not known here; use delivery"
        if broker := self.costs.broker:
            try:
                fits_market(self.market, broker)
            except CannotDo as problem:
                yield "costs.broker", problem.reason
            # finance.charges.Plan would leave one of the two out without a word.
            if broker.flat is not None and (broker.percent or broker.most is not None):
                yield "costs.broker", "flat is the whole fee; give flat, or percent with most"
            elif broker.most is not None and broker.percent is None:
                yield "costs.broker", "most is the upper end of a fee in percent; give percent too"
        if (index := self.universe.index) and not _is_index(index, self.market):
            yield "universe.index", f"{index} is no index with shares of this market"
        if (index := self.market_index) and not (
            index in INDICES and _is_index(index, self.market)
        ):
            yield "market_index", f"no closes of {index} are known here for this market"
        if self.segment == "delivery" and (traded := set(self.universe.symbols) & INDICES.keys()):
            yield (
                "universe.symbols",
                (
                    f"{min(traded)} is an index and cannot be bought itself; name a fund that "
                    "follows it, such as NIFTYBEES, or write it as index to buy its members"
                ),
            )

    def _size(self) -> Iterator[tuple[str, str]]:
        if self.size.risk_percent and not self.exit.stops:
            yield "size.risk_percent", ("a risk needs a stop: give exit.stop_percent, stop_atr, "
                                        "trail_percent or trail_atr")  # fmt: skip
        most = self.limits.most_in_one_percent
        if (self.size.weight_percent or 0) > most:
            yield "size.weight_percent", f"it is more than limits.most_in_one_percent, {most:g}"


def _is_index(name: str, market: str) -> bool:
    """The open history of index members knows more Nifty lists than have prices here."""
    if name in INDICES:
        return INDICES[name][2] == market and name not in NO_MEMBERS
    return market == "IN" and re.fullmatch(r"NIFTY[A-Z0-9]{2,30}", name) is not None


# Making one


def build(values: Mapping[str, Any]) -> Strategy:
    """A strategy from its values. Raises BadStrategy with every fault that was found."""
    try:
        return Strategy.model_validate(values)
    except ValidationError as problem:
        raise BadStrategy(_faults(problem)) from None


_PLAIN = {"missing": "this is missing", "extra_forbidden": "there is no such field"}


def _faults(problem: ValidationError) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for error in problem.errors(include_url=False, include_input=False):
        held = error.get("ctx", {}).get("error")
        if isinstance(held, BadStrategy):
            found += held.faults
            continue
        # The number of a symbol in its list says nothing to a person.
        place = ".".join(str(part) for part in error["loc"] if not isinstance(part, int))
        what = str(held) if held else _PLAIN.get(error["type"], error["msg"])
        found.append((place[:80], what))
    return found


def with_params(strategy: Strategy, **changed: float) -> Strategy:
    """The same strategy with other values for some of its named numbers."""
    if strange := sorted(changed.keys() - strategy.params.keys()):
        raise BadStrategy([(f"params.{strange[0]}", "the strategy has no such number")])
    return build(strategy.model_dump() | {"params": {**strategy.params, **changed}})


# As text


class _Loader(yaml.SafeLoader):
    """Every value stays the text a person sees: NO is a share, not "false"."""

    yaml_implicit_resolvers = {
        first: [(tag, pattern) for tag, pattern in held if tag.endswith(":null")]
        for first, held in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        held: dict[str, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, str):
                raise BadStrategy([("", "a field has no name")])
            if key in held:
                raise BadStrategy([(key[:80], "this is written twice; keep one")])
            held[key] = self.construct_object(value_node, deep=True)
        return {k: v for k, v in held.items() if v is not None}


_Loader.add_constructor(
    "tag:yaml.org,2002:map", lambda loader, node: loader.construct_mapping(node)
)


class _Dumper(yaml.SafeDumper):
    yaml_implicit_resolvers = _Loader.yaml_implicit_resolvers


def _list(dumper: yaml.SafeDumper, held: list) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", held, flow_style=True)


_Dumper.add_representer(list, _list)


def read(text: str) -> Strategy:
    """Raises BadStrategy, which names each place."""
    if len(text) > MOST_TEXT:
        raise BadStrategy([("", f"a strategy has at most {MOST_TEXT} characters")])
    try:
        _simple(text)
        values = yaml.load(text, _Loader)  # noqa: S506 (a SafeLoader that knows only text)
    except BadStrategy:
        raise
    except (yaml.YAMLError, ValueError, OverflowError) as problem:  # "\UFFFFFFFF" is no letter.
        mark = getattr(problem, "problem_mark", None)
        place = f"line {mark.line + 1}" if mark else ""
        what = getattr(problem, "problem", None) or "this cannot be read"
        raise BadStrategy([(place, str(what)[:200])]) from None
    if not isinstance(values, dict):
        raise BadStrategy([("", "a strategy is a list of fields, such as `enter: close > open`")])
    return build(values)


def _simple(text: str) -> None:
    """Only plain fields, texts and lists: no references, no types, no deep nesting."""
    depth = 0
    for event in yaml.parse(text, _Loader):
        depth += isinstance(event, yaml.CollectionStartEvent)
        depth -= isinstance(event, yaml.CollectionEndEvent)
        if depth > MOST_DEPTH:
            raise BadStrategy([("", "the lists are too deep for a strategy")])
        marked = isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None)
        if marked or getattr(event, "tag", None):
            place = f"line {event.start_mark.line + 1}"
            raise BadStrategy([(place, "&, * and ! at the start of a value are not used here; put "
                                       "the text in quotes")])  # fmt: skip


def write(strategy: Strategy) -> str:
    """The whole strategy, also the values nobody chose."""
    return yaml.dump(
        plain(strategy), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000
    )


def plain(strategy: Strategy) -> dict:
    """Its fields as nested texts, without empty ones. This is what is saved and fingerprinted."""
    return _texts(strategy.model_dump())


def _texts(value: Any) -> Any:
    if isinstance(value, dict):
        made = {k: _texts(v) for k, v in value.items()}
        return {k: v for k, v in made.items() if v not in (None, {}, [])}
    if isinstance(value, list):
        return [_texts(v) for v in value]
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    return formula.figure(value) if isinstance(value, (int, float)) else value


def digest(strategy: Strategy) -> str:
    return digest_of(plain(strategy))


def digest_of(values: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


# Working with one


def index_of(strategy: Strategy) -> str:
    """The index that shares are compared with and that rules on the index alone read: a View gives
    its closes as `index_close`."""
    return strategy.market_index or strategy.universe.index or MARKET_INDEX[strategy.market]


def look_back(strategy: Strategy) -> int:
    """Trading days before the first signal that every rule needs. A share with fewer gives no
    signal. They are the share's own days: load more of the market's for `formula.short_of`. The
    rules on the index are counted with them."""
    rules = [*strategy.rules().values(), *strategy.market_rules().values()]
    if strategy.exit.ranges:
        rules.append(STOP_RANGE)
    days = [formula.needs(text, strategy.params, strategy.signals) for text in rules]
    if strategy.size.volatility_target_percent:
        days.append(VOLATILITY_DAYS)
    return max(days)


def decides_on(rebalance: Rebalance, day: date, before: date | None) -> bool:
    """Whether purchases are chosen after the close of `day`: on the first trading day of each
    week or month. `before` is the trading day before it, so nothing from later is needed."""
    if rebalance == "day" or before is None:
        return True
    if rebalance == "week":
        return day.isocalendar()[:2] != before.isocalendar()[:2]
    return (day.year, day.month) != (before.year, before.month)

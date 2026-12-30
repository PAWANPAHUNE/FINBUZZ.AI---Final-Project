"""Reads one rule of a strategy, such as `close > sma(close, 200) and rsi(close, 14) < 30`.

Python's own reader makes a tree of the text and nothing is ever run: the tree is walked against a
closed list of names. What is not on the list is refused.

No rule can look ahead. Every function looks back, a place among shares counts the members of that
one day, and a rule that a later split would change (`close > 100` on corrected prices) is refused.

A day on which a share did not trade does not exist for that share: its 20-day average is the
average of its own last 20 days. Each figure is worked out from exactly `needs` earlier days of the
share, never from all there are. So a test over ten years and a practice account agree, when both
loaded enough: a share that was halted needs more days of the market, and `short_of` names it.
"""

from __future__ import annotations

import ast
import keyword
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache, partial, reduce
from typing import Literal, NamedTuple, Protocol

import numpy as np

MOST_CHARACTERS = 400
MOST_DEPTH = 25
MOST_NUMBER = 1e15
MOST_DAYS = 1000
"""Trading days that one function may look back."""
MOST_LOOK_BACK = 2500
"""Trading days that a whole rule may look back, about ten years."""
MOST_PILED = 100
"""How deep a rule may go through its signals. Python itself gives up at a few hundred."""
MOST_WORK = 500_000
"""Figures of one share that may be read for one day. For 500 shares that takes under a second."""
SAME = 1e-10
"""Two figures closer than this part of themselves are equal. Computers round in the last digits."""
FIRST_PART = 0.01
"""A smoothed average never forgets its first days. It starts so early that they count for less."""


class BadFormula(ValueError):
    """The text is no rule we can use. The message is shown to the person who wrote it."""


# The tree


@dataclass(frozen=True)
class Number:
    value: float


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple[Node, ...]


@dataclass(frozen=True)
class Minus:
    of: Node


@dataclass(frozen=True)
class Math:
    sign: Literal["+", "-", "*", "/"]
    left: Node
    right: Node


@dataclass(frozen=True)
class Compare:
    sign: Literal["<", "<=", ">", ">=", "==", "!="]
    left: Node
    right: Node


@dataclass(frozen=True)
class Not:
    of: Node


@dataclass(frozen=True)
class Join:
    word: Literal["and", "or"]
    parts: tuple[Node, ...]


Node = Number | Name | Call | Minus | Math | Compare | Not | Join


class Function(NamedTuple):
    takes: Literal["xn", "n", "x", ""]  # x: any figure. n: a number of days.
    # What a split does to the answer: the same as to x, nothing, or the same as to a price.
    scale: Literal["same", "none", "price"] = "none"
    least: int = 1


FUNCTIONS: dict[str, Function] = {
    "lag": Function("xn", "same"), "sma": Function("xn", "same"), "ema": Function("xn", "same"),
    "rsi": Function("xn", least=2), "atr": Function("n", "price"),
    "highest": Function("xn", "same"), "lowest": Function("xn", "same"),
    "stdev": Function("xn", "same", 2), "change": Function("xn"), "volume_ratio": Function("n"),
    "zscore": Function("xn", least=2), "rank": Function("x"), "above_index": Function("n"),
    "weekday": Function(""), "month": Function(""),
}  # fmt: skip
SCALES = {"open": 1, "high": 1, "low": 1, "close": 1, "volume": -1, "price": 0}
"""What the correction for a split does: 1 like a price, -1 like a number of shares, 0 nothing.
`price` is the real close of that day, all others are corrected."""
OF_AN_INDEX = frozenset({"close", "price", "lag", "sma", "ema", "rsi", "highest", "lowest", "stdev",
                         "change", "zscore", "weekday", "month"})  # fmt: skip
"""What a rule on an index alone may read: of an index only the closes are known."""
TAKEN = frozenset({*SCALES, *FUNCTIONS, *keyword.kwlist, *keyword.softkwlist})
"""Names that a parameter or a signal may not have."""


# Reading

_MATH = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
_COMPARE = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}


def parse(text: str, known: Collection[str] = ()) -> Node:
    """`known`: the names of the strategy's own parameters and signals. Without any the rule is
    checked to the end; with them `check` does that once their values are there."""
    node = _read(text)
    if strange := sorted(_names(node) - {*SCALES, *known}):
        raise BadFormula(f"there is nothing called {strange[0][:40]}")
    if not known:
        check(node)
    return node


def tidy(text: str) -> str:
    """The same rule in one way of writing, whatever the spaces and brackets were."""
    made = written(_read(text))
    if len(made) > MOST_CHARACTERS:
        raise BadFormula(
            f"written out, this rule has {len(made)} characters, and at most {MOST_CHARACTERS} "
            "characters are read; make a signal of a part of it"
        )
    return made


@lru_cache(maxsize=2048)
def _read(text: str) -> Node:
    if len(text) > MOST_CHARACTERS:
        raise BadFormula(f"a rule has at most {MOST_CHARACTERS} characters")
    if not text.isascii() or "#" in text:
        # Another alphabet has letters that look the same, and what follows a # is not read.
        raise BadFormula("a rule is written with plain letters and signs only, without a remark")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise BadFormula("this is no rule that can be read; check the brackets") from None
    return _node(tree.body, MOST_DEPTH)


def _node(tree: ast.AST, left: int) -> Node:
    if left == 0:
        raise BadFormula("the rule has too many brackets inside each other; use a signal")
    left -= 1
    match tree:
        case ast.Constant(value=value) if type(value) in (int, float):
            if not abs(value) <= MOST_NUMBER:
                raise BadFormula("a number is too large")
            return Number(float(value))
        case ast.Name(id=name):
            if name in FUNCTIONS:
                raise BadFormula(f"{name} needs brackets, as in {_shape(name)}")
            return Name(name)
        case ast.UnaryOp(op=ast.USub(), operand=of):
            held = _node(of, left)
            return Number(-held.value) if isinstance(held, Number) else Minus(held)
        case ast.UnaryOp(op=ast.Not(), operand=of):
            return Not(_node(of, left))
        case ast.BinOp(left=a, op=op, right=b) if type(op) in _MATH:
            return Math(_MATH[type(op)], _node(a, left), _node(b, left))
        case ast.BoolOp(op=op, values=values):
            return _join("and" if isinstance(op, ast.And) else "or",
                         [_node(v, left) for v in values])  # fmt: skip
        case ast.Compare(left=first, ops=ops, comparators=rest) if all(
            type(op) in _COMPARE for op in ops
        ):
            held = [_node(v, left) for v in (first, *rest)]
            made = [Compare(_COMPARE[type(op)], a, b)
                    for op, a, b in zip(ops, held, held[1:], strict=False)]  # fmt: skip
            return made[0] if len(made) == 1 else _join("and", made)
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
            return _call(name, args, left)
    raise BadFormula("a rule holds only numbers, names, + - * /, comparisons, and, or, not, and "
                     f"the functions {', '.join(FUNCTIONS)}")  # fmt: skip


def _join(word: Literal["and", "or"], parts: list[Node]) -> Join:
    flat: list[Node] = []
    for part in parts:
        flat += part.parts if isinstance(part, Join) and part.word == word else [part]
    return Join(word, tuple(flat))


def _call(name: str, args: list[ast.expr], left: int) -> Call:
    if name not in FUNCTIONS:
        raise BadFormula(f"there is no function called {name[:40]}")
    held, takes = FUNCTIONS[name], FUNCTIONS[name].takes
    if len(args) != len(takes):
        raise BadFormula(f"write it as {_shape(name)}")
    made = tuple(_node(a, left) for a in args)
    if takes.endswith("n"):
        days = made[-1]
        if isinstance(days, Number):
            _days(name, days.value)
        elif not isinstance(days, Name) or days.name in SCALES:
            raise BadFormula(f"the days of {name} are a whole number from {held.least} on, or the "
                             "name of a parameter")  # fmt: skip
    return Call(name, made)


def _shape(name: str) -> str:
    shown = {"xn": "close, 20", "n": "20", "x": "change(close, 20)", "": ""}
    return f"{name}({shown[FUNCTIONS[name].takes]})"


def _days(name: str, value: float) -> int:
    least = FUNCTIONS[name].least
    if not (least <= value <= MOST_DAYS and value == int(value)):
        raise BadFormula(f"the days of {name} must be a whole number from {least} to {MOST_DAYS}: "
                         "a rule never looks ahead")  # fmt: skip
    return int(value)


def _inside(node: Node) -> tuple[Node, ...]:
    match node:
        case Call(args=held) | Join(parts=held):
            return held
        case Minus(of=of) | Not(of=of):
            return (of,)
        case Math(left=a, right=b) | Compare(left=a, right=b):
            return (a, b)
    return ()


def _names(node: Node) -> set[str]:
    if isinstance(node, Name):
        return {node.name}
    return set().union(*(_names(part) for part in _inside(node)))


def uses(text: str) -> set[str]:
    """The names in a rule that are not prices: parameters and signals."""
    return _names(_read(text)) - {*SCALES}


def reads(text: str, signals: Mapping[str, str | Node] | None = None) -> set[str]:
    """The prices and the functions that a rule looks at, also through its signals."""
    found: set[str] = set()
    for node in _order(_read(text), _trees(_key(signals))):
        if isinstance(node, Call) or (isinstance(node, Name) and node.name in SCALES):
            found.add(node.name)
    return found


# Writing

_PLACE = {"or": 1, "and": 2, "+": 5, "-": 5, "*": 6, "/": 6}


def strength(node: Node) -> int:
    """How tightly it holds together. A weaker part of a stronger one needs brackets."""
    if isinstance(node, (Join, Math)):
        return _PLACE[node.word if isinstance(node, Join) else node.sign]
    return {Not: 3, Compare: 4, Minus: 7}.get(type(node), 8)


def written(node: Node) -> str:
    """The rule as text, with no bracket too many. `parse` gives the same tree again."""

    def put(part: Node, least: int) -> str:
        return f"({written(part)})" if strength(part) < least else written(part)

    match node:
        case Number(value=value):
            return figure(value)
        case Name(name=name):
            return name
        case Call(name=name, args=args):
            return f"{name}({', '.join(written(a) for a in args)})"
        case Minus(of=of):
            # A bracket keeps "minus the number 5" apart from the number -5.
            return f"-({written(of)})" if isinstance(of, Number) else f"-{put(of, 7)}"
        case Not(of=of):
            return f"not {put(of, 3)}"
        case Join(word=word, parts=parts):
            return f" {word} ".join(put(p, _PLACE[word] + 1) for p in parts)
        case Compare(sign=sign, left=a, right=b):
            return f"{put(a, 5)} {sign} {put(b, 5)}"
        case Math(sign=sign, left=a, right=b):
            return f"{put(a, _PLACE[sign])} {sign} {put(b, _PLACE[sign] + 1)}"
    raise TypeError(node)


def figure(value: float) -> str:
    """200, 0.25: the shortest text that reads back as the same number."""
    return str(int(value)) if value == int(value) else repr(value)


# Checking


class Kind(NamedTuple):
    rule: bool  # True for yes or no, False for a figure.
    # What a split does to it (see SCALES). None: the number 0, which fits everything.
    scale: int | None = 0
    real: bool = False  # It holds the real price, which jumps at a split.
    today: bool = False  # It is only known for the day itself.


SPLIT = (
    "old prices and volumes are corrected for every later split, so a later split would change "
    "this rule. For a limit in money use price, for the money traded close * volume; compare close "
    "only with other corrected prices, such as sma(close, 200)"
)


def check(
    node: str | Node, params: Mapping[str, float] | None = None,
    signals: Mapping[str, str | Node] | None = None,
) -> Kind:  # fmt: skip
    """Everything that can only be said with the values of the parameters and signals. Raises
    BadFormula, or tells whether the rule gives yes or no, or a figure."""
    return _checked(_tree(node), _key(params), _key(signals))


def _tree(rule: str | Node) -> Node:
    return _read(rule) if isinstance(rule, str) else rule


def _key(held: Mapping | None) -> tuple:
    return tuple(sorted((held or {}).items(), key=lambda pair: pair[0]))


@lru_cache(maxsize=4096)
def _checked(node: Node, params: tuple, signals: tuple) -> Kind:
    trees = _trees(signals)
    _order(node, trees)
    kind = _Check(dict(params), trees).kind(node)
    plan = _plan(node, params, signals)
    if (days := plan.needs) > MOST_LOOK_BACK:
        raise BadFormula(f"it needs {days} earlier trading days; at most {MOST_LOOK_BACK} are read")
    if plan.work > MOST_WORK:
        raise BadFormula("long averages of long averages take too long to work out; choose shorter "
                         "periods")  # fmt: skip
    return kind


@lru_cache(maxsize=1024)
def _trees(signals: tuple) -> dict[str, Node]:
    return {name: _tree(rule) for name, rule in signals}


class _Check:
    def __init__(self, params: dict[str, float], signals: dict[str, Node]) -> None:
        self.params, self.signals = params, signals
        self._done: dict[str, Kind] = {}

    def kind(self, node: Node) -> Kind:
        match node:
            case Number(value=value):
                return Kind(False, None if value == 0 else 0)
            case Name(name=name):
                return self._name(name)
            case Minus(of=of):
                return self._figure(of)
            case Math(sign=sign, left=a, right=b):
                return self._math(sign, self._figure(a), self._figure(b))
            case Compare(left=a, right=b):
                a, b = self._figure(a), self._figure(b)
                _together(a, b)
                return Kind(True, today=a.today or b.today)
            case Not() | Join():
                held = [self.kind(part) for part in _inside(node)]
                if not all(k.rule for k in held):
                    raise BadFormula("and, or and not join rules that are true or false, such as "
                                     "close > open; a figure alone is not one")  # fmt: skip
                return Kind(True, today=any(k.today for k in held))
            case Call():
                return self._call(node)
        raise TypeError(node)

    def _name(self, name: str) -> Kind:
        if name in SCALES:
            return Kind(False, SCALES[name], real=name == "price")
        if name in self.params:
            if not math.isfinite(self.params[name]):
                raise BadFormula(f"{name} is no number")
            return Kind(False)
        if name not in self.signals:
            raise BadFormula(f"there is nothing called {name[:40]}")
        if name not in self._done:
            self._done[name] = self.kind(self.signals[name])
        return self._done[name]

    def _figure(self, node: Node) -> Kind:
        held = self.kind(node)
        if held.rule:
            raise BadFormula(f"{written(node)[:60]} is true or false, not a figure")
        return held

    def _math(self, sign: str, a: Kind, b: Kind) -> Kind:
        if sign in "+-":
            scale = _together(a, b)
        else:
            scale = (a.scale or 0) + (b.scale or 0) * (1 if sign == "*" else -1)
        return Kind(False, scale, a.real or b.real, a.today or b.today)

    def _call(self, node: Call) -> Kind:
        held = FUNCTIONS[node.name]
        if held.takes.endswith("n"):
            period(node, self.params)
        if not held.takes.startswith("x"):
            return Kind(False, 1 if held.scale == "price" else 0)
        x = self.kind(node.args[0]) if node.name == "lag" else self._figure(node.args[0])
        if node.name == "rank":
            if x.scale:
                raise BadFormula(f"places by {written(node.args[0])[:60]}: {SPLIT}")
            return Kind(False, today=True)
        if x.today:
            raise BadFormula(f"rank gives the place of the day itself, so it cannot stand inside "
                             f"{node.name}")  # fmt: skip
        if x.real:
            raise BadFormula(f"price is the real price and jumps at a split, so {node.name} needs "
                             "close instead")  # fmt: skip
        return x if held.scale == "same" else Kind(False)


def _together(a: Kind, b: Kind) -> int | None:
    """Only what a split changes in the same way may be compared, added or taken off."""
    if a.scale is None or b.scale is None:
        return b.scale if a.scale is None else a.scale
    if a.scale != b.scale:
        raise BadFormula(SPLIT)
    return a.scale


def period(node: Call, params: Mapping[str, float]) -> int:
    """The number of days in the brackets of a function."""
    held = node.args[-1]
    if isinstance(held, Number):
        return _days(node.name, held.value)
    if not isinstance(held, Name) or held.name not in params:
        raise BadFormula(f"the days of {node.name} are a number or the name of a parameter")
    return _days(node.name, params[held.name])


# How far back, and how much work


class _Plan(NamedTuple):
    """How to work a rule out: each part of it once, for as many days as anybody asks of it."""

    rows: dict[Node, int]  # For each part the number of its newest days that are wanted.
    uses: dict[Node, int]  # How often each part is asked for. After that it is forgotten.
    needs: int
    work: int


def needs(
    node: str | Node, params: Mapping[str, float] | None = None,
    signals: Mapping[str, str | Node] | None = None,
) -> int:  # fmt: skip
    """Trading days of a share before the day itself that the rule looks at."""
    return _plan(_tree(node), _key(params), _key(signals)).needs


def _parts(node: Node, signals: Mapping[str, Node]) -> tuple[Node, ...]:
    """What must be worked out before it. The rule behind the name of a signal, and never the
    number of days in the brackets."""
    if isinstance(node, Name):
        return (signals[node.name],) if node.name in signals else ()
    if isinstance(node, Call):
        return node.args[:1] if FUNCTIONS[node.name].takes.startswith("x") else ()
    return _inside(node)


def _order(node: Node, signals: Mapping[str, Node]) -> list[Node]:
    """Every part once, each after the parts it is made of. Without recursion, because signals can
    be piled up deeper than Python goes."""
    deep: dict[Node, int] = {}
    begun: set[Node] = set()
    todo = [(node, False)]
    while todo:
        part, is_ready = todo.pop()
        inside = _parts(part, signals)
        if part in deep:
            continue
        if is_ready:
            deep[part] = 1 + max((deep[p] for p in inside), default=0)
            if deep[part] > MOST_PILED:
                raise BadFormula("the signals stand too deep on top of each other")
        elif part in begun:
            raise BadFormula(f"the signal {min(_names(part) & signals.keys())} uses itself")
        else:
            begun.add(part)
            todo += [(part, True), *((p, False) for p in inside)]
    return list(deep)


@lru_cache(maxsize=4096)
def _plan(node: Node, params: tuple, signals: tuple) -> _Plan:
    given, trees = dict(params), _trees(signals)
    order = _order(node, trees)
    rows, uses = dict.fromkeys(order, 0), dict.fromkeys(order, 0)
    rows[node], back, work = 1, 0, 0
    for part in reversed(order):  # Whoever asks for a part comes before it.
        own = width = 0
        if isinstance(part, Call) and FUNCTIONS[part.name].takes.endswith("n"):
            own = _own(part.name, period(part, given))
            # These three read two figures, however far apart.
            width = 0 if part.name in ("lag", "change", "above_index") else own
        reach = rows[part] + own
        back, work = max(back, reach - 1), work + rows[part] * (width + 1)
        for inside in _parts(part, trees):
            rows[inside] = max(rows[inside], reach)
            uses[inside] += 1
    return _Plan(rows, uses, back, work)


def _own(name: str, days: int) -> int:
    if name in ("sma", "highest", "lowest", "stdev", "zscore"):
        return days - 1
    if name == "ema":
        return len(_weights(days, 2 / (days + 1))) - 1
    if name in ("rsi", "atr"):  # Changes from one day to the next, so one day more.
        return len(_weights(days, 1 / days))
    return days


@lru_cache(maxsize=512)
def _weights(days: int, part: float) -> np.ndarray:
    """What each day counts for in a smoothed average, oldest first: the plain average of the first
    `days`, then each new day for `part`, as finance.indicators does it."""
    more = math.ceil(math.log(FIRST_PART) / math.log(1 - part)) if part < 1 else 0
    fading = (1 - part) ** np.arange(more - 1, -1, -1.0)
    return np.r_[np.full(days, (1 - part) ** more / days), part * fading]


# Working it out


class View(Protocol):
    """The market as it was known on one day. It must hold nothing later than `day`.

    `days` are all trading days of the market, oldest first, and the last one is `day`. `members`
    is True for each symbol that belongs to the universe on `day`; only `rank` asks for it.
    """

    @property
    def day(self) -> date: ...
    @property
    def days(self) -> Sequence[date]: ...
    @property
    def symbols(self) -> list[str]: ...
    @property
    def members(self) -> np.ndarray: ...

    def series(self, name: str) -> np.ndarray:
        """One of SCALES, of shape (days, symbols), nan where a share has no bar. `index_close`,
        for above_index alone, may have the shape (days,)."""
        ...


def evaluate(
    node: Node, view: View, params: Mapping[str, float], signals: Mapping[str, str | Node]
) -> np.ndarray:
    """One answer for each symbol on `view.day`: yes or no for a rule, else a figure.

    What cannot be known, such as a 200-day average of a share listed last month, is nan in a
    figure and "no" in a rule, also behind a `not`.
    """
    kind = check(node, params, signals)
    if view.days[-1] != view.day:
        raise ValueError("the last day of the view must be its day")
    plan = _plan(node, _key(params), _key(signals))
    found = _Day(view, params, _trees(_key(signals)), plan).last(node)
    return found == 1 if kind.rule else found


def short_of(view: View, days: int) -> list[str]:
    """The shares that trade on `view.day` and have fewer than `days` earlier days in the view.

    Their figures would be "not known" although a longer view may know them. Load more for them,
    until this is empty or the source has nothing older: only then is a share really too young.
    """
    traded = np.isfinite(np.asarray(view.series("close"), dtype=float))
    short = traded[-1] & (traded.sum(axis=0) <= days)
    return [view.symbols[n] for n in np.flatnonzero(short)]


class _Day:
    """The last days of each share, without the days on which it did not trade.

    Rows are a share's own trading days, the last row is its newest. Yes is 1, no is 0 and nan is
    "not known", all through the tree.
    """

    def __init__(self, view: View, params: Mapping, signals: Mapping, plan: _Plan) -> None:
        self._view, self._params, self._signals, self._plan = view, params, signals, plan
        self._rows, self._left = plan.needs + 1, dict(plan.uses)
        self._size = (len(view.days), len(view.symbols))
        self._done: dict[Node, np.ndarray] = {}
        self._raw: dict[str, np.ndarray] = {}
        traded = np.isfinite(self._grid("close"))
        self._today = traded[-1]
        self._at = self._own_days(traded)

    def last(self, node: Node) -> np.ndarray:
        with np.errstate(all="ignore"):
            return np.where(self._today, self._value(node, 1)[0], np.nan)

    def _grid(self, name: str) -> np.ndarray:
        held = np.asarray(self._view.series(name), dtype=float)
        if held.ndim == 1:
            held = held[:, None]
        if held.shape[0] != self._size[0] or held.shape[1] not in (1, self._size[1]):
            raise ValueError(f"{name} has the shape {held.shape}, wanted {self._size}")
        return np.broadcast_to(held, self._size)

    def _own_days(self, traded: np.ndarray) -> np.ndarray | None:
        """The row of the market's day for each own day of a share, -1 before its first. None when
        every share traded on every day that is needed."""
        rows, (days, symbols) = self._rows, self._size
        full = traded[-rows:].all(axis=0) if days >= rows else np.zeros(symbols, dtype=bool)
        if full.all():
            return None
        at = np.full((rows, symbols), -1)
        at[:, full] = np.arange(days - rows, days)[:, None]
        for n in np.flatnonzero(~full):
            held = np.flatnonzero(traded[:, n])[-rows:]
            at[rows - len(held) :, n] = held
        return at

    def _series(self, name: str, grid: np.ndarray | None = None) -> np.ndarray:
        if name not in self._raw:
            held = self._grid(name) if grid is None else np.broadcast_to(grid[:, None], self._size)
            if self._at is None:
                self._raw[name] = held[-self._rows :]
            else:
                found = np.take_along_axis(held, np.maximum(self._at, 0), axis=0)
                self._raw[name] = np.where(self._at < 0, np.nan, found)
        return self._raw[name]

    def _calendar(self, name: str) -> np.ndarray:
        days = self._view.days
        part = [d.isoweekday() if name == "weekday" else d.month for d in days]
        return self._series(name, np.array(part, dtype=float))

    def _value(self, node: Node, rows: int) -> np.ndarray:
        """The last `rows` own days of each share. Kept until the last one who needs it had it."""
        if node not in self._done:
            self._done[node] = self._made(node, self._plan.rows[node])
        found = self._done[node]
        self._left[node] -= 1
        if self._left[node] <= 0:
            del self._done[node]
        return found[-rows:]

    def _made(self, node: Node, rows: int) -> np.ndarray:
        match node:
            case Number(value=value):
                return np.broadcast_to(value, (rows, self._size[1]))
            case Name(name=name) if name in SCALES:
                return self._series(name)[-rows:]
            case Name(name=name) if name in self._params:
                return np.broadcast_to(float(self._params[name]), (rows, self._size[1]))
            case Name(name=name):
                return self._value(self._signals[name], rows)
            case Minus(of=of):
                return -self._value(of, rows)
            case Not(of=of):
                return 1 - self._value(of, rows)
            case Join(word=word, parts=parts):
                return reduce(partial(_joined, word), (self._value(p, rows) for p in parts))
            case Compare(sign=sign, left=a, right=b):
                return _compared(sign, self._value(a, rows), self._value(b, rows))
            case Math(sign=sign, left=a, right=b):
                return _calculated(sign, self._value(a, rows), self._value(b, rows))
            case Call(name="weekday" | "month" as name):
                return self._calendar(name)[-rows:]
            case Call(name="rank", args=(x,)):
                return self._places(self._value(x, 1)[0])[None]
            case Call():
                return self._function(node, rows)
        raise TypeError(node)

    def _function(self, node: Call, rows: int) -> np.ndarray:
        name, days = node.name, period(node, self._params)
        reach = rows + _own(name, days)
        if name == "atr":
            high, low, close = (self._series(n)[-reach:] for n in ("high", "low", "close"))
            before = close[:-1]
            spread = np.maximum(high[1:] - low[1:], np.maximum(
                np.abs(high[1:] - before), np.abs(low[1:] - before)))  # fmt: skip
            return _windows(spread, _weights(days, 1 / days))
        if name == "volume_ratio":
            volume = self._series("volume")[-reach:]
            return _ratio(volume[days:], _slide(volume[:-1], days).mean(axis=-1))
        if name == "above_index":
            own, index = self._series("close")[-reach:], self._series("index_close")[-reach:]
            return _less(_change(own, days), _change(index, days))
        x = self._value(node.args[0], reach)
        match name:
            case "lag":
                return x[:rows]
            case "change":
                return _change(x, days)
            case "sma" | "highest" | "lowest":
                over = {"sma": np.mean, "highest": np.max, "lowest": np.min}[name]
                return over(_slide(x, days), axis=-1)
            case "stdev":
                return _spread(_slide(x, days))
            case "zscore":
                held = _slide(x, days)
                return _ratio(_less(x[days - 1 :], held.mean(axis=-1)), _spread(held))
            case "ema":
                return _windows(x, _weights(days, 2 / (days + 1)))
            case "rsi":
                return _rsi(x, days)
        raise TypeError(name)

    def _places(self, x: np.ndarray) -> np.ndarray:
        """1 for the highest. A share outside gets the place it would have, so that a rule which
        sells by the place also sells a share that left the index."""
        x = np.where(self._today, x, np.nan)
        members = x[np.asarray(self._view.members, dtype=bool)]
        better = _compared(">", members[:, None], x[None, :]) == 1
        return np.where(np.isnan(x), np.nan, 1.0 + better.sum(axis=0))


def _slide(x: np.ndarray, days: int) -> np.ndarray:
    return np.lib.stride_tricks.sliding_window_view(x, days, axis=0)


def _windows(x: np.ndarray, weights: np.ndarray) -> np.ndarray:
    return _slide(x, len(weights)) @ weights


def _finite(x: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(x), x, np.nan)


def _ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Against nothing there is no ratio."""
    return np.where(b > 0, a / np.where(b > 0, b, 1), np.nan)


def _near(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs(a - b) <= SAME * np.maximum(np.abs(a), np.abs(b))


def _less(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a - b, and exactly 0 when they differ only by the computer's rounding."""
    return np.where(_near(a, b), 0.0, a - b)


def _change(x: np.ndarray, days: int) -> np.ndarray:
    return 100 * _less(_ratio(x[days:], x[: len(x) - days]), np.ones(1))


def _spread(windows: np.ndarray) -> np.ndarray:
    """Population spread, as in finance.indicators.bollinger."""
    pieces = range(0, len(windows), 50)  # The spread copies its windows, so not all at once.
    found = np.concatenate([windows[n : n + 50].std(axis=-1) for n in pieces])
    largest = np.maximum(windows.max(axis=-1), -windows.min(axis=-1))
    return np.where(found <= SAME * largest, 0.0, found)


def _rsi(x: np.ndarray, days: int) -> np.ndarray:
    moved, weights = _less(x[1:], x[:-1]), _weights(days, 1 / days)
    up, down = _windows(moved.clip(min=0), weights), _windows((-moved).clip(min=0), weights)
    total = up + down
    return np.where(total == 0, 50.0, 100 * up / np.where(total == 0, 1, total))


def _joined(word: str, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """One "no" decides an `and` and one "yes" an `or`, whatever is not known beside it."""
    decides = 0.0 if word == "and" else 1.0
    unknown = np.where(np.isnan(a) | np.isnan(b), np.nan, 1 - decides)
    return np.where((a == decides) | (b == decides), decides, unknown)


def _compared(sign: str, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    same = _near(a, b)
    found = {
        "<": lambda: (a < b) & ~same, "<=": lambda: (a < b) | same, ">": lambda: (a > b) & ~same,
        ">=": lambda: (a > b) | same, "==": lambda: same, "!=": lambda: ~same,
    }[sign]()  # fmt: skip
    return np.where(np.isnan(a) | np.isnan(b), np.nan, found)


def _calculated(sign: str, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if sign in "+-":
        return _finite(_less(a, b if sign == "-" else -b))
    return _finite(a * b if sign == "*" else a / b)

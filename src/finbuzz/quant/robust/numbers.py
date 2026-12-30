"""The numbers of a strategy that can be moved a little, to see whether the result hangs on one.

A person writes `close > sma(close, 200)` as often as `close > sma(close, slow)`. So `named` first
gives every number in a formula a name of its own under `params`: the rules stay the same, and
from then on only `params` is changed. The same number of days of the same function is one number,
wherever it stands: "the 200-day average" of the purchase and of the sale move together.

0 and 1 are no choices, and neither is a day of the week, a month or a place on the list that must
be met exactly. A factor near 1, as in `sma(close, 200) * 0.97`, is moved by its distance from 1.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import product
from typing import Literal, NamedTuple

from finbuzz.quant import formula, spec
from finbuzz.quant.formula import Call, Compare, Join, Math, Minus, Name, Node, Not, Number
from finbuzz.quant.spec import BadStrategy, Strategy

Role = Literal["days", "factor", "level"]
EXITS = {
    "stop_atr": "the stop, in average ranges", "stop_percent": "the stop, in percent",
    "target_percent": "the target, in percent", "after_days": "the days until the sale",
}  # fmt: skip
MOST_FULL = 3
"""Up to so many numbers every combination is tried, 27 of them. With more, one at a time."""
DIGITS = 6


class Dial(NamedTuple):
    name: str
    """Its name in `params`, or its field under `exit`."""
    says: str
    value: float
    role: Role
    is_exit: bool = False


@dataclass(frozen=True)
class Dials:
    strategy: Strategy
    """The same rules with every number named."""
    held: tuple[Dial, ...]
    unnamed: int = 0
    """Numbers in the formulas that got no name, because there are too many of them. They cannot
    be moved, and whoever reads `held` alone would think that they are not there."""

    @property
    def tuned(self) -> tuple[Dial, ...]:
        """Only `params` may be tuned."""
        return tuple(d for d in self.held if not d.is_exit)


def dials(strategy: Strategy) -> Dials:
    made, says = named(strategy)
    more = 0 if says else _unnamed(strategy)
    roles = _roles(made)
    held = [
        Dial(name, says.get(name, name), value, roles.get(name, "level"))
        for name, value in made.params.items() if name in roles and value != 0
    ]  # fmt: skip
    for field, text in EXITS.items():
        if (value := getattr(made.exit, field)) is not None:
            role: Role = "days" if field == "after_days" else "level"
            held.append(Dial(field, text, float(value), role, is_exit=True))
    return Dials(made, tuple(held), more)


def with_dial(strategy: Strategy, dial: Dial, value: float) -> Strategy:
    """Raises BadStrategy when a rule cannot use the value."""
    if not dial.is_exit:
        return spec.with_params(strategy, **{dial.name: value})
    held = strategy.model_dump()
    whole = int(value) if dial.role == "days" else value
    return spec.build(held | {"exit": {**held["exit"], dial.name: whole}})


def moved(dial: Dial, percent: float) -> float:
    """The value moved by so many percent. A whole number stays whole and moves by at least 1."""
    value = dial.value
    if dial.role == "factor":
        return round(1 + (value - 1) * (1 + percent / 100), DIGITS)
    by = value * percent / 100
    if value != int(value):
        return round(value + by, DIGITS)
    step = max(1, round(abs(by)))
    return value + step if by > 0 else value - step


def around(dial: Dial, percent: float = 20) -> list[float]:
    """The value itself first: when nothing is better, nothing is changed."""
    return list(dict.fromkeys([dial.value, moved(dial, -percent), moved(dial, percent)]))


def combinations(held: Dials, tune: dict[str, list[float]] | None = None) -> list[Strategy]:
    """What a walk may choose from, the strategy itself first. Values that no rule can use, such as
    an average of no days, are left out."""
    if tune is None:
        wanted = {d.name: around(d) for d in held.tuned}
        full = len(wanted) <= MOST_FULL
    else:
        now = held.strategy.params
        wanted = {n: list(dict.fromkeys([now[n], *values])) for n, values in tune.items()
                  if n in now}  # fmt: skip
        if strange := sorted(tune.keys() - wanted.keys()):
            raise BadStrategy([(f"params.{strange[0]}", "the strategy has no such number")])
        full = True
    sets = (
        [dict(zip(wanted, values, strict=True)) for values in product(*wanted.values())] if full
        else [{}, *({name: v} for name, values in wanted.items() for v in values[1:])]
    )  # fmt: skip
    made: dict[str, Strategy] = {}
    for changed in sets:
        try:
            one = spec.with_params(held.strategy, **changed)
        except BadStrategy:
            continue
        made.setdefault(spec.digest(one), one)
    return list(made.values())


def count(wanted: Sequence[Sequence[float]]) -> int:
    made = 1
    for values in wanted:
        made *= max(1, len(values))
    return made


# Giving every number a name


def named(strategy: Strategy) -> tuple[Strategy, dict[str, str]]:
    """The same rules, with the numbers in their formulas under `params`, and what each new name
    stands for. A strategy whose formulas would become too long stays as it is."""
    held, values, says = _with_names(strategy)
    if not values:
        return strategy, {}
    try:
        return spec.build(held), says
    except BadStrategy:
        return strategy, {}


def _unnamed(strategy: Strategy) -> int:
    return len(_with_names(strategy)[1])


def _with_names(strategy: Strategy) -> tuple[dict, dict[str, float], dict[str, str]]:
    """The fields of the renamed strategy, the value of each new name and what it stands for."""
    names: dict[tuple, str] = {}
    says: dict[str, str] = {}
    values: dict[str, float] = {}
    taken = {*strategy.params, *strategy.signals, *formula.TAKEN}

    def name_of(value: float, role: Role, function: str, place: str) -> str:
        key = (role, function if role == "days" else place, value)
        if key not in names:
            kind = f"{function}_days" if role == "days" else role
            name = next(n for n in _names(kind) if n not in taken)
            taken.add(name)
            names[key], values[name] = name, value
            shown = formula.figure(value)
            says[name] = f"{shown} days of {function}" if role == "days" else f"{shown} in {place}"
        return names[key]

    def put(place: str, text: str | None) -> str | None:
        if text is None:
            return None
        return formula.written(_named(formula.parse(text, {*strategy.params, *strategy.signals}),
                                      lambda *about: name_of(*about, place)))  # fmt: skip

    held = strategy.model_dump()
    places = {"enter": "the rule to buy", "rank_by": "the order of purchase"}
    rules = {field: put(place, held[field]) for field, place in places.items()}
    signals = {n: put(f"the signal {n}", text) for n, text in strategy.signals.items()}
    ends = {**held["exit"], "when": put("the rule to sell", strategy.exit.when)}
    params = {**strategy.params, **values}
    return {**held, **rules, "signals": signals, "exit": ends, "params": params}, values, says


def _names(kind: str) -> Iterator[str]:
    yield kind
    yield from (f"{kind}_{n}" for n in range(2, 1000))


def _named(node: Node, name_of) -> Node:
    """The tree with a name in place of each number that somebody chose."""

    def go(part: Node, role: Role | None = "level") -> Node:
        match part:
            case Number(value=value):
                if role is None or value in (0, 1, -1):
                    return part
                return Name(name_of(abs(value), role, "")) if value > 0 else \
                    Minus(Name(name_of(abs(value), role, "")))  # fmt: skip
            case Call(name=name, args=args) if formula.FUNCTIONS[name].takes.endswith("n"):
                *before, days = args
                if isinstance(days, Number) and days.value > 1:
                    days = Name(name_of(days.value, "days", name))
                return Call(name, (*(go(a) for a in before), days))
            case Call(name=name, args=args):
                return Call(name, tuple(go(a) for a in args))
            case Math(sign=sign, left=a, right=b):
                return Math(sign, go(a, _in_math(sign, a, role)), go(b, _in_math(sign, b, role)))
            case Compare(sign=sign, left=a, right=b):
                kind = None if sign in ("==", "!=") or _is_date(a) or _is_date(b) else "level"
                return Compare(sign, go(a, kind), go(b, kind))
            case Join(word=word, parts=parts):
                return Join(word, tuple(go(p) for p in parts))
            case Not(of=of):
                return Not(go(of))
            case Minus(of=of):
                return Minus(go(of, role))
        return part

    return go(node)


def _in_math(sign: str, part: Node, role: Role | None) -> Role | None:
    if role is None:
        return None
    near = isinstance(part, Number) and abs(part.value - 1) < 0.5
    return "factor" if sign in "*/" and near else "level"


def _is_date(node: Node) -> bool:
    return isinstance(node, Call) and node.name in ("weekday", "month")


def _roles(strategy: Strategy) -> dict[str, Role]:
    """What each name of `params` is used as. One that must be met exactly has no role."""
    found: dict[str, Role] = {}

    def go(node: Node, role: Role | None = "level") -> None:
        match node:
            case Name(name=name) if name in strategy.params:
                if role == "days" or (role and found.get(name) != "days"):
                    found[name] = role
            case Call(name=name, args=args) if formula.FUNCTIONS[name].takes.endswith("n"):
                for part in args[:-1]:
                    go(part)
                go(args[-1], "days")
            case Math(sign=sign, left=a, right=b):
                for part in (a, b):
                    value = strategy.params.get(part.name) if isinstance(part, Name) else None
                    near = value is not None and abs(value - 1) < 0.5
                    go(part, None if role is None else "factor" if sign in "*/" and near
                       else "level")  # fmt: skip
            case Compare(sign=sign, left=a, right=b):
                kind = None if sign in ("==", "!=") or _is_date(a) or _is_date(b) else "level"
                go(a, kind)
                go(b, kind)
            case Call(args=parts) | Join(parts=parts):
                for part in parts:
                    go(part)
            case Not(of=of):
                go(of)
            case Minus(of=of):
                go(of, role)

    for text in (*strategy.rules().values(), *strategy.signals.values()):
        go(formula.parse(text, {*strategy.params, *strategy.signals}))
    return found

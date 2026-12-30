"""Words that people use without a figure, and their exact readings (readings.yaml).

A form names a reading where one belongs, such as `golden_cross and close > sma(close, 200)`. The
person chooses what it means, and code puts the formula there. A model never does.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Any, Literal

import yaml

from finbuzz.quant import formula
from finbuzz.quant.formula import Call, Compare, Join, Math, Minus, Name, Node, Not, Number

Kind = Literal["rule", "figure", "index", "part"]
Need = Literal["", "percent", "days", "money", "symbols"]
DAYS = ("", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
GENERAL = {"mid-companies": "MID_COMPANIES", "large-companies": "LARGE_COMPANIES",
           "small-companies": "SMALL_COMPANIES"}  # fmt: skip
"""What a form writes for an index that the words name only by the size of its companies."""


@dataclass(frozen=True)
class Option:
    id: str
    name: str
    source: str
    gives: Any = None
    says: str = ""
    needs: Need = ""
    market: str = ""


@dataclass(frozen=True)
class Reading:
    id: str
    what: str
    kind: Kind
    question: str
    options: tuple[Option, ...]
    said: re.Pattern | None = None
    name: str = ""
    """As it stands in a formula."""
    exact_with: frozenset[str] = frozenset()
    """With a figure of the person in one of these functions the word is exact by itself."""

    def of(self, market: str) -> tuple[Option, ...]:
        return tuple(o for o in self.options if o.market in ("", market))


@lru_cache(maxsize=1)
def all_of_them() -> dict[str, Reading]:
    text = files(__package__).joinpath("readings.yaml").read_text(encoding="utf-8")
    return {id: _made(id, held) for id, held in yaml.safe_load(text).items()}


def _made(id: str, held: dict) -> Reading:
    options = tuple(
        Option(key, o["name"], o["from"], o.get("gives"), o.get("says", ""), o.get("needs", ""),
               o.get("market", ""))
        for key, o in held["options"].items()
    )  # fmt: skip
    said = re.compile(held["said"]) if "said" in held else None
    return Reading(
        id, held["what"], held["kind"], held["question"], options, said,
        held.get("name", id.replace("-", "_")), frozenset(held.get("exact_with", ())),
    )  # fmt: skip


def get(id: str) -> Reading:
    return all_of_them()[id]


def by_name(name: str) -> Reading | None:
    """The reading behind a name in a formula."""
    return _by_name().get(name)


@lru_cache(maxsize=1)
def _by_name() -> dict[str, Reading]:
    return {r.name: r for r in all_of_them().values() if r.kind in ("rule", "figure")}


def names() -> set[str]:
    return set(_by_name())


def first(tree: Node) -> dict[str, str]:
    """Any formula for each reading in a rule, so that the rest of the rule can be checked."""
    return {n: written(by_name(n).options[0], n=1, before=1) for n in used(tree)}


def filled(tree: Node, chosen: Mapping[str, str]) -> Node:
    """The formula with a formula in the place of each chosen reading."""
    if isinstance(tree, Join):
        return formula._join(tree.word, [filled(p, chosen) for p in tree.parts])
    for name in used(tree):
        if name in chosen:
            tree = swap(tree, Name(name), formula.parse(chosen[name]))
    return tree


def written(option: Option, **more: object) -> str:
    """The formula of an option with the person's own figure in it."""
    text = str(option.gives)
    for key, value in more.items():
        text = text.replace(f"{{{key}}}", str(value))
    return formula.tidy(text)


# Trees


def used(tree: Node) -> list[str]:
    """The names of readings in a formula, in their order."""
    found = dict.fromkeys(n.name for n in walk(tree) if isinstance(n, Name) and by_name(n.name))
    return list(found)


def walk(node: Node) -> Iterator[Node]:
    yield node
    for part in formula._inside(node):
        yield from walk(part)


def swap(node: Node, old: Node, new: Node) -> Node:
    """The same formula with `new` wherever `old` stands. Parts of an "and" are found together."""
    if node == old:
        return new
    match node:
        case Join(word=word, parts=parts):
            if isinstance(old, Join) and old.word == word and set(old.parts) <= set(parts):
                at = min(parts.index(p) for p in old.parts)
                rest = [p for p in parts if p not in old.parts]
                rest.insert(sum(p not in old.parts for p in parts[:at]), new)
                return rest[0] if len(rest) == 1 else formula._join(word, rest)
            return formula._join(word, [swap(p, old, new) for p in parts])
        case Call(name=name, args=args):
            return Call(name, tuple(swap(a, old, new) for a in args))
        case Minus(of=of):
            return Minus(swap(of, old, new))
        case Not(of=of):
            return Not(swap(of, old, new))
        case Math(sign=sign, left=a, right=b):
            return Math(sign, swap(a, old, new), swap(b, old, new))
        case Compare(sign=sign, left=a, right=b):
            return Compare(sign, swap(a, old, new), swap(b, old, new))
    return node


def without(node: Node, name: str) -> Node | None:
    """The rule without the part that holds this reading. None when nothing or no rule is left."""
    if name not in used(node):
        return node
    if not isinstance(node, Join):
        return None
    kept = [k for p in node.parts if (k := without(p, name)) is not None]
    if not kept:
        return None
    return kept[0] if len(kept) == 1 else formula._join(node.word, kept)


# The opposite of a rule to buy

_TURNED = {">": "<", "<": ">", ">=": "<", "<=": ">"}
_UNDONE = {">": "<=", "<": ">=", ">=": "<", "<=": ">"}
_PASSING = frozenset({"volume", "volume_ratio", "weekday", "month", "open", "lag"})
"""What is true for one day only. That it is over the next day is no reason to sell."""


def opposite(tree: Node) -> Node | None:
    """What has turned round when the reason to buy is gone. A crossing has when the faster line is
    on the other side again, a new high when there is a new low over the same days, and a state
    when it is over. With several reasons one of them is enough. None when nothing can turn."""
    parts = list(tree.parts) if isinstance(tree, Join) and tree.word == "and" else [tree]
    made, left = [], []
    for part in parts:
        if (before := _day_before(part)) and before in parts:
            made.append(Compare(_TURNED[part.sign], part.left, part.right))
        elif not any(_day_before(p) == part for p in parts):
            left.append(part)
    for part in left:
        if not isinstance(part, Compare) or part.sign not in _UNDONE:
            continue
        if low := _new_low(part):
            made.append(low)
        elif not {n.name for n in walk(part) if isinstance(n, (Call, Name))} & _PASSING:
            made.append(Compare(_UNDONE[part.sign], part.left, part.right))
    if not made:
        return None
    return made[0] if len(made) == 1 else formula._join("or", made)


def _day_before(part: Node) -> Node | None:
    """What stands beside `x > y` when it means "crosses above"."""
    if not isinstance(part, Compare) or part.sign not in (">", "<"):
        return None
    lagged = [n if isinstance(n, Number) else Call("lag", (n, Number(1.0)))
              for n in (part.left, part.right)]  # fmt: skip
    return Compare("<=" if part.sign == ">" else ">=", *lagged)


def _new_low(part: Compare) -> Node | None:
    """Below the lowest price of the days before, for above the highest of them."""
    before = part.right.args if isinstance(part.right, Call) and part.right.name == "lag" else None
    top = before[0] if before else part.right
    if not (isinstance(top, Call) and top.name == "highest" and isinstance(top.args[0], Name)):
        return None
    high, days = top.args
    low = Call("lowest", (Name("low") if high.name == "high" else high, days))
    if before and part.sign == ">" and part.left == Name("close"):
        return Compare("<", part.left, Call("lag", (low, before[1])))
    if not before and part.sign == ">=" and part.left == high:
        return Compare("<=", low.args[0], low)
    return None

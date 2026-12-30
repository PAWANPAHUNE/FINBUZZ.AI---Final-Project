"""Judges what came out for a free description: right, a choice, refused or wrong. Used by the tests
with scripted replies and by the count of the real calls."""

from __future__ import annotations

from pathlib import Path

import yaml

from finbuzz.quant import formula, spec
from finbuzz.services.strategy import readings, words, write

HERE = Path(__file__).parent
FREE = {c["id"]: c for c in yaml.safe_load(
    (HERE / "strategy_words_free.yaml").read_text(encoding="utf-8"))}  # fmt: skip
for _case in FREE.values():
    _case["out"] = _case["out"] or "no"  # YAML reads a bare no as false.
FORMS = yaml.safe_load((HERE / "strategy_words_free_forms.yaml").read_text(encoding="utf-8"))
FORMULAS = ("enter", "exit.when", "only_when", "exit.when_market", "rank_by")


def flat(held: dict, above: str = "") -> dict[str, str]:
    found = {}
    for name, value in held.items():
        if isinstance(value, dict):
            found |= flat(value, f"{above}{name}.")
        else:
            is_list = isinstance(value, list)
            found[above + name] = ", ".join(value) if is_list else str(value)
    return found


def differs(case: dict, strategy: str) -> list[str]:
    """Each field that is not one of the right forms."""
    made, wrong = flat(spec.plain(spec.read(strategy))), []
    for place, right in case["rules"].items():
        rights = right if isinstance(right, list) else [right]
        if place in FORMULAS:
            rights = [formula.tidy(text) for text in rights]
            made[place] = same(made.get(place, "nothing"))
        if made.get(place) not in rights:
            wrong.append(f"{place}: {made.get(place)}")
    return wrong


def same(text: str) -> str:
    """`not a < b` is written as `a >= b`."""
    undone = {"<": ">=", ">": "<=", "<=": ">", ">=": "<"}

    def of(node):
        if isinstance(node, formula.Join):
            return formula.Join(node.word, tuple(of(p) for p in node.parts))
        if isinstance(node, formula.Not) and isinstance(node.of, formula.Compare):
            return formula.Compare(undone[node.of.sign], node.of.left, node.of.right)
        return node

    try:
        return formula.written(of(formula.parse(text, readings.names())))
    except (formula.BadFormula, KeyError):
        return text


def others(id: str, data: dict) -> list[str]:
    """Where an answer is not the one that the right form gives: every sentence that stands and
    every open point. A formula can be written in several ways, so a rule that `rules` names is
    judged by that list and not by its sentence. What is left is for a person to look at."""
    case = FREE[id]
    given = write.WordsInput(words=case["words"], market=case.get("market", "IN"))
    made, faults = write._made(words.Draft.model_validate(FORMS[id]), given, last=True)
    assert made, faults
    wrong = []
    if bool(made.points) != bool(data["points"]):
        return ["finished rules for an open point, or the other way round"]
    if [p.id for p in made.points] != [p["id"] for p in data["points"]]:
        wrong.append("the open points")
    if data.get("strategy"):
        right, got = (flat(spec.plain(s)) for s in (made.strategy, spec.read(data["strategy"])))
        for place in sorted(right.keys() | got.keys()):
            pair = [held.get(place, "nothing") for held in (right, got)]
            if place in FORMULAS:
                if place in case.get("rules", {}):
                    continue
                pair = [same(text) for text in pair]
            if pair[0] != pair[1]:
                wrong.append(f"{place}: {pair[1]} and not {pair[0]}")
    else:
        right, got = write._so_far(made), data["says"]
        wrong += [f"says “{line}”" for line in got if line not in right]
        wrong += [f"does not say “{line}”" for line in right if line not in got]
    return wrong


def outcome(run: dict) -> str:
    """What the person got: rules, choice or no."""
    result = run["result"] or {}
    if not result.get("payload"):
        return "no"
    return {"choose": "choice"}.get(status := result["payload"]["data"]["status"], status)

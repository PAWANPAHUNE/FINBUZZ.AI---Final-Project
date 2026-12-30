"""A rule in the rule book that no code reads is a trap: somebody corrects it and nothing changes.

So every rule is read by some code, or says in its entry why it is not.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from finbuzz.data import rulebook

CODE = Path(rulebook.__file__).parents[1]
ONLY_WORDS = {"data/titles.py", "data/rulebook.py", "services/tax/law.py"}
"""These hold names of rules only to write them nicely or to find them for a question."""


def pattern(node: ast.AST) -> str | None:
    """A text of the code as a pattern: what is put in while it runs may be anything."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return re.escape(node.value)
    if isinstance(node, ast.JoinedStr):
        return "".join(pattern(v) or r"[a-z0-9_.]*" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        sides = pattern(node.left), pattern(node.right)
        return "".join(s or r"[a-z0-9_.]*" for s in sides) if any(sides) else None
    return None


def asked_for() -> list[re.Pattern]:
    found = set()
    for file in CODE.rglob("*.py"):
        if str(file.relative_to(CODE)) in ONLY_WORDS:
            continue
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            made = pattern(node)
            # A text with a dot between two words, and not a sentence.
            if made and re.search(r"[a-z0-9_]\\\.", made) and "\\ " not in made:
                found.add(made)
    return [re.compile(p) for p in found]


ASKED = asked_for()


def read_by_code(name: str) -> bool:
    return any(p.fullmatch(name) for p in ASKED)


@pytest.mark.parametrize("name", rulebook.names())
def test_every_rule_is_read_or_says_why_not(name):
    why = rulebook.not_used(name)
    if read_by_code(name):
        assert not why, f"{name} is read by code but its entry says: {why}"
    else:
        assert len(why) > 20, f"no code reads {name}, and its entry does not say why"


def test_the_check_itself_finds_what_is_read_and_what_is_not():
    assert read_by_code("tax.equity.long_term_free") and read_by_code("stt.delivery.buy")
    assert read_by_code("us.qualified_dividend.preferred.more_than")
    assert not read_by_code("tax.made_up") and not read_by_code("kvp.interest")

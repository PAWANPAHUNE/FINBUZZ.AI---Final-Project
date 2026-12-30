"""Collects the patterns that touch text from files, and builds texts that make a bad one slow."""

from __future__ import annotations

import ast
import importlib
import json
import re
import signal
import subprocess
import sys
from pathlib import Path

INSIDE = Path(__file__).parents[2] / "src/finbuzz/files"
"""Its readers run closed in, where they find one another without a package (files/inside.py)."""
LONG = 20_000
SECONDS = 1.0
"""Of the time of the program, so that a busy machine changes nothing.
A linear pattern needs a few milliseconds for a text of this length."""
_MANY = 50
_CALLS = {"compile", "search", "match", "fullmatch", "split", "findall", "finditer", "sub", "subn"}
_UNITS = [
    " ", "\n", "1", "A", "a", "z", ".", ",", "-", "(", "क", "1,", "1 ", "A.", "A ", "a ", "a-",
    "Rs ", "₹", "\n ", '"', "and ", "not ", "1/", "FY", "A&",
]  # fmt: skip


def patterns(module: str) -> dict[str, re.Pattern]:
    """Those held by a name, and those written inside a function."""
    found = {}
    if module.endswith(".inside"):  # It runs when it is imported, so it is only read.
        source = Path(__file__).parents[2] / "src" / (module.replace(".", "/") + ".py")
    else:
        if str(INSIDE) not in sys.path:
            sys.path.append(str(INSIDE))
        loaded = importlib.import_module(module)
        source = Path(loaded.__file__)
        for name, value in [*vars(loaded).items(), *(
            (f"{c.__name__}.{n}", v) for c in vars(loaded).values()
            if isinstance(c, type) and c.__module__ == module for n, v in vars(c).items()
        )]:  # fmt: skip
            if isinstance(value, re.Pattern):
                found[f"{module}.{name}"] = value
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "re"
            and node.func.attr in _CALLS and node.args
        ):  # fmt: skip
            text = _constant(node.args[0])
            if text is not None:
                flags = re.I if "re.I" in ast.unparse(node) else 0
                pattern = re.compile(text, flags)
                if pattern not in found.values():
                    found[f"{module}:{node.lineno}"] = pattern
    return found


def _constant(node: ast.expr) -> str | bytes | None:
    """The text of a pattern. A part that is put in later counts as one letter."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, (str, bytes)) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "x" for v in node.values)
    return None


def attacks(pattern: re.Pattern) -> list:
    """For every long repeat: what leads to it, then the repeated part many times, then a stop."""
    found = [unit * (LONG // len(unit)) for unit in _UNITS]
    held = isinstance(pattern.pattern, bytes)
    tree = re._parser.parse(pattern.pattern, pattern.flags)
    for before, units in _repeats(list(tree), ""):
        for unit in units:
            pumped = before + unit * (LONG // max(1, len(unit)))
            found += [pumped, pumped + "\x01", pumped + " x"]
    texts = dict.fromkeys(found)
    return [t.encode() for t in texts] if held else list(texts)


def _repeats(items: list, before: str):
    for i, (op, value) in enumerate(items):
        name = str(op)
        lead = before + "".join(_sample(x) for x in items[:i])
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            _, most, body = value
            if most > _MANY:
                one = "".join(_sample(x) for x in body)
                yield lead, {one, *(c for c in " 1aA,.-\n" if _takes(body, c))} - {""}
            yield from _repeats(list(body), lead)
        elif name == "SUBPATTERN":
            yield from _repeats(list(value[-1]), lead)
        elif name == "BRANCH":
            for way in value[1]:
                yield from _repeats(list(way), lead)
        elif name in ("ASSERT", "ASSERT_NOT"):
            yield from _repeats(list(value[1]), lead)
        elif name == "GROUPREF_EXISTS":
            for way in value[1:]:
                yield from _repeats(list(way or []), lead)


def _takes(body, char: str) -> bool:
    items = list(body)
    return len(items) == 1 and str(items[0][0]) in ("IN", "ANY", "NOT_LITERAL") and (
        _sample(items[0], char) == char
    )  # fmt: skip


def _sample(item, wish: str = "") -> str:
    """A short text that this part of a pattern accepts."""
    op, value = item
    name = str(op)
    if name == "LITERAL":
        return chr(value)
    if name == "NOT_LITERAL":
        return next(c for c in (wish or "a", "a", "b") if ord(c) != value)
    if name == "ANY":
        return wish if wish and wish != "\n" else "a"
    if name == "IN":
        return next((c for c in [wish, *"aA1 .,-:/\n(₹$&क"] if c and _in(value, c)), "a")
    if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
        return "".join(_sample(x) for x in value[2]) * max(1, value[0])
    if name == "SUBPATTERN":
        return "".join(_sample(x) for x in value[-1])
    if name == "BRANCH":
        return "".join(_sample(x) for x in value[1][0])
    return ""


def _in(choices, char: str) -> bool:
    turned = False
    hit = False
    for op, value in choices:
        name = str(op)
        if name == "NEGATE":
            turned = True
        elif name == "LITERAL":
            hit = hit or ord(char) == value
        elif name == "RANGE":
            hit = hit or value[0] <= ord(char) <= value[1]
        elif name == "CATEGORY":
            kind = str(value).removeprefix("CATEGORY_")
            what = {"SPACE": r"\s", "DIGIT": r"\d", "WORD": r"\w"}.get(kind.removeprefix("NOT_"))
            if what:
                hit = hit or bool(re.match(what, char)) != kind.startswith("NOT_")
    return hit != turned


def slow(module: str) -> list[str]:
    """The names of the patterns that take too long. Each one is tried where it can be killed."""
    found, skip = [], 0
    names = list(patterns(module))
    while skip < len(names):
        try:
            done = subprocess.run(
                [sys.executable, __file__, module, str(skip)], capture_output=True, text=True,
                timeout=120, cwd=Path(__file__).parents[2],
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            return [*found, f"{module}: more than 120 seconds in all"]
        lines = [json.loads(x) for x in done.stdout.splitlines()]
        if done.returncode == 0 and lines[-1] == "end":
            return found
        if not lines or done.returncode != -signal.SIGVTALRM:
            raise RuntimeError(done.stderr[-2000:])
        at, attack = lines[-1]
        found.append(f"{names[at]} on {attack!r}")
        skip = at + 1
    return found


def _try_all(module: str, skip: int) -> None:
    signal.signal(signal.SIGVTALRM, signal.SIG_DFL)
    for at, pattern in enumerate(patterns(module).values()):
        if at < skip:
            continue
        for text in attacks(pattern):
            print(json.dumps([at, str(text[:40])]), flush=True)
            signal.setitimer(signal.ITIMER_VIRTUAL, SECONDS)
            for _ in pattern.finditer(text):
                pass
            signal.setitimer(signal.ITIMER_VIRTUAL, 0)
    print('"end"', flush=True)


if __name__ == "__main__":
    sys.path[:0] = ["src", "."]
    _try_all(sys.argv[1], int(sys.argv[2]))

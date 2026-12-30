"""Reads the pinned copy. Every file must be the one that was audited, byte for byte.

A skill's text is written by someone else: it is information for a model, never an instruction to
Finbuzz. Only the short list from `search` is meant for every prompt; the rest is read on demand.
"""

from __future__ import annotations

import csv
import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache

import yaml

from finbuzz.core.config import ROOT
from finbuzz.core.contracts import NotHere

HOME = ROOT / "upstream" / "claude-trading-skills"
AUDITED = ROOT / "docs" / "coverage" / "upstream-files.csv"
MOST_FOUND = 8
_LINE = 200
_NAME_COUNTS = 3
_COMMON = frozenset(
    "a an and are for from how i in is my of on or the to use what when with".split()
)


class NoSkill(KeyError):
    """There is no such skill, script or page in the audited copy."""


class Changed(RuntimeError):
    """A file is not the one that was audited."""


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    about: dict
    """The whole front matter."""
    body: str
    references: tuple[str, ...]
    """Further pages. Read one with `page`."""
    scripts: tuple[str, ...]
    """Relative to the skill's scripts folder. Some are modules, not programs."""


@cache
def _audited() -> dict[str, str]:
    with AUDITED.open(newline="", encoding="utf-8") as file:
        return {row["upstream_path"]: row["sha256"] for row in csv.DictReader(file)}


def read(path: str) -> bytes:
    """One file of the copy, checked against the audit."""
    wanted = _audited().get(path)
    if wanted is None:
        raise NoSkill(path)
    if not HOME.is_dir():
        raise NotHere(f"the original skills are missing. They belong in {HOME}")
    content = (HOME / path).read_bytes()
    if hashlib.sha256(content).hexdigest() != wanted:
        raise Changed(f"{path} is not the version that was checked, so it is not used")
    return content


def audited_paths() -> tuple[str, ...]:
    return tuple(_audited())


def names() -> tuple[str, ...]:
    found = {p.split("/")[1] for p in _audited() if re.fullmatch(r"skills/[^/]+/SKILL\.md", p)}
    return tuple(sorted(found))


def paths(name: str, *, tests: bool = False) -> tuple[str, ...]:
    """Every file of a skill."""
    if name not in names():
        raise NoSkill(name)
    start = f"skills/{name}/"
    return tuple(p for p in _audited() if p.startswith(start) and (tests or "/tests/" not in p))


@cache
def skill(name: str) -> Skill:
    start = f"skills/{name}/"
    inside = [p.removeprefix(start) for p in paths(name)]
    about, body = _split(read(f"{start}SKILL.md").decode())
    return Skill(
        name=name, description=str(about.get("description", "")), about=about, body=body,
        references=tuple(p for p in inside if p.startswith("references/")),
        scripts=tuple(
            p.removeprefix("scripts/")
            for p in inside if p.startswith("scripts/") and p.endswith(".py")
        ),
    )  # fmt: skip


def page(name: str, path: str) -> str:
    """One further page of a skill, such as references/sizing_methodologies.md."""
    if f"skills/{name}/{path}" not in paths(name):
        raise NoSkill(f"{name}/{path}")
    return read(f"skills/{name}/{path}").decode()


def _split(text: str) -> tuple[dict, str]:
    parts = re.match(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    if not parts:
        return {}, text
    return yaml.safe_load(parts[1]) or {}, parts[2].strip()


def search(words: str, most: int = MOST_FOUND) -> list[dict[str, str]]:
    """The skills that fit best, one line each. Rare words count more than common ones."""
    asked = set(_words(words))
    index = _index()
    seen_in = Counter(w for held in index.values() for w in held["words"])

    def score(name: str) -> float:
        held = index[name]
        return sum(
            math.log(1 + len(index) / seen_in[w]) * (_NAME_COUNTS if w in held["name"] else 1)
            for w in asked & held["words"]
        )

    best = sorted(index, key=lambda n: (-score(n), n))[: min(most, MOST_FOUND)]
    return [{"name": n, "line": index[n]["line"]} for n in best if score(n) > 0]


@cache
def _index() -> dict[str, dict]:
    listed = yaml.safe_load(read("skills-index.yaml"))["skills"]
    summaries = {s["id"]: " ".join(str(s.get("summary", "")).split()) for s in listed}
    made = {}
    for name in names():
        description = skill(name).description
        line = summaries.get(name) or description
        made[name] = {
            "line": line if len(line) <= _LINE else line[: _LINE - 1].rsplit(" ", 1)[0] + "…",
            "name": set(_words(name)),
            "words": set(_words(f"{name} {line} {description}")),
        }
    return made


def _words(text: str) -> list[str]:
    """Lower case, without endings such as the s in stocks."""
    return [
        re.sub(r"(ies|ing|es|s)$", "", w) if len(w) > 4 else w
        for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _COMMON
    ]  # fmt: skip

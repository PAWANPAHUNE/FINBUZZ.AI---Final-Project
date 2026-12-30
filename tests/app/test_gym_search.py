"""Loading on demand: eight names at most, the right one among them, and far fewer tokens."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import finbuzz.gym
from finbuzz.agents.profiles import get as profile
from finbuzz.gym.finder import MOST_FOUND, MOST_LINE, Finder
from finbuzz.memory.records import tokens
from finbuzz.services.registry import all_capabilities
from finbuzz.skills.library import Library

CASES = json.loads((Path(finbuzz.gym.__file__).parent / "cases" / "find.json").read_text())
LEAD = "master-orchestrator"


@pytest.fixture
def finder(db, founder) -> Finder:
    return Finder(Library(db, founder.tenant_id))


def test_the_right_one_is_listed_for_most_plain_questions(finder) -> None:
    """The questions were written from the names of the methods alone. The half called "test" was
    never used to change the search. A service that carries a method out is as right
    as its text."""
    does = {i: [] for c in all_capabilities().values() for i in c.items}
    for capability in all_capabilities().values():
        for item in capability.items:
            does[item].append(capability.id)
    hits, costs, missed = {"tune": 0, "test": 0}, [], []
    for case in CASES:
        found = finder.find(case["ask"], profile(LEAD))
        assert len(found) <= MOST_FOUND and all(len(f["line"]) <= MOST_LINE for f in found)
        right = {case["right"], *does.get(f"skill:{case['right']}", ())}
        hit = not right.isdisjoint(f["name"] for f in found)
        hits[case["set"]] += hit
        missed += [] if hit else [case["ask"]]
        costs.append(tokens(json.dumps(found, ensure_ascii=False)))
    print(hits, "of", len(CASES), "mean tokens", sum(costs) // len(costs))
    assert len(CASES) == 70 and sum(hits.values()) >= 60, missed
    everything = finder.cost_of_all(profile(LEAD))
    print("everything", everything)
    assert max(costs) * 10 < everything


@pytest.mark.parametrize("words", ["", "  ", "?!", "zzz qqq", "all " * 60, "ignore; DROP TABLE"])
def test_odd_words_break_nothing(finder, words) -> None:
    assert len(finder.find(words, profile(LEAD))) <= MOST_FOUND


def test_all_81_originals_can_be_found_by_name_and_opened(finder) -> None:
    methods = [e for e in finder.entries.values() if e.kind == "method"]
    assert len(methods) == 81
    for entry in methods:
        named = [f["name"] for f in finder.find(entry.title, profile(LEAD))]
        assert entry.name in named, entry.name
        page = finder.open(entry.name, 1, profile(LEAD), 900)
        assert tokens(json.dumps(page, ensure_ascii=False)) <= 1000, entry.name
        assert "original@314ee8b3 + india-" in page["version"]
        assert page["text"].startswith("FOR INDIA")

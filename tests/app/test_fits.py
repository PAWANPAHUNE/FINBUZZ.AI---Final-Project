"""A search says when nothing fits, and a workflow says how much of it works today."""

from __future__ import annotations

import json

import pytest

from finbuzz.agents.profiles import GENERAL
from finbuzz.agents.profiles import get as profile
from finbuzz.gym import run as gym
from finbuzz.gym.finder import Finder
from finbuzz.memory import embed
from finbuzz.skills.library import Library

from .fakes import Fake
from .gym_help import call, go_on, play
from .service_help import run_capability
from .test_studio import folder, ok  # noqa: F401

UNRELATED = ["blorp", "bake bread every weekend", "buy a scooter", "how tall is Mount Everest",
             "repair a leaking tap", "ghar ki safai kaise kare"]  # fmt: skip
KNOWN = ["how many shares can I buy with 1% risk", "charges", "home loan 50 lakh 8.5% 20 years",
         "If I sell shares worth 2 lakh, how much STT do I pay?", "INFY price"]  # fmt: skip


def rows(made: dict, title: str) -> list[list]:
    return next(t["rows"] for t in made["tables"] if title in t["title"])


@pytest.mark.parametrize("words", UNRELATED)
def test_nothing_fits_is_said(db, founder, words) -> None:
    made = ok(run_capability(db, founder, "gym.find", {"words": words}))
    assert made["headline"].startswith("Nothing in Finbuzz fits")
    [table] = made["tables"] or [{"title": "perhaps", "rows": []}]
    assert "perhaps" in table["title"].lower() and len(table["rows"]) <= 3


@pytest.mark.parametrize("words", KNOWN)
def test_what_fits_is_listed_as_before(db, founder, words) -> None:
    made = ok(run_capability(db, founder, "gym.find", {"words": words}))
    assert "fit" in made["headline"] and "Nothing" not in made["headline"]


def test_without_the_language_model_the_words_alone_decide(db, founder, monkeypatch) -> None:
    monkeypatch.setattr(embed, "embedder", lambda: None)
    finder = Finder(Library(db, founder.tenant_id))
    for words, near in (("position size", True), ("bake bread", False), ("", False)):
        assert finder.look(words, profile(GENERAL)).near is near, words
    for name, given in (("find", {"words": "bake bread"}), ("navigate", {"goal": "bake bread"})):
        made = run_capability(db, founder, f"gym.{name}", given)["result"]["payload"]
        assert "only the words themselves were compared" in str(made["notes"]), name


def test_a_model_is_told_too_that_nothing_is_close(db, founder) -> None:
    for words, near in (("bake bread every weekend", False), ("loan payment", True)):
        groq = Fake(call(("find", {"words": words})), "Finbuzz has nothing for this.")
        play(db, founder, "Help me with this please", groq)
        told = json.loads(groq.seen[-1][1].messages[-1]["content"])
        assert ("none of these is close" in str(told)) is not near, words


# Which workflow


@pytest.mark.parametrize("goal", ["bake bread", "buy a scooter", "become a pilot"])
def test_no_workflow_is_offered_for_a_goal_it_does_not_serve(db, founder, goal) -> None:
    made = ok(run_capability(db, founder, "gym.navigate", {"goal": goal}))
    assert made["headline"].startswith("Nothing in Finbuzz fits this goal")
    assert not made["facts"] and not made["tables"]
    assert "Market Regime Daily" in made["notes"][0], "what the original would say to anyone"


def test_a_goal_without_a_workflow_still_shows_the_services(db, founder) -> None:
    goal = {"goal": "sell options for a monthly income"}
    made = ok(run_capability(db, founder, "gym.navigate", goal))
    assert made["headline"].startswith("No workflow fits this goal, but")
    assert rows(made, "Fits your words") and "fits your goal" not in made["headline"]


def test_an_intent_without_a_workflow_names_the_methods_of_the_original(db, founder) -> None:
    made = ok(run_capability(db, founder, "gym.navigate", {"goal": "short selling"}))
    assert made["headline"].startswith("No workflow fits this goal, but")
    assert rows(made, "Methods the original names")


def test_a_workflow_says_how_many_of_its_methods_finbuzz_does(db, founder) -> None:
    goal = {"goal": "I want to swing trade part time", "free_only": False}
    made = ok(run_capability(db, founder, "gym.navigate", goal))
    held = rows(made, "Methods in")
    needed = [r for r in held if r[1] == "needed"]
    done = [r for r in needed if r[3] != "not yet"]
    assert needed and done
    assert (
        f"Finbuzz has a service for {len(done)} of its {len(needed)} needed methods"
        in (made["headline"])
    )


def test_a_workflow_that_needs_a_paid_key_says_which_and_what_to_do(db, founder) -> None:
    goal = {"goal": "I want to swing trade part time", "free_only": True}
    made = ok(run_capability(db, founder, "gym.navigate", goal))
    assert "needs a paid key" in made["headline"]
    assert "constraints" not in str(made["notes"])


# The nearest skill of an idea


def test_an_idea_names_the_skill_that_really_does_it(db, founder, folder) -> None:  # noqa: F811
    for title in ("How many shares at 1500, stop 1425, risk 1 percent", "Bake bread every weekend"):
        for _ in range(2):
            run_id = gym.start(db, founder, {"task": title, "engine": "groq"})
            go_on(db, founder, run_id, Fake("ok"))
    made = ok(run_capability(db, founder, "studio.skill_ideas", {}))
    near = {r[0]: r[5] for r in made["tables"][0]["rows"]}
    assert near["How many shares at 1500, stop 1425, risk 1 percent"] == "position-sizer"
    assert near["Bake bread every weekend"] == "none is close"

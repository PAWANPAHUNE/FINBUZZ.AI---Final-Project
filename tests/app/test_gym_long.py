"""Long runs: many compactions, budgets, and going on where it stopped."""

from __future__ import annotations

import json

import pytest

from finbuzz.agents.profiles import Budget, all_profiles
from finbuzz.gym import engine
from finbuzz.models.contracts import Usage
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fakes import Fake
from .gym_help import call, held, move, play, text
from .test_base_holds import OPEN, source

LEAD = "master-orchestrator"
RULES = ["Never more than 5% in one company", "Nothing in companies below 500 crore"]


class Page(kit.Given):
    number: int


@pytest.fixture
def long_run(monkeypatch):
    def page(ctx: kit.Context, given: Page) -> kit.Answer:
        return kit.Answer(
            headline=f"Page {given.number} has {1000 + given.number} words.",
            notes=["filler " * 300], sources=[source(OPEN)],
        )  # fmt: skip

    about = {"service": "Data & Rulebook", "title": "Page", "does": "Reads a page"}
    cap = kit.Capability(id="test.page", takes=Page, run=page, **about)
    monkeypatch.setitem(all_capabilities(), "test.page", cap)
    big = all_profiles()[LEAD].model_copy(
        update={"budget": Budget(calls=40, tokens=400_000, minutes=60)}
    )
    monkeypatch.setitem(all_profiles(), LEAD, big)


@pytest.mark.parametrize("kind", ["groq", "claude"])
def test_limits_and_decisions_survive_more_than_ten_compactions(
    db, founder, long_run, monkeypatch, kind
) -> None:
    small = engine.Kind("structured" if kind == "groq" else "research",
                        engine.GROQ.models if kind == "groq" else engine.CLAUDE_KIND.models,
                        4200, 900, 800, engine.RULES)  # fmt: skip
    monkeypatch.setattr("finbuzz.gym.work.GROQ" if kind == "groq"
                        else "finbuzz.gym.work.CLAUDE_KIND", small)  # fmt: skip
    turn = {"n": 0}

    def reply(request):
        turn["n"] += 1
        n = turn["n"]
        if n > 36:
            said = "Page 36 has 1,036 words [r36]."
            return said if kind == "groq" else move(answer=said)
        wanted = [("use", {"name": "test.page", "values": {"number": n}})]
        if n == 2:
            wanted.append(("decide", {"what": "Leave out XYZ Ltd", "why": "Its accounts are late"}))
        return call(*wanted) if kind == "groq" else move(*wanted)

    model = Fake(reply)
    run = play(db, founder, "Read all pages", limits=RULES, engine=kind, **{kind: model})

    assert run["status"] == "done", run["reason"]
    pages = [s for s in run["steps"] if s["name"] == "run capsule"]
    assert len(pages) >= 10
    last = json.dumps(model.seen[-1][1].messages, ensure_ascii=False)
    for kept in (*RULES, "Leave out XYZ Ltd", "Its accounts are late", "Read all pages"):
        assert kept in last, kept
    assert "[r36]" in text(run) and "1,036" in text(run)
    assert len(held(run)["parts"]) == 36, "nothing that was found is lost"


def test_at_the_end_of_its_tokens_it_answers_with_what_it_has(
    db, founder, long_run, monkeypatch
) -> None:
    tight = Budget(calls=40, tokens=5000, minutes=60)
    monkeypatch.setitem(
        all_profiles(), LEAD, all_profiles()[LEAD].model_copy(update={"budget": tight})
    )

    def reply(request):
        n = sum(m["role"] == "assistant" for m in request.messages) + 1
        if not request.tools:
            return "Page 1 has 1,001 words [r1]."
        made = call(("use", {"name": "test.page", "values": {"number": n}}))
        return made.model_copy(update={"usage": Usage(input_tokens=1500, output_tokens=100)})

    groq = Fake(reply)
    run = play(db, founder, "Read all pages", groq)

    assert len(groq.seen) == 5
    assert run["result"]["status"] == "partial" and "tokens are used" in held(run)["ended"]
    assert "last turn" in groq.seen[-1][1].messages[-1]["content"]

"""One meter for all model calls of a task, looked at before each of them."""

from __future__ import annotations

import json

import pytest

from finbuzz.agents.profiles import Budget, all_profiles
from finbuzz.harness import runs
from finbuzz.models.contracts import Reply
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, held, move, play, text, use
from .test_base_holds import OPEN, Nothing, source

LEAD = "master-orchestrator"


@pytest.fixture
def small(monkeypatch):
    def room(calls: int, tokens: int = 80_000) -> None:
        made = Budget(calls=calls, tokens=tokens, minutes=5)
        profile = all_profiles()[LEAD].model_copy(update={"budget": made})
        monkeypatch.setitem(all_profiles(), LEAD, profile)

    return room


@pytest.fixture
def asks_models(monkeypatch):
    """A service that calls a model three times."""

    def run(ctx: kit.Context, given: Nothing) -> kit.Answer:
        for n in range(3):
            ctx.model("structured", "studio.trial", f"part {n}")
        return kit.Answer(headline="Done", sources=[source(OPEN)])

    made = kit.Capability(id="test.asks", service="Data & Rulebook", title="It", does="Does it",
                          takes=Nothing, run=run)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "test.asks", made)


def wrong(n: int) -> str:
    return f"The payment is ₹{n}{n},{n}{n}{n}."


def cut(run: dict) -> str:
    return " ".join(n for n in run["result"]["payload"]["notes"] if "cut short" in n)


@pytest.mark.parametrize("calls", [2, 3])
def test_corrections_stay_inside_the_budget(db, founder, small, calls) -> None:
    small(calls)
    groq = Fake(call(use("sums.loan", **LOAN)), *(wrong(n) for n in range(1, 6)))
    run = play(db, founder, LOAN_TASK, groq)
    assert len(groq.seen) == calls == held(run)["calls"]
    assert f"all {calls} model calls are used" in cut(run)
    assert run["result"]["status"] == "partial" and held(run)["removed"] == 1


@pytest.mark.parametrize("engine", ["groq", "claude"])
def test_models_inside_a_service_count_before_they_are_called(
    db, founder, small, asks_models, engine
) -> None:
    small(3)
    say = move if engine == "claude" else call
    view = Reply(text=json.dumps({"answers": []}), data={"answers": []})
    models = {engine: Fake(say(use("test.asks")), view, view, view, view)}
    if engine == "claude":  # The service's own calls go to Groq.
        models = {
            "claude": Fake(move(use("test.asks")), move(answer="Done.")),
            "groq": Fake(*[view] * 4),
        }
    run = play(db, founder, "Do it", engine=engine, **models)
    made = sum(len(m.seen) for m in models.values())
    assert made <= 3, "one is kept for the answer"
    assert made == sum(s["kind"] == "model" for s in run["steps"])


def test_a_quick_task_never_makes_more_than_two_calls(db, founder) -> None:
    four = [("use", {"name": "studio.review_skill", "values": {"name": "position-sizer"}})] * 4
    claude = Fake(move(*four), move(answer="It was not looked at."))
    run = play(db, founder, "Review", claude=claude, engine="claude", effort="quick")
    assert run["status"] == "done", run["reason"]
    assert len(claude.seen) == 2 and held(run)["calls"] == 2
    assert "cut short" in cut(run)


def test_a_judgement_needs_a_call_that_is_left(db, founder, small) -> None:
    small(2)
    groq = Fake(call(use("sums.loan", **LOAN)), "You should buy RELIANCE, it is undervalued.")
    claude = Fake(move(answer="No."))
    run = play(db, founder, LOAN_TASK, groq, claude=claude)
    assert not claude.seen
    assert "RELIANCE" not in str(run["result"]), "Groq's opinion is never shown"
    assert "₹43,391.16" in text(run), "what the service worked out is"
    assert "judgement" in str(run["result"]["payload"]["notes"])


def test_a_service_gets_what_is_left_and_the_answer_keeps_one(
    db, founder, small, asks_models
) -> None:
    small(4)
    script = [call(use("test.asks")), "a", "b", "The end."]
    run = play(db, founder, "Do it", Fake(*script))
    assert held(run)["calls"] == 4
    assert runs.read(db, founder, run["id"])["status"] == "done"

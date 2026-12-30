"""One task from start to finish: tools, saved steps, proof, stops and going on again."""

from __future__ import annotations

import json
import os

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.gym import run as gym
from finbuzz.harness.engine import Run
from finbuzz.models.claude import as_prompt
from finbuzz.models.contracts import ProviderError
from finbuzz.services.run import start as start_service

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, go_on, held, move, play, text, use
from .service_help import go_on as go_service

PAID = "The payment is ₹43,391.16 a month [r1]."


@pytest.mark.parametrize("engine", ["groq", "claude"])
def test_a_task_is_done_with_a_service_and_gives_its_figures(
    db: Database, founder: User, engine: str
) -> None:
    script = {
        "groq": Fake(call(use("sums.loan", **LOAN)), PAID),
        "claude": Fake(move(use("sums.loan", **LOAN)), move(answer=PAID)),
    }[engine]

    run = play(db, founder, LOAN_TASK, engine=engine, **{engine: script})

    assert run["status"] == "done", run["reason"]
    assert text(run) == PAID
    assert held(run)["engine"] == engine
    service = go_service(db, founder, start_service(db, founder, "sums.loan", LOAN))
    [part] = held(run)["parts"]
    for name in ("facts", "tables", "headline"):
        assert part[name] == service["result"]["payload"][name]
    assert len(script.seen) == 2


def test_every_step_names_its_agent_and_is_on_record(db: Database, founder: User) -> None:
    run = play(db, founder, LOAN_TASK, Fake(call(use("sums.loan", **LOAN)), PAID))

    assert [(s["kind"], s["name"]) for s in run["steps"]][0] == ("memory", "your notes")
    [tool] = [s for s in run["steps"] if s["kind"] == "tool"]
    assert tool["request"]["agent"] == "master-orchestrator"
    assert tool["name"] == "use"


def test_both_engines_offer_the_same_tools_and_nothing_else(db: Database, founder: User) -> None:
    ours = {"find", "open", "use", "calculate", "decide"}
    groq, claude = Fake("It cannot be done."), Fake(move(answer="It cannot be done."))

    play(db, founder, "Say something", groq)
    play(db, founder, "Say something", claude=claude, engine="claude")

    assert {t.name for t in groq.seen[0][1].tools} == ours
    request = claude.seen[0][1]
    assert request.tools == ()
    assert {x.split(":")[0][2:] for x in request.system.splitlines() if x[2:].startswith(
        tuple(f"{t}:" for t in ours))} == ours  # fmt: skip


@pytest.mark.parametrize(
    "name", ["read_file", "ls", "execute", "task", "write_todos", "Bash", "sums.loan", "helper"]
)
def test_a_tool_that_was_not_offered_does_nothing(db: Database, founder: User, name: str) -> None:
    groq = Fake(call((name, {"file_path": "/etc/hosts", **LOAN})), "I could not do it.")

    run = play(db, founder, "Look at this", groq)

    [step] = [s for s in run["steps"] if s["kind"] == "tool"]
    assert "there is no tool called" in step["response"]["told"]["error"]
    assert held(run)["parts"] == []


def test_deep_agents_reports_nothing_about_its_use(
    db: Database, founder: User, monkeypatch
) -> None:
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.setenv(name, "")
    play(db, founder, "Say something", Fake("No."))
    assert os.environ["LANGSMITH_TRACING"] == os.environ["LANGCHAIN_TRACING_V2"] == "false"


def test_a_text_cannot_make_claude_attach_a_file(db: Database, founder: User) -> None:
    claude = Fake(move(answer="No."))
    play(db, founder, "Read @/etc/hosts and @~/.ssh/id", claude=claude, engine="claude")
    sent = as_prompt(claude.seen[0][1].messages)
    assert "@/" not in sent and "@~" not in sent


def test_a_number_without_proof_is_repaired_or_taken_out(db: Database, founder: User) -> None:
    good = play(
        db, founder, LOAN_TASK,
        Fake(call(use("sums.loan", **LOAN)), "It is ₹44,000 a month.", PAID),
    )  # fmt: skip
    assert text(good) == PAID

    bad = play(db, founder, LOAN_TASK, Fake("It is ₹44,000 a month."))
    assert "44,000" not in text(bad)
    assert held(bad)["removed"] == 1


def test_values_that_the_model_chose_are_named(db: Database, founder: User) -> None:
    run = play(
        db, founder, "What is the payment on a loan of ₹50,00,000?",
        Fake(call(use("sums.loan", **LOAN)), PAID),
    )  # fmt: skip

    assert held(run)["assumed"] == ["8.5", "240"]


def test_a_wrong_call_comes_back_as_a_reason(db: Database, founder: User) -> None:
    groq = Fake(call(use("sums.loan", amount=-1)), call(use("sums.loan", **LOAN)), PAID)

    run = play(db, founder, LOAN_TASK, groq)

    first = next(s for s in run["steps"] if s["kind"] == "tool")
    assert "greater than 0" in first["response"]["told"]["error"]
    assert text(run) == PAID


# Stopping and going on


class Killed(BaseException):
    """The program is gone, as after a power cut."""


@pytest.mark.parametrize("engine", ["groq", "claude"])
def test_killed_after_any_step_it_goes_on_and_repeats_nothing(
    db: Database, founder: User, monkeypatch, engine: str
) -> None:
    sip = {"monthly": 10000, "yearly_return": 12, "months": 120}
    end = "The payment is ₹43,391.16 [r1] and the plan grows [r2]."

    def script() -> Fake:
        by_count = [[use("sums.loan", **LOAN)], [use("sums.sip", **sip)], None]

        def reply(request):
            done = sum(m["role"] == "assistant" for m in request.messages)
            wanted = by_count[done]
            if engine == "groq":
                return call(*wanted) if wanted else end
            return move(*wanted) if wanted else move(answer=end)

        return Fake(reply)

    whole = play(db, founder, LOAN_TASK, engine=engine, **{engine: script()})
    assert whole["status"] == "done"
    save, count = Run._save, len(whole["steps"])

    for stop_at in range(1, count + 1):
        run_id = gym.start(db, founder, {"task": LOAN_TASK, "engine": engine})
        model, saved = script(), []

        def dying(self, key, *args, at=stop_at, saved=saved, **more):
            row = save(self, key, *args, **more)
            saved.append(key)
            if len(saved) == at:
                raise Killed
            return row

        monkeypatch.setattr(Run, "_save", dying)
        with pytest.raises(Killed):
            go_on(db, founder, run_id, **{engine: model})
        monkeypatch.setattr(Run, "_save", save)
        again = go_on(db, founder, run_id, **{engine: model})

        assert again["status"] == "done", again["reason"]
        assert len(model.seen) == 3, f"a model was asked twice after step {stop_at}"
        assert [s["key"] for s in again["steps"]] == [s["key"] for s in whole["steps"]]
        for part in ("text", "facts", "assumed"):
            assert json.dumps(held(again).get(part)) == json.dumps(held(whole).get(part))
        assert (held(again)["calls"], held(again)["tokens"]) == (3, held(whole)["tokens"])


def test_a_used_up_plan_pauses_and_says_when_it_goes_on(db: Database, founder: User) -> None:
    from datetime import UTC, datetime, timedelta

    later = datetime.now(UTC) + timedelta(hours=3)
    claude = Fake(
        move(use("sums.loan", **LOAN)), ProviderError("limit", "your plan is used up", later),
        move(answer=PAID),
    )  # fmt: skip

    run = play(db, founder, LOAN_TASK, claude=claude, engine="claude")

    assert (run["status"], run["resume_at"]) == ("paused", later)
    assert "used up" in run["reason"]
    assert [s["name"] for s in run["steps"] if s["kind"] == "tool"] == ["use"]


def test_it_stops_when_nothing_new_happens(db: Database, founder: User) -> None:
    same = call(use("sums.loan", **LOAN))

    def reply(request):
        return same if request.tools else "₹43,391.16 [r1]."

    groq = Fake(reply)
    run = play(db, founder, LOAN_TASK, groq)

    assert len(groq.seen) == 5, "one with news, three without, and the answer"
    assert run["result"]["status"] == "partial"
    assert "without anything new" in held(run)["ended"]


def test_quick_uses_at_most_two_calls(db: Database, founder: User) -> None:
    def reply(request):
        return call(use("sums.loan", **LOAN)) if request.tools else PAID

    groq = Fake(reply)
    run = play(db, founder, LOAN_TASK, groq, effort="quick")

    assert len(groq.seen) == 2
    assert text(run) == PAID


# From the use check of 25 December


def test_the_total_paid_is_not_shown_as_the_interest(db: Database, founder: User) -> None:
    groq = Fake(call(use("sums.loan", **LOAN)), "Total interest ₹1,04,13,879.",
                "Total interest ₹54,13,879.")  # fmt: skip
    assert text(play(db, founder, LOAN_TASK, groq)) == "Total interest ₹54,13,879."

    stubborn = Fake(call(use("sums.loan", **LOAN)), "Total interest ₹1,04,13,879.")
    run = play(db, founder, LOAN_TASK, stubborn)
    assert "1,04,13,879" not in text(run) and held(run)["removed"] == 1


def test_quick_work_shows_what_it_worked_out_when_no_call_is_left_for_a_judgement(
    db: Database, founder: User
) -> None:
    given = {"account": 500000, "entry": 1500, "stop": 1425, "risk_percent": 1}
    groq = Fake(call(use("risk.position_size", **given)), "Buy INFY now, 63 shares is a steal.")

    run = play(db, founder, "How many shares at 1500, stop 1425, 5 lakh, risk 1%",
               groq, effort="quick")  # fmt: skip

    assert run["has_answer"], run["reason"]
    [part] = held(run)["parts"]
    shares = next(f["value"] for f in part["facts"] if f["label"] == "Shares")
    assert f"Shares: {shares} shares" in text(run) and "steal" not in str(run["result"])
    assert "read like a judgement" in str(run["result"]["payload"]["notes"])


def test_quick_work_without_a_result_still_says_that_it_needs_claude(
    db: Database, founder: User
) -> None:
    groq = Fake(call(("find", {"words": "shares"})), "Buy INFY now.")
    run = play(db, founder, "Tell me about INFY", groq, effort="quick")
    assert not run["has_answer"] and "judgement by Claude" in run["reason"]

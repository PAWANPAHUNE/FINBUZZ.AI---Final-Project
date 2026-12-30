"""The story of a task in the Gym: what was asked, chosen, found, checked and proven."""

from __future__ import annotations

import pytest

from finbuzz.agents.profiles import all_profiles
from finbuzz.gym import run as gym
from finbuzz.harness.engine import Run
from finbuzz.models import prompts
from finbuzz.models.contracts import Reply
from finbuzz.web.story import build

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, go_on, move, play, use

GOOD = "The payment is ₹43,391.16 a month [r1], for 240 months."


def story(db, user, run_id) -> dict:
    return build.read(db, user, run_id).model_dump(mode="json")


def turn(told: dict, id_: str) -> dict:
    return next(t for t in told["work"] if t["id"] == id_)


@pytest.fixture
def loan(db, founder) -> dict:
    """Two turns of Claude: it uses a service and answers."""
    said = (move(use("sums.loan", **LOAN), why="It fits"), move(answer=GOOD))
    return story(db, founder, play(db, founder, LOAN_TASK, claude=Fake(*said),
                                   engine="claude")["id"])  # fmt: skip


def test_the_turns_stand_in_order_with_who_did_what(loan) -> None:
    assert [(t["id"], t["kind"], t["parent"]) for t in loan["work"]] == [
        ("memory", "source", None), ("turn:1", "model", None),
        ("turn:1:do:0", "service", "turn:1"), ("turn:2", "model", None),
    ]  # fmt: skip
    chose, did = turn(loan, "turn:1"), turn(loan, "turn:1:do:0")
    assert chose["came"] == "Wants to use “Loan payment”" and chose["why"] == "It fits"
    assert did["asked"] == "Amount: 50,00,000; Yearly rate: 8.5; Months: 240"
    assert did["came"] == "The payment is ₹43,391.16 a month." and did["ref"] == "r1"
    assert did["found_by"].startswith("It was offered at the start. ")
    assert "“payment”" in did["found_by"], "the words of the task that led to it"
    assert did["model_saw"] == "figures" and did["agent"]["name"] == "Lead agent"
    assert loan["run"]["title"] == LOAN_TASK and loan["plan"] == []


def test_each_figure_leads_to_its_turn_or_to_your_words(loan) -> None:
    refs = {r["text"]: r for r in loan["answer_refs"]}
    assert list(refs) == ["₹43,391.16", "240"]
    paid = refs["₹43,391.16"]
    assert paid["proof"] == "service" and paid["turns"][0] == "turn:1:do:0"
    assert paid["label"] == "Monthly payment" and paid["how"].startswith("amount x r")
    assert GOOD[paid["start"] : paid["end"]] == "₹43,391.16"
    assert refs["240"]["proof"] == "you"
    assert loan["checks"]["proven"] == 2 and loan["checks"]["removed"] == 0


def test_code_and_model_both_have_their_part_in_it(loan) -> None:
    assert loan["made_by"]["by"] == "both"
    assert loan["made_by"]["says"].startswith("Code worked out the figures.")


def test_an_answer_from_the_model_alone_is_said_to_be_one(db, founder) -> None:
    run = play(db, founder, "What is a share?", Fake("A part of a company."))
    told = story(db, founder, run["id"])
    assert told["made_by"]["by"] == "model"
    assert "No service and no sum" in told["made_by"]["says"]


def test_the_context_says_what_went_along_and_how_full_it_was(loan) -> None:
    held = loan["context"]
    assert [w["of"] for w in held["window"]] == [24_000, 24_000]
    parts = {p["what"]: p["about_tokens"] for p in held["parts"]}
    assert parts["The rules and the role"] > 100 and parts["What the steps brought"] > 20
    assert "sums.loan" in [o["id"] for o in held["offered"]]
    assert all(o["why"] for o in held["offered"])
    assert held["holdings"] == {"used": False, "model_saw": "nothing", "turns": [],
                                "says": "Nothing you own was read for this."}  # fmt: skip
    assert [x["what"] for x in held["left_out"]] == [
        "12 more rows of “Balance at the end of each year” in “Loan payment” [r1]"
    ]
    assert loan["not_recorded"] == []


def test_a_repair_is_told_with_what_was_wrong_and_who_put_it_right(db, founder) -> None:
    said = (move(use("sums.loan", **LOAN)), move(answer=f"{GOOD} Fees are ₹99,999."),
            move(answer=GOOD))  # fmt: skip
    told = story(db, founder, play(db, founder, LOAN_TASK, claude=Fake(*said),
                                   engine="claude")["id"])  # fmt: skip
    [round_] = told["checks"]["rounds"]
    assert (round_["turn"], round_["found"], round_["repaired_by"]) == \
        ("turn:2", ["₹99,999"], "turn:3")  # fmt: skip
    assert told["checks"]["corrected"] == 1 and told["checks"]["removed"] == 0
    assert [c["result"] for c in told["checks"]["checks"]] == ["found", "passed", "passed"]
    assert turn(told, "turn:2")["came"].endswith("Finbuzz's check sent it back")
    assert turn(told, "turn:3")["title"] == "Wrote the answer again"


def test_a_figure_that_was_taken_out_is_not_called_corrected(db, founder) -> None:
    wrong = f"{GOOD} Fees are ₹99,999."
    groq = Fake(call(use("sums.loan", **LOAN)), *[Reply(text=wrong)] * 3)
    told = story(db, founder, play(db, founder, LOAN_TASK, groq)["id"])
    assert (told["checks"]["corrected"], told["checks"]["removed"]) == (0, 1)
    assert told["checks"]["checks"][-2]["says"] == "No proof for ₹99,999, so it was taken out."
    assert "Why the model chose its steps: it gave no reason" in told["not_recorded"]


def test_what_a_model_chose_is_there_before_it_is_done(db, founder, monkeypatch) -> None:
    """While the run goes on the page shows what is at work and what comes next."""
    seen: list[dict] = []
    first = Run.progress

    def look(run: Run, text: str) -> None:
        first(run, text)
        seen.append(story(db, founder, run.id))

    monkeypatch.setattr(Run, "progress", look)
    said = (move(use("sums.loan", **LOAN), ("decide", {"what": "Take it", "why": "Cheap"})),
            move(answer=GOOD))  # fmt: skip
    play(db, founder, LOAN_TASK, claude=Fake(*said), engine="claude")
    thinks = next(s for s in seen if turn_or_none(s, "turn:1"))
    assert turn(thinks, "turn:1")["state"] == "now"
    assert turn(thinks, "turn:1")["title"] == "Is thinking"
    works = next(s for s in seen if turn_or_none(s, "turn:1:do:0"))
    assert [(t["title"], t["state"]) for t in works["work"][-2:]] == [
        ("Loan payment", "now"), ("Note a decision", "next"),
    ]  # fmt: skip
    assert works["made_by"] is None, "nobody can say it before the end"


def turn_or_none(told: dict, id_: str) -> dict | None:
    return next((t for t in told["work"] if t["id"] == id_), None)


def test_helpers_are_the_plan_and_their_turns_stand_inside(db, founder, monkeypatch) -> None:
    about = {"id": "loan-expert", "name": "Loan Expert", "does": "Knows loans"}
    monkeypatch.setitem(all_profiles(), "loan-expert",
                        all_profiles()["master-orchestrator"].model_copy(update=about))  # fmt: skip
    monkeypatch.setitem(prompts.SEEDS, "agent.loan-expert", "You know loans.")
    claude = Fake(
        move(("helper", {"agent": "loan-expert", "task": LOAN_TASK})),
        move(use("sums.loan", **LOAN)), move(answer="It is ₹43,391.16 [h1.r1]."),
        move(answer="₹43,391.16 [h1.r1]."),
    )  # fmt: skip
    told = story(db, founder, play(db, founder, LOAN_TASK, claude=claude, effort="deep")["id"])
    assert [(p["who"]["name"], p["state"], p["turn"]) for p in told["plan"]] == [
        ("Loan Expert", "done", "turn:1:do:0"), ("Lead agent", "done", None),
    ]  # fmt: skip
    inside = [t for t in told["work"] if t["parent"] == "turn:1:do:0"]
    assert [t["agent"]["name"] for t in inside if t["kind"] == "model"] == ["Loan Expert"] * 2
    used = next(t for t in told["work"] if t["ref"] == "h1.r1")
    assert told["answer_refs"][0]["turns"][0] == used["id"], "the turn that did the work"


def test_a_run_from_before_says_what_it_does_not_hold(db, founder, owner) -> None:
    said = (move(use("sums.loan", **LOAN)), move(answer=f"{GOOD} Fees are ₹99,999."),
            move(answer=GOOD))  # fmt: skip
    run = play(db, founder, LOAN_TASK, claude=Fake(*said), engine="claude")
    owner.execute("ALTER TABLE run_steps DISABLE TRIGGER USER")
    owner.execute("DELETE FROM run_steps WHERE key LIKE 'check:%%' AND run_id = %s", (run["id"],))
    owner.execute("UPDATE run_steps SET request = request - 'window', response = response - "
                  "'fits_why' WHERE run_id = %s", (run["id"],))  # fmt: skip
    owner.execute("UPDATE runs SET started_at = NULL WHERE id = %s", (run["id"],))
    told = story(db, founder, run["id"])
    assert len(told["not_recorded"]) == 4
    assert [w["of"] for w in told["context"]["window"]] == [None] * 3
    assert told["checks"]["rounds"][0]["found"] == ["₹99,999"], "read from what the model was told"
    assert told["checks"]["rounds"][0]["at"] is None


def test_a_question_before_a_change_stands_in_the_story(db, founder) -> None:
    save = use("memory.save", title="Waited", text="I waited for the price.")
    run_id = gym.start(db, founder, {"task": "Note that I waited", "engine": "claude"})
    run = go_on(db, founder, run_id, claude=Fake(move(save), move(answer="It is saved.")))
    assert run["status"] == "paused", run["reason"]
    told = story(db, founder, run_id)
    [asked] = told["yours"]
    assert asked["state"] == "waiting" and asked["turn"] == "turn:1:do:0"
    assert turn(told, "turn:1:do:0")["state"] == "now"

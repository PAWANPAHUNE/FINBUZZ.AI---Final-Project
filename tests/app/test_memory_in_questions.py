"""What a question takes from memory, what it leaves out, and what a note can prove."""

from __future__ import annotations

import html
import json

import pytest
from fastapi.testclient import TestClient

from finbuzz.harness import feedback, runs
from finbuzz.memory import Space, remember, upkeep

from .conftest import HOME, PASSWORD
from .fakes import Fake
from .memory_help import home  # noqa: F401
from .test_ask import go, use
from .test_memory_learning import said
from .test_memory_services import do, fact  # noqa: F401

pytestmark = pytest.mark.usefixtures("home")
QUESTION = "What dividend did Vayu Power pay in 2024?"


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.fixture
def client_page(client, founder):
    browser = TestClient(client.app, base_url=HOME, follow_redirects=False)
    browser.post("/sign-in", data={"email": founder.email, "password": PASSWORD},
                 headers={"Origin": HOME})  # fmt: skip
    return lambda run_id: html.unescape(browser.get(f"/runs/{run_id}").text)


def correction(db, founder, me, right: str, question: str = QUESTION):
    go(db, founder, question, Fake("None that I know of."), Fake("no"))
    return feedback.was_wrong(me, feedback.answered(me), right)


def test_a_note_that_does_not_fit_is_named_with_the_reason(db, founder, me, client_page) -> None:
    long = "Vayu Power rule. " + "I hold this view about patience for the long run. " * 80
    left = remember(me, "user", long, origin="you", title="Vayu Power patience")
    used = remember(me, "user", "Vayu Power: at most 10% of my money", origin="you")
    model = Fake("It pays one.")
    run = go(db, founder, "What is my rule for Vayu Power?", model, Fake("no"))
    payload = run["result"]["payload"]
    assert payload["notes_used"] == [f"memory:{used.id}:1"]
    assert payload["notes_left_out"] == [
        {
            "ref": f"memory:{left.id}:1",
            "title": "Vayu Power patience",
            "why": "too long to go along",
        }
    ]
    assert "too long to go along" in said(model) and "patience for the long" not in said(model)
    page = client_page(run["id"])
    assert "at most 10% of my money" in page and "Vayu Power patience" in page
    assert "too long to go along" in page
    assert runs.replay(run)["same"]


def test_a_private_note_is_held_back_and_the_page_says_so(db, founder, me, client_page) -> None:
    note = remember(me, "user", "I own 500 zanzibar shares of Vayu Power", origin="you")
    model = Fake("I cannot know that.")
    run = go(db, founder, "How many Vayu Power shares do I own?", model, Fake("no"))
    assert said(model) == "How many Vayu Power shares do I own?"
    [left] = run["result"]["payload"]["notes_left_out"]
    assert left == {
        "ref": f"memory:{note.id}:1",
        "title": "",
        "why": "private, so no model gets it",
    }
    assert "zanzibar" not in json.dumps(run, default=str)
    assert "private, so no model gets it" in client_page(run["id"])


def test_a_figure_from_a_correction_proves_nothing(db, founder, me) -> None:
    correction(db, founder, me, "It paid 90% of its profit.")
    run = go(db, founder, QUESTION, Fake("It paid 90% of its profit."), Fake("no"))
    assert "90" not in run["result"]["payload"]["text"]
    # Nor does it become a proof by going through the calculator.
    sums = Fake(use("90*1"), "It paid 90% of its profit.")
    run = go(db, founder, QUESTION, sums, Fake("no"))
    assert run["result"]["payload"]["assumed"] == ["90"]


def test_a_limit_you_set_yourself_still_counts(db, founder, me) -> None:
    remember(me, "user", "Vayu Power: at most 12% of my money", origin="you")
    run = go(db, founder, "What is my limit for Vayu Power?", Fake("At most 12%."), Fake("no"))
    assert run["result"]["payload"]["text"] == "At most 12%."


def test_two_corrections_that_contradict_are_marked_for_both_readers(
    db, founder, me, client_page
) -> None:
    correction(db, founder, me, "It paid 5% of its profit.")
    correction(db, founder, me, "Half, so 50% of what it earned.", QUESTION + " ")
    model = Fake("Your corrections differ.")
    run = go(db, founder, QUESTION, model, Fake("no"))
    lines = [json.loads(x) for x in said(model).splitlines() if x.startswith("{")]
    assert len(lines) == 2 and all("contradicts" in x["disputed"] for x in lines)
    assert [d["why"] for d in run["result"]["payload"]["disputed"]] == [upkeep.FIGURES]
    assert "do not agree" in client_page(run["id"])
    upkeep.tidy(me)
    assert [p["why"] for p in upkeep.pairs(me)] == [upkeep.FIGURES]


def test_corrections_without_figures_are_shown_as_not_judged(do, db, founder, me) -> None:  # noqa: F811
    correction(db, founder, me, "It is a trust.")
    correction(db, founder, me, "It is a bank.")
    run = go(db, founder, QUESTION, Fake("ok"), Fake("no"))
    assert [d["why"] for d in run["result"]["payload"]["disputed"]] == [upkeep.NOT_JUDGED]
    done = do("feedback", was="wrong", right_answer="It is a fund.")
    assert fact(done, "Not judged by code") == 3


def test_notes_beyond_the_first_five_are_counted(db, founder, me) -> None:
    for n in range(8):
        remember(me, "user", f"Vayu Power idea {'abcdefgh'[n] * 5}", origin="you")
    run = go(db, founder, "What do I think of Vayu Power?", Fake("ok"), Fake("no"))
    payload = run["result"]["payload"]
    assert len(payload["notes_used"]) == 5 and len(payload["notes_left_out"]) == 3
    assert {x["why"] for x in payload["notes_left_out"]} == {"five others fit better"}


def test_a_long_question_still_gets_its_notes(db, founder, me) -> None:
    remember(me, "user", "Vayu Power: at most 12% of my money", origin="you")
    model = Fake("ok")
    go(
        db,
        founder,
        "What is my limit for Vayu Power? " + "Vayu Power limit? " * 200,
        model,
        Fake("no"),
    )
    assert "at most 12%" in said(model)

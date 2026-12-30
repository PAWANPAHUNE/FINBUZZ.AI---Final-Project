"""Search that corrects itself: at most two more tries, and it says what is missing."""

from __future__ import annotations

import json

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.memory import store
from finbuzz.models.contracts import Reply
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fakes import Fake
from .service_help import run_capability
from .test_base_holds import OPEN, source

QUESTION = {"question": "How much do I risk on one trade?"}


def judged(**said) -> Reply:
    data = {"useful": [], "enough": False, "missing": "", "words": "", **said}
    return Reply(text=json.dumps(data), data=data)


@pytest.fixture
def shelf(monkeypatch):
    """A memory whose answers depend on the words."""
    asked: list[str] = []
    held = {"rights": OPEN, "by_words": {}}

    def look(ctx: kit.Context, given) -> kit.Answer:
        asked.append(given.question)
        rows = held["by_words"].get(given.question, [])
        ctx.source(source(held["rights"], "memory"))
        return kit.Answer(
            headline="x", data={"found": [{"ref": r, "text": r, "kind": "note"} for r in rows]}
        )

    real = all_capabilities()["memory.search"]
    from dataclasses import replace

    monkeypatch.setitem(all_capabilities(), "memory.search", replace(real, run=look))
    return held, asked


def test_it_tries_other_words_until_it_fits(db, founder, shelf) -> None:
    held, asked = shelf
    held["by_words"] = {QUESTION["question"]: ["about fees"], "risk per trade": ["1% a trade"]}
    groq = Fake(
        judged(missing="the limit", words="risk per trade"), judged(useful=[1], enough=True)
    )

    result = run_capability(db, founder, "gym.find_evidence", QUESTION, groq=groq)["result"]

    assert asked == [QUESTION["question"], "risk per trade"]
    assert result["status"] == "ok"
    assert [r["text"] for r in result["payload"]["data"]["found"]] == ["1% a trade"]


def test_it_stops_after_two_more_tries_and_says_what_is_missing(db, founder, shelf) -> None:
    held, asked = shelf
    held["by_words"] = {q: [f"text {q}"] for q in (QUESTION["question"], "a1", "a2", "a3")}
    groq = Fake(*(judged(missing="the limit", words=f"a{n}") for n in (1, 2, 3)))
    result = run_capability(db, founder, "gym.find_evidence", QUESTION, groq=groq)["result"]
    assert len(asked) == 3 == len(groq.seen)
    assert result["status"] == "partial" and "the limit" in str(result["payload"]["notes"])


def test_the_same_words_or_nothing_new_end_it(db, founder, shelf) -> None:
    held, asked = shelf
    held["by_words"] = {QUESTION["question"]: ["one"]}
    again = judged(words=QUESTION["question"].upper())
    run_capability(db, founder, "gym.find_evidence", QUESTION, groq=Fake(again))
    assert len(asked) == 1
    groq = Fake(judged(words="other"))
    run_capability(db, founder, "gym.find_evidence", QUESTION, groq=groq)
    assert len(asked) == 3 and len(groq.seen) == 1


def test_what_no_model_may_read_is_found_but_not_judged(db, founder, shelf) -> None:
    held, _ = shelf
    held["rights"] = Rights(store=True, display_owner=True)
    held["by_words"] = {QUESTION["question"]: ["secret text"]}
    groq = Fake("never")
    result = run_capability(db, founder, "gym.find_evidence", QUESTION, groq=groq)["result"]
    assert not groq.seen and "secret text" in str(result["payload"])


def test_with_the_real_memory(db, founder) -> None:
    from finbuzz.harness import runs
    from finbuzz.harness.engine import Run

    run = Run(db, founder.tenant_id, runs.start(db, founder, "ask", "x", {}), {})
    store.remember(run, "user", "I never risk more than 1% on one trade", origin="you")
    groq = Fake(judged(useful=[1], enough=True))
    result = run_capability(db, founder, "gym.find_evidence", QUESTION, groq=groq)["result"]
    assert "1% on one trade" in str(result["payload"]["tables"][0])

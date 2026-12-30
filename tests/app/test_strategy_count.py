"""The counter for real calls (strategy_words_real.py), tried with scripted replies only."""

from __future__ import annotations

import json

import pytest

from finbuzz.models.contracts import ProviderError, Reply
from finbuzz.services.strategy import choose, shown, words, write

from .fakes import Fake
from .strategy_words_check import FORMS, FREE
from .strategy_words_real import TEN, Counted, count, judged
from .test_strategy_choose import form

TUNE = [id for id, case in FREE.items() if case["half"] == "tune"]


def by_words():
    """Answers each description with its form, found by the words in the request."""

    def reply(request) -> Reply:
        said = json.dumps(request.messages, ensure_ascii=False)
        words = {i: json.dumps(FREE[i]["words"], ensure_ascii=False)[1:-1] for i in FORMS}
        return form(max((i for i in FORMS if words[i] in said), key=lambda i: len(words[i])))

    return reply


def test_every_form_of_the_half_is_counted_as_right(db, founder, capsys):
    groq = Counted(Fake(by_words()), 60)
    found = count(db, founder, "tune", groq, rest=lambda _: None)
    assert set(found) == {"right", "right choice"} and sum(found.values()) == len(TUNE)
    assert groq.count == len([i for i in TUNE if i in FORMS])


def test_nothing_is_asked_after_the_last_allowed_request(db, founder, capsys):
    fake = Fake(by_words())
    groq = Counted(fake, 3)
    found = count(db, founder, "tune", groq, rest=lambda _: None)
    assert len(fake.seen) == groq.count == 3
    assert found["not asked"] == len([i for i in TUNE if i in FORMS]) - 3


def test_a_day_limit_ends_the_count_and_is_not_a_refusal(db, founder, capsys):
    from datetime import UTC, datetime, timedelta

    late = ProviderError("limit", "the day is used up", datetime.now(UTC) + timedelta(hours=9))
    found = count(db, founder, "lead", Counted(Fake(late), 60), rest=lambda _: None)
    assert not found.get("wrongly refused") and found["not asked"] >= 3


WORSE = {
    "stop and target swapped behind an open point": ("swing-44-ema", {
        "target_percent": {"value": 4, "words": "sl 4"},
        "stop_percent": {"value": 8, "words": "target 8"}}),
    "a field that the case does not name": ("lead-trailing", {
        "positions": {"value": 3, "words": "three days"}}),
}  # fmt: skip


@pytest.mark.parametrize("name", WORSE)
def test_a_wrong_answer_is_never_counted_as_right(name) -> None:
    """The counter looks at every part and not only at the open points. The check of the words
    is left out here: this is about the counter alone."""
    id, changed = WORSE[name]
    case, held = FREE[id], words.Draft.model_validate(FORMS[id] | changed)
    strategy, _ = write.fill(choose.Chosen(held), case["words"], "IN") if case["out"] == "rules" \
        else (None, None)  # fmt: skip
    if strategy:
        data = {"status": "rules", "strategy": shown.as_text(strategy), "points": []}
    else:
        made, _ = write._made(words.Draft.model_validate(FORMS[id]),
                              write.WordsInput(words=case["words"]), last=True)  # fmt: skip
        says = [
            line.replace("4%", "8%") if "falls" in line else line for line in write._so_far(made)
        ]
        assert says != write._so_far(made)
        data = {"status": "choose", "strategy": None, "says": says,
                "points": [{"id": p.id} for p in made.points]}  # fmt: skip
    run = {"result": {"payload": {"data": data | {"doubts": [], "unused": []}}}, "reason": ""}
    result, why = judged(id, case, run)
    assert result == "to look at: NOT TOLD" and why


def test_rules_for_an_open_point_are_wrongly_accepted() -> None:
    id = next(i for i in FORMS if FREE[i]["out"] == "choice")
    data = {"status": "rules", "strategy": "", "doubts": [], "unused": []}
    run = {"result": {"payload": {"data": data}}, "reason": ""}
    assert judged(id, FREE[id], run)[0] == "wrongly accepted, NOT TOLD"


def test_the_ten_of_the_first_job_can_be_counted_too(db, founder, capsys):
    from .test_strategy_words import CASES, reply

    def play(request) -> Reply:
        said = json.dumps(request.messages, ensure_ascii=False)
        found = [c for c in CASES.values() if "reply" in c and c["words"].strip()[:40] in said]
        return reply(found[0])

    found = count(db, founder, "ten", Counted(Fake(play), 60), rest=lambda _: None)
    assert found == {"right": len(TEN)} == {"right": 10}

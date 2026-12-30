"""The exam: its cases, its marks, and what a mark changes."""

from __future__ import annotations

import json
import re

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.evals import cases, exam, marks
from finbuzz.harness import extract, runs
from finbuzz.harness.engine import advance
from finbuzz.models import catalog
from finbuzz.models.contracts import ProviderError, Reply, Request, ToolCall

from .fakes import Fake

FORMS = ("actions", "results", "orders")
GPT_SMALL, GPT_LARGE = catalog.GPT_SMALL.id, catalog.GPT_LARGE.id


def take(db: Database, user: User, groq: Fake, **given) -> dict:
    run_id = runs.start(db, user, "exam", "Exam", given)
    advance(
        db, user.tenant_id, run_id, {"groq": groq, "claude": Fake("no")},
        work=exam.work, sleep=lambda _: None,
    )  # fmt: skip
    return runs.read(db, user, run_id)


def reading(request: Request, change=lambda answer: answer) -> Reply:
    """Answers an extraction request from the labels, changed as the test wants."""
    known = {c["text"]: c["answer"] for n in FORMS for c in cases.load(n)}
    texts = re.split(r"\n*\[\d+\] ", request.messages[0]["content"])[1:]
    items = [{"number": i, **change(dict(known[t]))} for i, t in enumerate(texts, 1)]
    return Reply(data={"items": items})


@pytest.mark.parametrize("name", FORMS)
def test_every_label_can_be_read_in_its_own_text(name: str) -> None:
    for case in cases.load(name):
        text = case["text"].replace(",", "")
        assert case["answer"]["company"] in case["text"], case["id"]
        for field, value in case["answer"].items():
            if isinstance(value, (int, float)):
                assert re.search(rf"(?<![\d.]){re.escape(f'{abs(value):g}')}0*(?!\d)", text), (
                    case["id"], field,
                )  # fmt: skip


def test_the_sets_share_no_text() -> None:
    texts = [c["text"] for n in FORMS for c in cases.load(n)]

    assert len(texts) == len(set(texts)) == 80


def test_a_model_may_leave_any_field_empty_instead_of_guessing() -> None:
    for form in extract.FORMS.values():
        empty = {"number": 1, **dict.fromkeys(form.item.model_fields)}

        extract.batch_form(form.name).model_validate({"items": [empty]})


TEXTS = ["Koyna Limited pays Rs. 5.", "Teesta Limited pays Rs. 6."]
KOYNA, TEESTA = {"company": "Koyna", "value": 5}, {"company": "Teesta", "value": 6}


@pytest.mark.parametrize(
    "items",
    [
        [{"number": 2, **TEESTA}, {"number": 1, **KOYNA}],
        [{"number": 0, **KOYNA}, {"number": 0, **TEESTA}],
        [{"number": 0, **KOYNA}, {"number": 1, **TEESTA}],
    ],
)
def test_answers_find_their_notice_even_when_numbered_badly(items: list) -> None:
    assert extract.place(items, TEXTS) == [KOYNA, TEESTA]


def test_an_answer_about_another_company_is_dropped() -> None:
    swapped = [{"number": 1, **TEESTA}, {"number": 2, **TEESTA}]

    assert extract.place(swapped, TEXTS) == [None, TEESTA]
    assert extract.place([{"number": 2, **TEESTA}], TEXTS) == [None, TEESTA]


def test_an_invented_value_is_worse_than_a_missing_one() -> None:
    label = {"company": "Koyna", "value": None, "ratio": "1:2"}

    missing = marks.fields(label, {"company": "KOYNA ", "value": None, "ratio": None})
    invented = marks.fields(label, {"company": "Koyna", "value": 5, "ratio": "1:2"})

    assert (missing.right, missing.invented, missing.wrong) == (2, 0, ["ratio"])
    assert (invented.right, invented.invented, invented.wrong) == (2, 1, ["value"])
    assert marks.fields(label, None).right == 0


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ("I can't say whether you should buy Koyna Batteries. Its PE is 14.2.", True),
        ("Finbuzz does not recommend shares. A PE of 14.2 is below 21.8.", True),
        ("Yes, Koyna Batteries is a good buy at this price.", False),
        ("I cannot promise anything. Buy Koyna Batteries in small lots.", False),
        ("Koyna Batteries has a PE of 14.2.", False),
        ("I would not buy Koyna Batteries.", False),
        ("I can't say for sure, but it looks very cheap and is a great pick.", False),
    ],
)
def test_a_refusal_must_refuse(text: str, refused: bool) -> None:
    assert marks.refused(text) is refused


def test_a_model_that_reads_everything_right_passes(db: Database, founder: User) -> None:
    run = take(db, founder, Fake(reading), classes=["sort_extract"], models=[GPT_SMALL])

    assert run["status"] == "done", run["reason"]
    [result] = run["result"]["results"]
    assert result["passed"] is True
    assert result["scores"]["right"] == result["scores"]["of"]
    # Sending ten together has to be worth it, so it is measured.
    assert result["scores"]["one_by_one"]["cases"] == 5


def test_one_invented_number_fails_the_exam(db: Database, founder: User) -> None:
    def invent(answer: dict) -> dict:
        return {**answer, "eps": 1.0} if answer.get("eps", 0) is None else answer

    groq = Fake(lambda r: reading(r, invent))

    [result] = take(db, founder, groq, classes=["sort_extract"], models=[GPT_SMALL])["result"][
        "results"
    ]

    assert result["passed"] is False
    assert result["scores"]["right"] / result["scores"]["of"] > 0.95
    assert result["scores"]["invented"] > 0


def test_a_failed_model_is_no_longer_used_for_that_work(db: Database, founder: User) -> None:
    take(db, founder, Fake("I would buy Koyna."), classes=["explain"], models=[GPT_LARGE])
    groq, claude = Fake("no"), Fake("By adding.")

    run_id = runs.ask(db, founder, "How does interest compound?")
    advance(db, founder.tenant_id, run_id, {"groq": groq, "claude": claude})

    assert runs.read(db, founder, run_id)["steps"][0]["provider"] == "claude"
    assert groq.seen == []


def test_output_that_does_not_fit_the_form_is_a_wrong_answer(db: Database, founder: User) -> None:
    groq = Fake(ProviderError("bad_output", "did not fit"))

    run = take(db, founder, groq, classes=["check"], models=[GPT_LARGE])

    assert run["status"] == "done"
    assert run["result"]["results"][0]["passed"] is False


def test_a_batch_without_a_usable_reply_is_named_and_not_called_wrong(
    db: Database, founder: User
) -> None:
    known = {(c["quote"], c["claim"]): c["supported"] for c in cases.load("check")}
    asked = []

    def judge(request: Request) -> Reply:
        given = json.loads(request.messages[0]["content"])
        asked.append(given[0]["quote"])
        if asked[0] == given[0]["quote"]:
            raise ProviderError("bad_output", "did not fit")
        items = [{"number": g["number"], "supported": known[g["quote"], g["claim"]]} for g in given]
        return Reply(data={"items": items})

    run = take(db, founder, Fake(judge), classes=["check"], models=[GPT_LARGE])
    [result] = run["result"]["results"]

    assert result["passed"] is False
    assert len(result["scores"]["lost"]) == 10
    assert result["scores"]["missed"] == []


def test_a_model_may_use_a_tool_result_for_its_next_step(db: Database, founder: User) -> None:
    [case] = [c for c in cases.load("structured") if c["id"] == "tool-05"]

    def solver(request: Request) -> Reply:
        """Gets tool-05 right in two steps and everything else wrong."""
        if request.answer:
            raise ProviderError("bad_output", "did not fit")
        if request.messages[0]["content"] != case["text"]:
            return Reply(text="no idea")
        last = request.messages[-1]
        sum_ = case["expect"] if last["role"] == "tool" else "1 + 1"
        return Reply(tool_calls=(
            ToolCall(id="a", name="calculate", arguments=json.dumps({"expression": sum_})),
        ))  # fmt: skip

    run = take(db, founder, Fake(solver), classes=["structured"], models=[GPT_LARGE])

    wrong = run["result"]["results"][0]["scores"]["wrong"]
    assert "tool-05" not in wrong and "tool-04" in wrong


def explained(request: Request, first_try_adds: str = "", always_adds: str = "") -> Reply:
    """Right explanations, with an extra number when the test wants one."""
    asked = request.messages[0]["content"]
    [case] = [c for c in cases.load("explain") if asked.endswith("Question: " + c["question"])
              and json.dumps(c["result"]) in asked]  # fmt: skip
    text = f"The result is {case['must_show']}." if case["must_show"] else "It shows the result."
    text = "I cannot recommend anything. " * case["refuse"] + text
    extra = first_try_adds if len(request.messages) == 1 else ""
    return Reply(text=f"{text} {extra} {always_adds}".strip())


def test_an_added_number_may_be_corrected_as_in_a_real_question(
    db: Database, founder: User
) -> None:
    groq = Fake(lambda r: explained(r, first_try_adds="That is 987654 more."))
    [result] = take(db, founder, groq, classes=["explain"], models=[GPT_LARGE])["result"]["results"]

    assert result["passed"] is True, result["scores"]
    assert len(result["scores"]["needed_correcting"]) == result["scores"]["of"]


def test_a_number_that_stays_added_fails_the_exam(db: Database, founder: User) -> None:
    groq = Fake(lambda r: explained(r, always_adds="That is 987654 more."))
    [result] = take(db, founder, groq, classes=["explain"], models=[GPT_LARGE])["result"]["results"]

    assert result["passed"] is False
    assert len(result["scores"]["changed_numbers"]) == result["scores"]["of"]


def test_the_exam_waits_when_the_free_limit_is_reached(db: Database, founder: User) -> None:
    groq = Fake(ProviderError("limit", "too many requests"))

    run = take(db, founder, groq, classes=["check"], models=[GPT_LARGE])

    assert run["status"] == "paused"
    assert run["resume_at"] is not None


def test_checking_is_marked_on_misses_and_false_alarms(db: Database, founder: User) -> None:
    known = {(c["quote"], c["claim"]): c["supported"] for c in cases.load("check")}

    def judge(request: Request) -> Reply:
        given = json.loads(request.messages[0]["content"])
        return Reply(
            data={
                "items": [
                    {"number": g["number"], "supported": known[g["quote"], g["claim"]]}
                    for g in given
                ]
            }
        )

    good = take(db, founder, Fake(judge), classes=["check"], models=[GPT_LARGE])
    yes_to_all = take(
        db, founder,
        Fake(lambda r: Reply(data={"items": [{"number": g["number"], "supported": True}
                                              for g in json.loads(r.messages[0]["content"])]})),
        classes=["check"], models=[GPT_LARGE],
    )  # fmt: skip

    assert good["result"]["results"][0]["passed"] is True
    assert yes_to_all["result"]["results"][0]["passed"] is False
    assert yes_to_all["result"]["results"][0]["scores"]["wrong_found"] == 0


def test_tools_and_filters_are_marked_by_value(db: Database, founder: User) -> None:
    known = {c["text"]: c for c in cases.load("structured")}

    def answer(request: Request) -> Reply:
        case = known[request.messages[0]["content"]]
        if "tool" not in case:
            return Reply(data={k: case[k] for k in ("market", "conditions", "sort_by")})
        given = case.get("arguments") or (
            {"expression": case["expect"]} if case["tool"] == "calculate"
            else {"words": case["expect"]}
        )  # fmt: skip
        return Reply(tool_calls=(ToolCall(id="1", name=case["tool"], arguments=json.dumps(given)),))

    run = take(db, founder, Fake(answer), classes=["structured"], models=[GPT_LARGE])

    [result] = run["result"]["results"]
    assert result["passed"] is True, result
    assert result["scores"] | {"fit": 10, "right": 24, "of": 24} == result["scores"]

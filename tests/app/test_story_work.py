"""The story of a service, a workflow and a question: one shape, and never more than is true."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import finbuzz
from finbuzz.models import prompts
from finbuzz.models.contracts import ProviderError
from finbuzz.services import run as service_run
from finbuzz.services.registry import all_capabilities
from finbuzz.web.story import build, titles
from finbuzz.web.story.tools import day_of

from .fakes import Fake
from .gym_help import LOAN
from .service_help import go_on, run_capability
from .test_ask import go as ask
from .test_ask import use as sum_
from .test_workflow_holds import begin, go, question, step, tools, web  # noqa: F401


def story(db, user, run: dict) -> dict:
    return build.read(db, user, run["id"]).model_dump(mode="json")


def turns(told: dict) -> list[tuple]:
    return [(t["id"], t["kind"], t["state"], t["came"]) for t in told["work"]]


# A service


def test_a_service_without_a_model_says_that_code_did_it(db, founder) -> None:
    told = story(db, founder, run_capability(db, founder, "sums.loan", LOAN))
    assert turns(told) == [
        ("service", "service", "done", "The payment is ₹43,391.16 a month.")]  # fmt: skip
    assert told["made_by"] == {
        "by": "code", "models": [], "sources": ["You"],
        "says": "Worked out by code from what you entered. No AI took part.",
    }  # fmt: skip
    assert told["checks"]["proven"] is None and "No AI wrote one" in told["checks"]["says"]
    assert told["context"]["window"] is None and told["plan"] == []
    assert [r["where"] for r in told["answer_refs"]] == ["headline", *(f"facts.{n}" for n in "012")]
    assert told["answer_refs"][0]["label"] == "Monthly payment"
    assert told["work"][0]["ms"] is not None, "it began, it ended, and nobody was waited for"


def test_a_model_beside_a_service_is_named_and_did_not_make_the_figures(db, founder) -> None:
    said = {"groq": Fake("You pay ₹43,391.16 each month."), "explain": True}
    told = story(db, founder, run_capability(db, founder, "sums.loan", LOAN, **said))
    assert told["made_by"]["by"] == "both"
    assert "read or wrote words beside them" in told["made_by"]["says"]
    [_, wrote] = told["work"]
    assert (wrote["title"], wrote["parent"]) == ("Put the result in plain words", "service")
    assert told["checks"]["proven"] is None


def test_a_figure_that_was_taken_out_of_an_explanation_is_counted(db, founder) -> None:
    said = {"groq": Fake("You pay ₹43,391.16 each month, and ₹77,777 in fees."), "explain": True}
    told = story(db, founder, run_capability(db, founder, "sums.loan", LOAN, **said))["checks"]
    assert told["removed"] == 1 and "1 figure without proof was taken out" in told["says"]


def test_a_model_inside_a_service_is_not_said_to_be_checked(db, founder, tools) -> None:  # noqa: F811
    run = service_run.start(db, founder, "t.tell", {"x": 1})
    told = story(db, founder, go_on(db, founder, run, groq=Fake("It is fine.")))
    assert told["checks"]["removed"] is None
    assert "no check of what it gave is written down" in told["checks"]["says"]


def test_a_service_that_had_to_wait_does_not_count_the_night_as_work(db, founder) -> None:
    down = Fake(ProviderError("refused", "no"))
    asked = {"groq": down, "claude": down, "explain": True}
    told = story(db, founder, run_capability(db, founder, "sums.loan", LOAN, **asked))
    assert told["work"][0]["ms"] is None


def test_a_yes_beside_a_model_does_not_break_the_story(db, founder, web, tools) -> None:  # noqa: F811
    from finbuzz.harness import approvals

    run_id = begin(db, founder, step("ok", "approve", "$input.x", says="Go on at {x}?"),
                   step("b", "t.tell", 1, after=["ok"]))  # fmt: skip
    go(db, founder, run_id)
    assert approvals.decide(web, founder, question(db, founder)["id"], True)
    told = story(db, founder, go(db, founder, run_id, Fake("It is fine.")))
    [yes] = [t for t in told["work"] if t["id"] == "flow:ok"]
    assert (yes["state"], yes["came"]) == ("done", "You said yes")
    assert [p["state"] for p in told["plan"]] == ["done", "done"]


def test_the_day_of_an_answer_is_the_day_in_india() -> None:
    assert day_of({"as_of": "2026-12-25T19:30:00+00:00"}) == date(2026, 12, 26)
    assert day_of({"as_of": "2026-12-24T00:00:00Z"}) == date(2026, 12, 24)


def test_a_model_that_was_asked_in_vain_did_not_take_part(db, founder) -> None:
    down = Fake(ProviderError("refused", "the words of a provider"))
    asked = {"groq": down, "claude": down, "explain": True}
    told = story(db, founder, run_capability(db, founder, "sums.loan", LOAN, **asked))
    assert told["made_by"]["by"] == "code"
    assert told["made_by"]["says"].endswith("An AI was asked and gave no answer.")
    assert "the words of a provider" not in str(told)


def test_a_service_that_gave_nothing_claims_nothing(db, founder, tools) -> None:  # noqa: F811
    told = story(db, founder, go_on(db, founder, _start(db, founder, "t.fuss")))
    assert told["made_by"]["says"] == "There is no answer. No AI took part."
    assert turns(told) == [("service", "service", "failed", "0.0 is too much")]
    assert told["checks"]["checks"][0]["result"] == "found"
    assert told["answer_refs"] == []


def _start(db, user, name: str):
    from finbuzz.services import run as service_run

    return service_run.start(db, user, name, {})


# A workflow


def test_a_workflow_shows_its_plan_and_what_rested(db, founder) -> None:
    steps = (
        step("a", "t.same", "$input.x"), step("b", "t.same", "$a.v"),
        step("c", "t.price", when={"value": "$a.v", "is": ">", "than": 5}),
    )  # fmt: skip
    told = story(db, founder, go(db, founder, begin(db, founder, *steps)))
    assert [(p["id"], p["part"], p["state"], p["after"]) for p in told["plan"]] == [
        ("a", "Same", "done", []), ("b", "Same", "done", ["a"]), ("c", "Price", "skipped", ["a"]),
    ]  # fmt: skip
    rested = next(t for t in told["work"] if t["id"] == "flow:c")
    assert rested["came"].startswith("Not needed: it runs only if")
    second = next(t for t in told["work"] if t["id"] == "flow:b")
    assert second["asked"] == "X: from “Same”", "where the value came from"
    assert told["run"]["does"] == "Test" and told["made_by"]["by"] == "code"


def test_a_step_that_waits_for_you_is_at_work_and_the_next_one_waits(db, founder, web) -> None:  # noqa: F811
    run_id = begin(db, founder, step("a", "t.send", 3), step("b", "t.same", 1, after=["a"]))
    told = story(db, founder, go(db, founder, run_id))
    assert [(p["id"], p["state"], p["asks_you"]) for p in told["plan"]] == [
        ("a", "now", True), ("b", "next", False)]  # fmt: skip
    [asked] = told["yours"]
    assert (asked["state"], asked["turn"]) == ("waiting", "flow:a")
    from finbuzz.harness import approvals

    assert approvals.decide(web, founder, question(db, founder)["id"], False)
    told = story(db, founder, go(db, founder, run_id))
    assert told["yours"][0]["state"] == "no"
    assert [(p["id"], p["state"]) for p in told["plan"]] == [("a", "refused"), ("b", "skipped")]


# A question


def test_a_question_with_a_sum_names_the_sum_as_the_proof(db, founder) -> None:
    run = ask(db, founder, "What is 17.5% of 84,200?",
              Fake(sum_("0.175 * 84200"), "17.5% of 84,200 is 14,735."), Fake("no"))  # fmt: skip
    told = story(db, founder, run)
    assert [(r["text"], r["proof"]) for r in told["answer_refs"]] == [
        ("17.5%", "you"), ("84,200", "you"), ("14,735", "sum")]  # fmt: skip
    assert told["answer_refs"][2]["turns"] == ["tool:0:0"]
    assert told["made_by"]["by"] == "both"
    assert [(t["title"], t["came"]) for t in told["work"] if t["kind"] == "sum"] == [
        ("Calculated", "14,735")]  # fmt: skip


def test_a_question_that_claude_took_over_says_so(db, founder) -> None:
    run = ask(db, founder, "Tell me about INFY", Fake("You should buy INFY now."),
              Fake("I cannot say without figures."))  # fmt: skip
    told = story(db, founder, run)
    views = [c for c in told["checks"]["checks"] if c["name"] == "May this model give a judgement?"]
    assert len(views) == 1 and "Claude was asked" in views[0]["says"]
    assert told["checks"]["rounds"] == [], "an answer that is thrown away was not repaired"


# Names


def test_every_step_and_every_prompt_has_a_plain_name() -> None:
    """A new step or prompt without a name would stand as "A part of the work" on the page."""
    found = {name for name in _step_names() if titles.step(name) == titles.OTHER}
    assert found == set()
    all_capabilities()
    asked = {n for n in prompts.SEEDS if not n.startswith(("agent.", "ask."))}
    assert asked - set(titles.PROMPTS) == set()


def _step_names() -> set[str]:
    names = set()
    for folder in ("services", "quant"):
        for file in (Path(finbuzz.__file__).parent / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call):
                    names |= _named(node)
    assert len(names) > 60, "the search still finds them"
    return names


def _named(call: ast.Call) -> set[str]:
    name = getattr(call.func, "attr", getattr(call.func, "id", ""))
    if name not in ("step", "save", "ask_first", "_once") or not call.args:
        return set()
    if name != "step" and ast.unparse(call.args[0]) not in ("ctx", "self._ctx"):
        return set()  # Another function of that name.
    held = call.args[0 if name == "step" else 1 : 2]
    for one in held:
        if isinstance(one, ast.JoinedStr) and isinstance(one.values[0], ast.Constant):
            return {one.values[0].value}
        if isinstance(one, ast.Constant) and isinstance(one.value, str) and "." not in one.value:
            return {f"look:{one.value}" if name == "ask_first" else one.value}
    return set()

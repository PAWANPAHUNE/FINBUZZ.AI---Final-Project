"""What follows an answer: a task for an agent that may do it, and the next features. Nothing that
was worked out goes into a text for a model, or into a form as if you had typed it."""

from __future__ import annotations

import json
import re

import pytest

from finbuzz.agents.profiles import all_profiles
from finbuzz.services import registry
from finbuzz.services.registry import get
from finbuzz.web import after, tour

from .conftest import HOME
from .service_help import run_capability
from .test_pages_work import user_of

FROM = {"Origin": HOME}
KEYS = [f.key for f in tour.features()]
SIZE = {"account": "500000", "entry": "1500", "stop": "1425", "risk_percent": "1"}


def feature(key: str) -> tour.Feature:
    return next(f for f in tour.features() if f.key == key)


@pytest.fixture
def me(asha, owner):
    return user_of(owner, "asha@example.com")


def follow(client, key: str, run) -> dict:
    reply = client.get(f"/api/tour/{key}/after", params={"run": str(run["id"])})
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.mark.parametrize("key", KEYS)
def test_the_role_exists_and_may_use_what_the_task_needs(key: str) -> None:
    task = feature(key).agent_task
    role = all_profiles()[task.role]
    assert task.uses
    for name in task.uses:
        held = get(name)
        assert held is not None, name
        assert not held.writes, f"{name} changes records"
        assert role.may_use(held), f"{task.role} may not use {name}"
    if task.files:
        assert role.may_use(get("files.read")), "a file is only for a role that may read it"


@pytest.mark.parametrize("key", KEYS)
def test_every_place_is_filled_from_something_the_person_typed(key: str) -> None:
    held, task = feature(key), feature(key).agent_task
    boxes = set(get(held.example).takes.model_fields)
    assert set(after.PLACE.findall(task.task)) == {t.name for t in task.takes}
    for source in (*(t.source for t in task.takes), *([task.files] if task.files else [])):
        assert source == after.ALL or source.removeprefix("given.") in boxes, source
    shown = after.task_shown(task)["example"]
    assert "{" not in shown and 3 <= len(shown) <= 4000


@pytest.mark.parametrize("key", KEYS)
def test_the_next_features_exist_and_their_boxes_too(key: str) -> None:
    held = feature(key)
    boxes = set(get(held.example).takes.model_fields)
    assert 2 <= len(held.next) <= 3
    for one in held.next:
        opens = get(one.opens)
        assert one.key in KEYS and opens is not None, one
        assert one.opens in feature(one.key).services or one.opens.split(".")[0] in {
            s.split(".")[0] for s in (*feature(one.key).services, "tax.", "practice.")
        }, one.opens
        for bring in one.brings:
            assert bring.name in opens.takes.model_fields, (one.opens, bring.name)
            if bring.source.startswith("given."):
                assert bring.source.removeprefix("given.") in boxes, bring.source


def test_no_text_tells_the_agent_to_advise() -> None:
    for held in tour.features():
        said = held.agent_task.task.lower()
        assert not re.search(r"what (?:should|must) i (?:buy|sell)|tell me (?:what|when) to", said)


def test_the_guide_carries_the_task_and_what_comes_next(asha) -> None:
    shown = {f["key"]: f for f in asha.get("/api/tour").json()["features"]}
    size = shown["size"]
    assert size["agent_task"]["role"] == {"id": "risk-management", "name": "Risk analyst"}
    assert "{entry}" in size["agent_task"]["task"]
    assert "entry 1,500, stop 1,425" in size["agent_task"]["example"]
    assert size["agent_task"]["takes"][1] == {
        "name": "entry", "from": "given.entry", "example": "1,500"
    }  # fmt: skip
    first = size["next"][0]
    assert (first["key"], first["title"], first["opens"]) == (
        "journal",
        "Journal",
        "journal.new_idea",
    )
    assert first["there"] and first["service"] == "New trade idea"
    assert "without" not in json.dumps(shown) or "agent_task" in size


def test_after_an_answer_the_task_holds_what_you_typed(asha, me, db) -> None:
    run = run_capability(db, me, "risk.position_size", {**SIZE, "entry": "2500.50", "stop": "2400",
                                                        "symbol": "INFY"})  # fmt: skip
    told = follow(asha, "size", run)
    task = told["agent_task"]["task"]
    assert "account 5,00,000 rupees, entry 2,500.5, stop 2,400" in task
    assert told["agent_task"]["role"]["id"] == "risk-management" and told["why_not"] == ""
    journal = told["next"][0]
    assert journal["values"] == {"symbol": "INFY", "planned_entry": "2500.50", "stop": "2400"}


def test_values_of_an_example_are_never_handed_on_as_yours(asha, me, db) -> None:
    """They would reach the agent as your own goals, and prove its figures."""
    held = registry.get("goals.plan")
    run = run_capability(db, me, held.id, held.example, question=f"Example: {held.title}")
    made = follow(asha, "goals", run)
    assert made["agent_task"] is None and "values that are not yours" in made["why_not"]
    assert made["next"] and all(n["values"] == {} for n in made["next"])
    story = asha.get(f"/api/runs/{run['id']}/harness").json()
    assert story["run"]["example"] is True
    assert "from the values of the example" in story["made_by"]["says"]


def test_no_figure_of_the_answer_goes_into_the_words_or_the_form(asha, me, db) -> None:
    run = run_capability(db, me, "risk.position_size", SIZE)
    data = run["result"]["payload"]["data"]
    told = json.dumps(follow(asha, "size", run))
    worked_out = {str(data[k]) for k in ("needed", "charges", "loss", "shares", "value")}
    assert worked_out and not [
        f for f in worked_out if re.search(rf"(?<!\d){re.escape(f)}\b", told)
    ]


def test_a_figure_in_the_answer_is_no_name(db, me) -> None:
    def brought(value: object) -> dict:
        run = {"id": "x", "input": {"given": {}},
               "result": {"payload": {"data": {"fits": value}}}}  # fmt: skip
        return after.next_of(feature("find").next, {k: k for k in KEYS}, run)[0]["values"]

    assert brought(["INFY", "TCS"]) == {"symbol": "INFY"}
    for value in (["1083.50"], 1083.5, "17", ["INFY", "12.5"], [{"INFY": 1}], None, [],
                  ["INFY closed at 1,083.50"]):  # fmt: skip
        assert brought(value) == {}, value


def test_without_a_needed_value_there_is_no_ready_task(asha, me, db) -> None:
    given = {
        "account": "500000",
        "entry": "1500",
        "method": "atr",
        "atr": "30",
        "risk_percent": "1",
    }
    run = run_capability(db, me, "risk.position_size", given)
    told = follow(asha, "size", run)
    assert told["agent_task"] is None and "without a value" in told["why_not"]
    assert len(told["next"]) == 3, "the rest still leads on"


@pytest.mark.parametrize(
    "key, ref", [("build", "portfolio.contribute"), ("evidence", "research.find_in_filings")]
)
def test_a_service_that_never_asked_for_a_value_gets_no_ready_task(key: str, ref: str) -> None:
    """ "I would add no rupees" stood under a plan for ₹25,000 a month, and "the document I
    attached" where none was."""
    given = {"portfolio": "Main", "amount": "25000", "question": "Who are the promoters?"}
    task, why = after.task_of(
        feature(key).agent_task, {"kind": "service", "ref": ref, "input": {"given": given}}
    )
    assert task is None and why == after.OTHER


def test_an_answer_of_another_person_or_of_another_feature_leads_nowhere(
    asha, ravi, me, db
) -> None:
    run = run_capability(db, me, "risk.position_size", SIZE)
    where = {"run": str(run["id"])}
    assert ravi.get("/api/tour/size/after", params=where).status_code == 404
    assert asha.get("/api/tour/tax/after", params=where).status_code == 404
    assert asha.get("/api/tour/nothing/after", params=where).status_code == 404
    assert asha.get("/api/tour/size/after").status_code == 422


def test_the_typed_text_cannot_open_another_place(asha, me, db) -> None:
    from finbuzz.gym import run as gym

    run_id = gym.start(db, me, {"task": "Explain {entered} and {task} to me"})
    told = follow(asha, "gym", {"id": run_id})
    assert told["agent_task"]["task"] == "Explain {entered} and {task} to me"

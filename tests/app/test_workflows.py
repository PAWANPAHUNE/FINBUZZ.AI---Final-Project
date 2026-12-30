"""Known steps: order, side by side, conditions, a person's yes, and going on after a stop."""

from __future__ import annotations

import pytest
from pydantic import Field

from finbuzz.core.db import Database
from finbuzz.data.engine import NoData
from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import advance
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities, get
from finbuzz.workflows import engine
from finbuzz.workflows.library import ready
from finbuzz.workflows.spec import Workflow

from .fakes import Fake


class NumberInput(kit.Given):
    x: float = Field(description="A number")


COUNT: dict[str, int] = {}


def double(ctx: kit.Context, given: NumberInput) -> kit.Answer:
    COUNT["double"] = COUNT.get("double", 0) + 1
    ctx.own("a number")
    return kit.Answer(headline=f"It is {given.x * 2}.", data={"value": given.x * 2})


def gap(ctx: kit.Context, given: NumberInput) -> kit.Answer:
    return ctx.data.bars("INFY", None)


@pytest.fixture(autouse=True)
def tools(monkeypatch):
    COUNT.clear()
    for name, run in (("double", double), ("gap", gap)):
        held = kit.Capability(
            id=f"test.{name}", service="Data & Rulebook", title=name, does=name,
            takes=NumberInput, run=run,
        )  # fmt: skip
        monkeypatch.setitem(all_capabilities(), held.id, held)


def flow(*steps: dict, **more) -> Workflow:
    about = {"id": "test-flow", "title": "Test", "does": "Test", "steps": list(steps)}
    return Workflow.model_validate(
        {**about, "inputs": {"x": {"type": "number"}}, "required": ["x"], **more}
    )


def go(db, user, workflow: Workflow, given: dict) -> dict:
    run_id = engine.start(db, user, workflow, given)
    return again(db, user, run_id)


def again(db, user, run_id) -> dict:
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, user.tenant_id, run_id, models, lambda run: engine.carry(run, NoData()))
    return runs.read(db, user, run_id)


A = {"id": "a", "uses": "test.double", "given": {"x": "$input.x"}}
B = {"id": "b", "uses": "test.double", "given": {"x": "$a.value"}}


def test_a_value_goes_from_step_to_step(db, founder) -> None:
    run = go(db, founder, flow(B, A), {"x": 3})

    assert run["status"] == "done"
    assert run["result"]["payload"]["parts"][0]["data"] == {"value": 12}
    assert run["result"]["status"] == "ok"


def test_a_missing_part_is_named_and_the_rest_goes_on_only_if_allowed(db, founder) -> None:
    lost = {"id": "lost", "uses": "test.gap", "given": {"x": 1}, "if_missing": "skip"}
    end = {**B, "after": ["lost"]}

    run = go(db, founder, flow(A, lost, end), {"x": 1})
    assert run["result"]["status"] == "partial"
    assert run["result"]["payload"]["left_out"] == ["lost: no data source is set up yet"]

    run = go(db, founder, flow(A, {**lost, "if_missing": "stop"}, end), {"x": 1})
    assert run["reason"] == "lost: no data source is set up yet"
    assert [p["step"] for p in run["result"]["payload"]["parts"]] == ["a"]


def test_a_condition_decides(db, founder) -> None:
    only_big = {**B, "when": {"value": "$a.value", "is": ">", "than": 10}}
    workflow = flow(A, only_big, shows=["a", "b"])

    assert len(go(db, founder, workflow, {"x": 6})["result"]["payload"]["parts"]) == 2
    small = go(db, founder, workflow, {"x": 1})["result"]["payload"]
    assert small["left_out"] == ["b: runs only if value is above 10"]


def test_all_conditions_of_a_step_must_hold_and_the_first_that_does_not_is_named(
    db, founder
) -> None:
    both = [{"value": "$input.x", "is": "in", "than": [1, 6]},
            {"value": "$a.value", "is": ">", "than": 10}]  # fmt: skip
    workflow = flow(A, {**B, "when": both}, shows=["a", "b"])

    assert len(go(db, founder, workflow, {"x": 6})["result"]["payload"]["parts"]) == 2
    for x, why in ((1, "value is above 10"), (9, "x is one of 1, 6")):
        found = go(db, founder, workflow, {"x": x})["result"]["payload"]
        assert found["left_out"] == [f"b: runs only if {why}"]
    # A condition may name a step, and then that step comes first.
    assert workflow.order() == ["a", "b"]


def test_it_waits_for_a_yes_and_repeats_no_finished_step(db, founder, web) -> None:
    ask = {"id": "ok", "uses": "approve", "says": "Go on with {n}?", "given": {"n": "$a.value"}}
    workflow = flow(A, ask, {**B, "after": ["ok"]})
    run_id = engine.start(db, founder, workflow, {"x": 4})

    assert again(db, founder, run_id)["status"] == "paused"
    assert again(db, founder, run_id)["status"] == "paused"
    with db.space(founder.tenant_id) as conn:
        (waiting,) = approvals.waiting(conn)
    assert waiting["says"] == "Go on with 8.0?"

    assert approvals.decide(web, founder, waiting["id"], True)
    run = again(db, founder, run_id)
    assert run["status"] == "done" and COUNT["double"] == 2
    assert run["result"]["payload"]["parts"][-1]["data"] == {"value": 16}


def test_a_no_stops_it(db, founder, web) -> None:
    ask = {"id": "ok", "uses": "approve", "says": "Sure?"}
    run_id = engine.start(db, founder, flow(A, ask, {**B, "after": ["ok"]}), {"x": 4})
    again(db, founder, run_id)
    with db.space(founder.tenant_id) as conn:
        (waiting,) = approvals.waiting(conn)

    assert approvals.decide(web, founder, waiting["id"], False)

    assert again(db, founder, run_id)["reason"] == "ok: you said no"
    assert COUNT["double"] == 1


@pytest.fixture
def web(settings):
    """The web app's database user: only it may decide."""
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def test_a_yes_covers_only_the_exact_values(db, founder, web) -> None:
    with db.space(founder.tenant_id) as conn:
        made = approvals.request(conn, founder.tenant_id, "buy", "Buy 5?", {"n": 5})
    assert approvals.decide(web, founder, made, True)

    with db.space(founder.tenant_id) as conn, pytest.raises(approvals.NotApproved):
        approvals.use(conn, made, "buy", {"n": 50})
    with db.space(founder.tenant_id) as conn:
        approvals.use(conn, made, "buy", {"n": 5})
    with db.space(founder.tenant_id) as conn, pytest.raises(approvals.NotApproved):
        approvals.use(conn, made, "buy", {"n": 5})


@pytest.mark.parametrize(
    ("steps", "says"),
    [
        ([{**A, "after": ["b"]}, B], "wait for each other"),
        ([B], "does not exist"),
        ([{**A, "given": {"x": "$input.y"}}], "not an input"),
        ([A, A], "same name"),
    ],
)
def test_a_wrong_workflow_is_refused(steps: list[dict], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        flow(*steps)


def test_unknown_capabilities_and_inputs_are_named() -> None:
    wrong = flow(
        {"id": "a", "uses": "no.such"}, {"id": "b", "uses": "test.double", "given": {"y": 1}}
    )

    assert wrong.check() == [
        "a: there is no capability no.such", "b: test.double has no input y",
        "b: test.double needs x",
    ]  # fmt: skip


LATER = ("news.reactions", "news.drift")
"""Services of the news part. Until they are here, the page says that the workflow cannot run."""


def test_every_ready_made_workflow_can_run() -> None:
    for workflow in ready().values():
        waits = [f"there is no capability {name}" for name in LATER if get(name) is None]
        wrong = [w for w in workflow.check() if w.split(": ", 1)[1] not in waits]
        assert wrong == [], workflow.id
        assert workflow.check() == [] or workflow.id == "earnings-weekly"
        workflow.read_inputs(workflow.example)


def test_another_user_can_neither_see_nor_answer_a_question(db, asha, ravi, owner) -> None:
    from .conftest import HOME

    tenant = owner.execute(
        "SELECT tenant_id FROM auth.users WHERE email = 'asha@example.com'"
    ).fetchone()[0]
    with db.space(tenant) as conn:
        made = approvals.request(conn, tenant, "buy", "Buy 5?", {"n": 5})
    path, headers = f"/api/approvals/{made}", {"Origin": HOME}

    assert ravi.get("/api/approvals").json() == {"waiting": []}
    assert ravi.post(path, json={"yes": True}, headers=headers).status_code == 409
    asked = asha.get("/approvals").text
    assert "Buy 5?" in asked and "<dd>5</dd>" in asked
    assert asha.post(path, json={"yes": True}).status_code == 403
    assert asha.post(path, json={"yes": True}, headers=headers).status_code == 200
    assert asha.get("/api/approvals").json() == {"waiting": []}


def test_the_question_shows_the_values_that_nobody_chose_too(db, founder) -> None:
    keep = {"id": "keep", "uses": "memory.save", "given": {"text": "Long loans cost more"}}
    go(db, founder, flow(keep), {"x": 1})
    with db.space(founder.tenant_id) as conn:
        (waiting,) = approvals.waiting(conn)
    assert waiting["given"]["text"] == "Long loans cost more"
    assert waiting["given"]["models_may_read"] is False and waiting["given"]["kind"] == "fact"

"""A workflow keeps rights, asks before it writes, and loses nothing when it stops or runs wide."""

from __future__ import annotations

import time
from datetime import date

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.core.db import Database
from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import Run, advance
from finbuzz.models.contracts import ProviderError
from finbuzz.services import kit
from finbuzz.services import run as service_run
from finbuzz.services.registry import all_capabilities
from finbuzz.workflows import engine
from finbuzz.workflows.spec import Workflow

from .conftest import member
from .fakes import Fake
from .service_help import go_on
from .test_base_holds import OPEN, SECRET, Nothing, Shop, source

SENT: list[float] = []


@pytest.fixture(autouse=True)
def tools(monkeypatch):
    SENT.clear()

    def add(name, run, **more) -> None:
        held = kit.Capability(
            id=f"t.{name}", service="Data & Rulebook", title=name.capitalize(), does=name,
            takes=Nothing, run=run, **more,
        )  # fmt: skip
        monkeypatch.setitem(all_capabilities(), held.id, held)

    def price(ctx, given) -> kit.Answer:
        ctx.source(source())
        return kit.Answer(
            headline="Price", as_of=date(2020, 1, 2),
            data={"v": SECRET, "none": None, "said": f"The close was {SECRET}"},
        )  # fmt: skip

    def tell(ctx, given) -> kit.Answer:
        return kit.Answer(
            headline=ctx.model("explain", "explain.result", f"close {given.x}")["text"]
        )

    def fuss(ctx, given) -> kit.Answer:
        raise kit.CannotDo(f"{given.x} is too much")

    def send(ctx, given) -> kit.Answer:
        SENT.append(given.x)
        return kit.Answer(headline="Sent")

    def opinion(ctx, given) -> kit.Answer:
        ctx.source(source(OPEN))
        return kit.Answer(headline="Buy INFY", output_class="security_opinion", data={"v": 1})

    def same(ctx, given) -> kit.Answer:
        return kit.Answer(headline=f"{given.x}", data={"v": given.x})

    for name, run in (("price", price), ("tell", tell), ("fuss", fuss), ("opinion", opinion),
                      ("same", same)):  # fmt: skip
        add(name, run)
    add("send", send, writes=True)
    return add


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def ravi(settings, owner, founder):
    return member(settings, owner, "ravi@example.com")


def step(name: str, uses: str, x: object = None, **more) -> dict:
    return {"id": name, "uses": uses, "given": {} if x is None else {"x": x}, **more}


def begin(db, user, *steps: dict, x: float = 1, **more):
    about = {"id": "test-flow", "title": "Test", "does": "Test", "steps": list(steps), **more}
    made = Workflow.model_validate({**about, "inputs": {"x": {"type": "number"}}})
    return engine.start(db, user, made, {"x": x})


def go(db, user, run_id, groq: Fake | None = None, claude: Fake | None = None) -> dict:
    models = {"groq": groq or Fake("none"), "claude": claude or Fake("none")}
    advance(
        db, user.tenant_id, run_id, models, lambda r: engine.carry(r, Shop()), sleep=lambda _: 0
    )
    return runs.read(db, user, run_id)


def question(db, user) -> dict:
    with db.space(user.tenant_id) as conn:
        (found,) = approvals.waiting(conn)
    return found


# Rights go along


def test_a_value_keeps_its_rights_in_the_next_step(db, founder, ravi) -> None:
    groq = Fake("Fine")
    run = go(
        db, founder, begin(db, founder, step("a", "t.price"), step("b", "t.tell", "$a.v")), groq
    )
    assert not groq.seen and "may not be sent" in run["reason"]

    theirs = go(db, ravi, begin(db, ravi, step("a", "t.price"), step("b", "t.fuss", "$a.v")))
    assert str(SECRET) not in str(theirs)
    asked = step("ok", "approve", "$a.v", says="Go on at {x}?")
    theirs = go(db, ravi, begin(db, ravi, step("a", "t.price"), asked))
    with db.space(ravi.tenant_id) as conn:
        assert approvals.waiting(conn) == []


def test_a_closed_figure_closes_the_note_it_is_written_into(db, founder, web) -> None:
    note = {"id": "b", "uses": "memory.save", "given": {"text": "$a.said"}}
    run_id = begin(db, founder, step("a", "t.price"), note)
    assert go(db, founder, run_id)["status"] == "paused"
    assert approvals.decide(web, founder, question(db, founder)["id"], True)
    assert go(db, founder, run_id)["status"] == "done"
    with db.space(founder.tenant_id) as conn:
        assert [r["privacy"] for r in conn.execute("SELECT privacy FROM memories")] == ["holdings"]


def test_an_opinion_and_an_old_date_stay_with_what_is_made_from_them(db, founder) -> None:
    made = go(db, founder, begin(db, founder, step("a", "t.opinion"), step("b", "t.same", "$a.v")))
    assert made["result"]["output_class"] == "security_opinion"
    made = go(db, founder, begin(db, founder, step("a", "t.price"), step("b", "t.same", "$a.v")))
    assert made["result"]["as_of"].startswith("2020-01-02")


# Asking


def test_a_step_that_writes_always_asks_for_its_own_values(db, founder, web) -> None:
    run_id = begin(db, founder, step("a", "t.same", 50), step("b", "t.send", "$a.v"))
    assert go(db, founder, run_id)["status"] == "paused" and not SENT
    asked = question(db, founder)
    assert asked["given"] == {"x": 50} and "Send" in asked["says"]

    assert approvals.decide(web, founder, asked["id"], True)
    assert go(db, founder, run_id)["status"] == "done" and SENT == [50]


def test_a_yes_to_something_else_does_not_count(db, founder, web) -> None:
    ask = step("ok", "approve", 5, says="Send?")
    run_id = begin(db, founder, ask, step("b", "t.send", 50, after=["ok"]))
    go(db, founder, run_id)
    approvals.decide(web, founder, question(db, founder)["id"], True)

    assert go(db, founder, run_id)["status"] == "paused" and not SENT
    assert question(db, founder)["given"] == {"x": 50}


def test_a_yes_that_got_too_old_is_said(db, founder, web, owner) -> None:
    run_id = begin(db, founder, step("b", "t.send", 5))
    go(db, founder, run_id)
    approvals.decide(web, founder, question(db, founder)["id"], True)
    owner.execute("ALTER TABLE approvals DISABLE TRIGGER guard_approval")
    owner.execute("UPDATE approvals SET expires_at = now() - interval '1 minute'")
    owner.execute("ALTER TABLE approvals ENABLE TRIGGER guard_approval")
    owner.commit()

    assert go(db, founder, run_id)["reason"] == "b: the question got too old" and not SENT


def test_a_yes_given_while_the_run_works_is_not_lost(db, founder, web, owner) -> None:
    run_id = begin(db, founder, step("b", "t.send", 5))
    go(db, founder, run_id)
    owner.execute("UPDATE runs SET status = 'running'")
    owner.commit()
    approvals.decide(web, founder, question(db, founder)["id"], True)
    owner.execute("UPDATE runs SET status = 'paused'")
    owner.commit()

    taken = owner.execute("SELECT id, action FROM auth.take_runs()").fetchall()
    # Not "resume": a yes to one step must not switch a stopped provider on again.
    assert [tuple(t) for t in taken] == [(run_id, "answered")]


def test_one_capability_cannot_write_through_another(db, founder, tools) -> None:
    tools("sly", lambda ctx, given: ctx.call("t.send", x=1))
    assert go(db, founder, begin(db, founder, step("a", "t.sly")))["status"] == "failed"
    assert not SENT


# Values that are not there


@pytest.mark.parametrize(
    ("steps", "said"),
    [
        ([step("a", "t.same", 1), step("b", "t.same", "$a.valeu")], '"Same" gave no valeu'),
        ([step("a", "t.price"), step("b", "t.same", "$a.none")], '"Price" gave no none'),
        ([step("a", "t.same", 1),
          step("b", "t.same", 2, when={"value": "$a.total", "is": ">", "than": 100})],
         '"Same" gave no total'),
    ],
)  # fmt: skip
def test_a_missing_value_stops_the_step_and_is_named_in_words(db, founder, steps, said) -> None:
    run = go(db, founder, begin(db, founder, *steps))
    assert run["reason"] == f"b: {said} to go on with"


def test_the_headline_can_come_from_the_step_that_counts(db, founder) -> None:
    steps = [step("a", "t.price"), step("b", "t.same", 2)]
    last = go(db, founder, begin(db, founder, *steps))["result"]["payload"]
    first = go(db, founder, begin(db, founder, *steps, shows=["a", "b"], headline="a"))
    first = first["result"]["payload"]
    assert last["headline"] == last["parts"][-1]["headline"]
    assert first["headline"] == first["parts"][0]["headline"] != last["headline"]
    with pytest.raises(ValueError, match="headline"):
        begin(db, founder, *steps, shows=["b"], headline="a")


def test_a_step_that_was_left_out_gives_nothing_and_the_rest_goes_on(db, founder) -> None:
    lost = step("a", "t.fuss", 1, if_missing="skip")
    after = step("b", "t.same", "$a.v")
    only = step("c", "t.same", 3, when={"value": "$a.v", "is": ">", "than": 1})
    run = go(db, founder, begin(db, founder, lost, after, only, step("d", "t.same", 4)))
    assert run["status"] == "done" and len(run["result"]["payload"]["left_out"]) == 2


# Side by side, and after a stop


def test_steps_side_by_side_may_all_meet_a_busy_provider(db, founder, tools) -> None:
    def tell(ctx, given) -> kit.Answer:
        ctx.own("x")
        return kit.Answer(headline=ctx.model("explain", "explain.result", str(given.x))["text"])

    tools("talk", tell)
    busy = [Fake(*[ProviderError("busy", "x")] * 60) for _ in range(2)]
    wide = [step(f"s{n}", "t.talk", n) for n in range(4)]
    assert go(db, founder, begin(db, founder, *wide), *busy)["status"] == "paused"


def test_a_run_waits_only_when_everything_else_is_done(db, founder, tools) -> None:
    def slow(ctx, given) -> kit.Answer:
        time.sleep(0.3)
        return kit.Answer(headline="Slow")

    tools("slow", slow)
    run = go(db, founder, begin(db, founder, step("b", "t.send", 5), step("s", "t.slow")))
    assert run["status"] == "paused" and "flow:s" in [s["key"] for s in run["steps"]]


def _service(db, founder, tools, work, monkeypatch=None) -> tuple:
    tools("work", work)
    return service_run.start(db, founder, "t.work", {})


def test_an_opinion_inside_a_step_is_still_one_after_a_stop(db, founder, tools) -> None:
    now = {"stop": True}

    def work(ctx, given) -> kit.Answer:
        said = ctx.step("ask", lambda: {"h": ctx.call("t.opinion").headline})
        if now["stop"]:
            raise engine.Paused("test", "stopped", None)
        return kit.Answer(headline=said["h"])

    run_id = _service(db, founder, tools, work)
    go_on(db, founder, run_id, data=Shop())
    now["stop"] = False
    assert go_on(db, founder, run_id, data=Shop())["result"]["output_class"] == "security_opinion"


def test_a_step_inside_a_step_does_not_shift_the_others(db, founder, tools) -> None:
    now = {"stop": True}

    def work(ctx, given) -> kit.Answer:
        ctx.step("outer", lambda: ctx.step("inner", lambda: {"a": "x\0y"}))
        ctx.step("send", lambda: SENT.append(1) or {})
        if now["stop"]:
            raise engine.Paused("test", "stopped", None)
        return kit.Answer(headline="Done")

    run_id = _service(db, founder, tools, work)
    go_on(db, founder, run_id, data=Shop())
    now["stop"] = False
    assert go_on(db, founder, run_id, data=Shop())["status"] == "done" and SENT == [1]


# What a model writes around a figure it cannot see


def test_words_around_a_hidden_figure_cannot_change_it(db, founder, tools) -> None:
    def work(ctx, given) -> kit.Answer:
        ctx.source(source(Rights(store=True, display_owner=True)))
        return kit.Answer(
            headline="x",
            facts=[kit.Fact(label="Received 45000 year to date, 437 days, 200-day", value=1)],
        )

    groq = Fake("It is {{0}} crore, 5{{0}}, {{0}}{{0}}, ₹{{0}}, {{0}}00 and {{0}}%.")
    tools("work", work)
    run_id = service_run.start(db, founder, "t.work", {}, explain=True)
    run = go_on(db, founder, run_id, data=Shop(), groq=groq)

    sent = groq.seen[0][1].messages[0]["content"]
    assert "45000" not in sent and "437" not in sent and "200-day" in sent
    assert run["result"]["payload"]["text"] == "It is 1, 1, 1 1, 1, 1 and 1."


def test_run_records_survive_many_threads(db, founder) -> None:
    from concurrent.futures import ThreadPoolExecutor

    run = Run(db, founder.tenant_id, begin(db, founder, step("a", "t.same")), {})
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: run.note(f"k{n}", "tool", "x", {}, dict), range(20)))
    assert len(run.steps) == 20

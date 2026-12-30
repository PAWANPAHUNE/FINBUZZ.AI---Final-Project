"""What a run writes keeps the strictest rights of every figure that was put into it."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.core.db import Database
from finbuzz.harness import approvals
from finbuzz.memory.search import recall
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities

from .fakes import Fake
from .gym_help import call, go_on, play, use
from .test_base_holds import OPEN, Nothing, source
from .test_gym_closed import PRICE, barred, leaks, told


@pytest.fixture
def app(settings):
    held = Database(settings.app_url)
    held.open()
    yield held
    held.close()


def asked(db, user) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return approvals.waiting(conn)


def sent(model: Fake) -> str:
    return str([(r.system, r.messages) for _, r in model.seen])


def keep(db, app, user, name: str = "memory.save", data=None, **values):
    """A task that reads the closed price and wants to write it down. You say yes if asked."""
    model = Fake(call(PRICE), call(use(name, **values)), "Done.", "Done.")
    data = data or barred()
    more = {"agent": "trade-journal"} if name.startswith("journal.") else {}
    run = play(db, user, "Note the INFY close", model, data=data, **more)
    question = asked(db, user)
    for one in question:
        assert approvals.decide(app, user, one["id"], True)
    if question:
        run = go_on(db, user, run["id"], model, data=data)
    assert not leaks(sent(model))
    return run, question


@pytest.mark.parametrize("more", [{}, {"copied_from": "a page", "models_may_read": True},
                                  {"privacy": "personal"}])  # fmt: skip
def test_no_later_model_reads_a_closed_figure_from_a_note(db, founder, app, more) -> None:
    run, [question] = keep(db, app, founder, text="INFY close was {{r1.0}}", title="infy", **more)
    assert run["status"] == "done", run["reason"]
    assert "no model may see" in question["says"]
    assert question["given"]["privacy"] == "holdings", "you say yes to what is really saved"

    later = Fake(
        call(use("memory.search", question="INFY close"), PRICE),
        call(use("memory.search", question="What was the INFY close?", look_in="notes")),
        "ok", "ok",
    )  # fmt: skip
    again = play(db, founder, "What did I save on the INFY close?", later, data=barred())
    assert again["status"] == "done", again["reason"]
    assert not leaks(sent(later))

    class Where:
        id, tenant_id = None, founder.tenant_id

    Where.db = db
    kind = "evidence" if more.get("copied_from") else "memory"
    found = recall(Where, "INFY close", kind=kind, for_model=False).found
    assert "1537" in found[0].text, "you find it"
    assert not found[0].ai_process


def test_a_closed_figure_in_the_journal_stays_closed_there(db, founder, app) -> None:
    run, question = keep(db, app, founder, "journal.new_idea", symbol="INFY",
                         statement="It holds above {{\nr1.0}}")  # fmt: skip
    assert question and run["status"] == "done", run["reason"]
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute("SELECT made_from FROM theses").fetchall()
    assert [s["rights"]["ai_process"] for r in rows for s in r["made_from"]] == [False]


def test_a_service_that_cannot_keep_rights_does_not_take_a_closed_figure(
    db, founder, app, monkeypatch
) -> None:
    careless = replace(all_capabilities()["journal.new_idea"], keeps_rights=False)
    monkeypatch.setitem(all_capabilities(), "journal.new_idea", careless)
    run, question = keep(db, app, founder, "journal.new_idea", symbol="INFY",
                         statement="It holds above {{\nr1.0}}")  # fmt: skip
    assert not question, "you are not asked for what cannot be done"
    assert run["status"] == "done"
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM theses").fetchone()["n"] == 0


def test_a_figure_that_may_not_be_kept_is_not_written_down(db, founder, app) -> None:
    data = barred()
    data.rights = Rights(display_owner=True, derive=True)
    run, question = keep(db, app, founder, data=data, text="INFY close was {{r1.0}}")
    assert not question and run["status"] == "done"
    assert any("do not allow keeping" in n for n in run["result"]["payload"]["notes"])


def test_every_new_writing_service_is_safe_without_doing_anything(db, founder, monkeypatch) -> None:
    done = []

    def write(ctx: kit.Context, given: Nothing) -> kit.Answer:
        done.append(given.x)
        return kit.Answer(headline="Kept", sources=[source(OPEN)])

    made = kit.Capability(id="test.write", service="Data & Rulebook", title="It", does="Does it",
                          takes=Nothing, run=write, writes=True)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "test.write", made)

    class Run:
        id, tenant_id, row = uuid4(), founder.tenant_id, {"input": {}}

    Run.db = db
    ctx = kit.Context(Run, barred())
    ctx.put_in([source().model_dump(mode="json")], [])
    with pytest.raises(kit.CannotDo, match="no model may see"):
        ctx.finish(made, {"x": 5})
    assert not done


def test_you_say_yes_to_every_value_also_those_that_nobody_named(db, founder) -> None:
    play(db, founder, "Keep it", Fake(call(use("memory.save", text="I risk 1%", title="t"))))
    [question] = asked(db, founder)
    assert question["given"]["models_may_read"] is False
    assert question["given"]["privacy"] == "personal"
    assert set(question["given"]) == set(all_capabilities()["memory.save"].takes.model_fields)


def test_an_open_figure_is_saved_as_before(db, founder, app) -> None:
    model = Fake(call(use("sums.loan", amount=5000000, yearly_rate=8.5, months=240)),
                 call(use("memory.save", text="The payment is {{r1.0}}")), "Done.")  # fmt: skip
    run = play(db, founder, "Loan of 5000000 at 8.5 for 240 months, and note it", model)
    [question] = asked(db, founder)
    assert question["given"]["privacy"] == "personal"
    assert "43391.16" in question["given"]["text"]
    assert approvals.decide(app, founder, question["id"], True)
    assert go_on(db, founder, run["id"], model)["status"] == "done"
    assert told(run)


@pytest.mark.parametrize("kind", ["goal, limit or preference", "way of working"])
def test_you_are_not_asked_for_a_note_that_a_model_may_never_write(db, founder, kind) -> None:
    asks = call(use("memory.save", text="College fee in 6 years", kind=kind))
    model = Fake(asks, "Done.", "Done.")
    run = play(db, founder, "Keep my goal", model)
    assert asked(db, founder) == []
    assert run["status"] == "done", run["reason"]
    assert "only the user can write" in sent(model)

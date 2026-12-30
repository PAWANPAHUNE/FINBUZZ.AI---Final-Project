"""What the security review asked to be proven: one yes is one action, one change is saved once,
and nobody else gets at any of it."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from finbuzz.core.db import Database
from finbuzz.gym import run as gym
from finbuzz.harness import approvals
from finbuzz.harness.engine import Run
from finbuzz.services.theses import store as theses
from finbuzz.skills import store

from .fakes import Fake
from .gym_help import go_on, move, use
from .test_gym_page import ORIGIN, start
from .test_pages_work import user_of

TABLES = ("memories", "memory_versions", "theses", "thesis_events")
NOTE = {"text": "Long loans cost more", "kind": "lesson"}


@pytest.fixture
def app(settings, db):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def me(owner, asha):
    return user_of(owner, "asha@example.com")


def waiting(db, user, run_id) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return [a for a in approvals.waiting(conn) if a["run_id"] == run_id]


def counts(db, user) -> dict[str, int]:
    with db.space(user.tenant_id) as conn:
        return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in TABLES}


# One yes


def test_a_yes_is_for_one_action_only(db, app, founder) -> None:
    """The model asks for the same change twice in one task: that is two questions."""
    run_id = gym.start(db, founder, {"task": "Remember it", "engine": "claude"})
    claude = Fake(*[move(use("memory.save", **NOTE))] * 2, move(answer="It is saved."))
    asked = []
    for _ in range(2):
        assert go_on(db, founder, run_id, claude=claude)["status"] == "paused"
        (one,) = waiting(db, founder, run_id)
        asked.append(one["id"])
        assert approvals.decide(app, founder, one["id"], True)
        assert not approvals.decide(app, founder, one["id"], True)
    assert go_on(db, founder, run_id, claude=claude)["status"] == "done"
    assert asked[0] != asked[1]
    with db.space(founder.tenant_id) as conn:
        assert [approvals.state(conn, a) for a in asked] == ["used", "used"]


def test_a_yes_to_other_values_than_the_ones_shown_does_nothing(db, app, owner, founder) -> None:
    run_id = gym.start(db, founder, {"task": "Remember it", "engine": "claude"})
    claude = Fake(move(use("memory.save", **NOTE)), move(answer="No."), move(answer="No."))
    go_on(db, founder, run_id, claude=claude)
    (one,) = waiting(db, founder, run_id)
    changed = {**one["given"], "text": "Something else"}
    change = "UPDATE approvals SET {}given = %s WHERE id = %s"
    sent = (Jsonb(changed), one["id"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), app.space(founder.tenant_id) as conn:
        conn.execute(change.format(""), sent)
    # The app cannot do it. Somebody with the whole database could, and it still fits no action.
    hashed = approvals._hash(one["action"], changed)
    owner.execute(change.format(f"status = 'approved', given_hash = '{hashed}', "), sent)
    go_on(db, founder, run_id, claude=claude)
    assert counts(db, founder)["memories"] == 0


# One change


class Killed(BaseException):
    pass


@pytest.mark.parametrize("before", [True, False], ids=["before it", "after it"])
@pytest.mark.parametrize("service", ["journal.new_idea", "journal.write", "memory.link"])
def test_killed_at_any_step_a_change_is_saved_once(
    db, app, founder, monkeypatch, service, before
) -> None:
    lead = {"agent": "trade-journal"} if service.startswith("journal.") else {}

    def script() -> list:
        """A new idea for every run, because the journal keeps the same idea only once."""
        if service == "memory.link":
            given = {"first": f"P {uuid4().hex}", "relation": "promoter of", "second": "Mills"}
        else:
            idea = {"symbol": "INFY", "statement": f"Base {uuid4().hex}", "kind": "breakout"}
            given = idea
        if service == "journal.write":
            with db.space(founder.tenant_id) as conn:
                row = theses.create(conn, theses.Idea(**idea), str(uuid4()), date(2026, 1, 5))
            given = {"idea": str(row["id"]), "text": "Too large before the results"}
        return [move(use(service, **given)), move(answer="It is saved.")]

    def carry(run_id, claude) -> dict:
        run = go_on(db, founder, run_id, claude=claude)
        if run["status"] == "paused":
            (one,) = waiting(db, founder, run_id)
            assert approvals.decide(app, founder, one["id"], True)
            run = go_on(db, founder, run_id, claude=claude)
        return run

    def begin() -> tuple:
        said = script()
        held = counts(db, founder)
        run_id = gym.start(db, founder, {"task": "Keep this", "engine": "claude", **lead})
        return said, held, run_id, Fake(*said)

    def grown(held: dict) -> dict:
        return {t: n - held[t] for t, n in counts(db, founder).items()}

    _, held, run_id, claude = begin()
    whole = carry(run_id, claude)
    assert whole["status"] == "done", whole["reason"]
    told = [s["response"].get("told", {}) for s in whole["steps"] if s["kind"] == "tool"]
    assert not any("error" in t for t in told), told
    right, keys, save = grown(held), [s["key"] for s in whole["steps"]], Run._save
    assert sum(right.values())

    for at in range(1, len(keys) + 1):
        said, held, run_id, claude = begin()
        count: list[str] = []

        def dying(self, key, *args, at=at, count=count, **more):
            count.append(key)
            if before and len(count) == at:
                raise Killed
            row = save(self, key, *args, **more)
            if len(count) == at:
                raise Killed
            return row

        monkeypatch.setattr(Run, "_save", dying)
        with pytest.raises(Killed):
            carry(run_id, claude)
        monkeypatch.setattr(Run, "_save", save)
        if before and count[-1] in ("turn:1", "turn:2"):
            claude.script.insert(0, said[len(claude.seen) - 1])  # This reply was never saved.
        run = carry(run_id, claude)
        assert run["status"] == "done", (at, count[-1], run["reason"])
        assert grown(held) == right, (at, count[-1])


# Nobody else


def test_another_user_gets_at_nothing_through_the_api(asha, ravi, me, db) -> None:
    where = start(asha, task="Remember this", engine="claude")
    run_id = where.rsplit("/", 1)[1]
    claude = Fake(move(use("memory.save", **NOTE)), move(answer="It is saved."))
    assert go_on(db, me, run_id, claude=claude)["status"] == "paused"
    ((one),) = asha.get("/api/approvals").json()["waiting"]

    def post(who, path: str, **sent) -> int:
        return who.post(path, json=sent, headers=ORIGIN).status_code

    assert ravi.get("/api/approvals").json() == {"waiting": []}
    assert NOTE["text"] not in ravi.get("/approvals").text
    assert post(ravi, f"/api/approvals/{one['id']}", yes=True) == 409
    assert ravi.get(f"/api/runs/{run_id}").status_code == 404
    assert run_id not in ravi.get("/api/runs").text and run_id not in ravi.get("/gym").text
    for wanted in ("cancel", "resume"):
        assert post(ravi, f"/api/runs/{run_id}/{wanted}") in (404, 409)
    assert post(asha, f"/api/approvals/{one['id']}", yes=True) == 200
    assert go_on(db, me, run_id, claude=claude)["status"] == "done"
    assert post(ravi, f"/api/gym/{run_id}/mark", good=True) == 409
    assert post(asha, f"/api/gym/{run_id}/mark", good=True) == 200
    assert "wait for your mark" not in ravi.get("/gym").text


def test_another_user_can_neither_release_nor_undo_your_skill(asha, ravi, me, db) -> None:
    row = store.add(db, me.tenant_id, "my-way", "One line", "A text", "imported")
    sent = {"answer": "release", "mark": row["hash"]}

    def post(who, path: str, **data) -> int:
        return who.post(f"/skills/my-way/{path}", data=data, headers=ORIGIN).status_code

    assert post(ravi, "1", **sent) == 409
    assert post(asha, "1", **sent) == 303 and post(asha, "1", **sent) == 409
    assert post(ravi, "undo") == 409 and "In use: " in asha.get("/skills/my-way").text
    assert "my-way" not in ravi.get("/skills").text

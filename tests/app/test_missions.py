"""Six real jobs for the start page of the Gym: whole, allowed, and started with your own values."""

from __future__ import annotations

import re

import pytest

from finbuzz.agents.profiles import all_profiles
from finbuzz.core.db import Database
from finbuzz.gym import missions
from finbuzz.harness import runs
from finbuzz.services.registry import get

from .conftest import HOME
from .fakes import Fake
from .gym_help import go_on, move
from .portfolio_help import TYPED, saved
from .test_pages_work import user_of

FROM = {"Origin": HOME}
IDS = [m.id for m in missions.all_missions().values()]
WHERE = "/api/gym/missions"


@pytest.fixture
def asha_user(asha, owner):
    return user_of(owner, "asha@example.com")


@pytest.fixture
def web(settings):
    """The app's own sign-in to the database: only through it a person says yes."""
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _start(client, mission: str, **sent):
    return client.post(f"{WHERE}/{mission}/runs", headers=FROM, json=sent)


def _task(db, user, reply) -> dict:
    assert reply.status_code == 201, reply.text
    return runs.read(db, user, reply.json()["id"])["input"]


def test_there_are_six_and_the_founder_s_words_are_among_them() -> None:
    assert len(IDS) == 6 == len(set(IDS))
    assert IDS[0] == "portfolio-health"


@pytest.mark.parametrize("name", IDS)
def test_the_leader_may_use_every_service_that_the_job_will_need(name: str) -> None:
    mission = missions.all_missions()[name]
    role = all_profiles()[mission.role]
    assert mission.services
    for one in mission.services:
        held = get(one.id)
        assert held is not None, one.id
        assert role.may_use(held), f"{mission.role} may not use {one.id}"
        assert not held.writes, one.id
        unknown = set(one.trial) - set(held.takes.model_fields)
        assert not unknown, (one.id, unknown)


@pytest.mark.parametrize("name", IDS)
def test_every_place_has_a_box_and_every_box_a_place(name: str) -> None:
    mission = missions.all_missions()[name]
    text = " ".join((mission.title, mission.task, *mission.limits))
    assert set(re.findall(r"\{(\w+)\}", text)) == {b.name for b in mission.asks_for}
    task, limits = missions.fill(mission, {})
    assert "{" not in task + "".join(limits)
    assert len(task) <= 4000 and "\n" not in task


def test_the_agent_is_offered_what_the_job_names_and_the_story_says_so(db, founder) -> None:
    from finbuzz.gym import run as gym
    from finbuzz.web.story import build

    mission = missions.all_missions()["portfolio-health"]
    task, _ = missions.fill(mission, {})
    given = {"task": task, "agent": mission.role, "engine": "claude"}
    named = [s.id for s in mission.services]
    for name in (mission.id, ""):
        claude = Fake(move(answer="No portfolio is saved, so nothing could be looked at."))
        run_id = gym.start(db, founder, given, mission=name)
        go_on(db, founder, run_id, claude=claude)
        told = build.read(db, founder, run_id)
        offered = told.context.offered
        assert told.run.mission == (name or None)
        if name:
            assert [o.id for o in offered] == named
            assert {o.why for o in offered} == {"This ready job names it"}
            first = claude.seen[0][1].messages[-1]["content"]
            assert all(i in first for i in named)
        else:
            assert len(offered) == 4 and [o.id for o in offered] != named[:4]


def test_a_job_says_what_it_needs_before_it_can_start(asha, db) -> None:
    def shown() -> dict:
        return {m["id"]: m for m in asha.get(WHERE).json()["missions"]}

    first = shown()
    assert list(first) == IDS
    health = first["portfolio-health"]
    assert health["needs"] == [
        {"what": "A saved portfolio", "there": False, "open": "portfolio.save"}
    ]
    assert health["role"] == {"id": "portfolio-management", "name": "Portfolio analyst"}
    assert health["last"] is None
    assert health["reads"][0]["private"] is True
    assert all(
        s["there"] and s["title"] and s["does"] for m in first.values() for s in m["services"]
    )
    assert "try" not in str(health["services"]) and "trial" not in str(health["services"])
    assert first["money-to-work"]["title"].startswith("Put ₹2,00,000 to work")
    assert not first["my-trades"]["needs"][0]["there"]


def test_the_box_holds_the_portfolio_you_saved_and_not_a_plan(asha, asha_user, db, web) -> None:
    saved(db, web, asha_user, "Long term", holdings=TYPED)
    health = asha.get(WHERE).json()["missions"][0]
    assert health["needs"][0]["there"] is True
    box = health["asks_for"][0]
    assert (box["value"], box["choices"]) == ("Long term", ["Long term"])


def test_it_starts_with_your_values_in_their_places(asha, asha_user, db) -> None:
    sent = _start(asha, "money-to-work", values={"amount": "350000", "portfolio": "Long  term",
                                                 "most_share": "15"})  # fmt: skip
    kept = _task(db, asha_user, sent)
    given = kept["given"]
    assert kept["mission"] == "money-to-work"
    assert "₹3,50,000 of new money for my saved portfolio “Long term”" in given["task"]
    assert given["limits"] == ["At most 15% in one share", "At most 35% in one sector"]
    assert (given["agent"], given["effort"]) == ("master-orchestrator", "deep")


def test_a_start_with_no_values_takes_what_the_boxes_show(asha, asha_user, db, web) -> None:
    saved(db, web, asha_user, "Long term", holdings=TYPED)
    kept = _task(db, asha_user, _start(asha, "portfolio-health"))
    assert "my saved portfolio “Long term”" in kept["given"]["task"]


def test_the_words_may_be_your_own(asha, asha_user, db) -> None:
    sent = _start(asha, "share-dossier", task="Only the accounts of {share}, please",
                  values={"share": "tcs"})  # fmt: skip
    assert _task(db, asha_user, sent)["given"]["task"] == "Only the accounts of TCS, please"


def test_a_value_cannot_open_another_place(asha, asha_user, db) -> None:
    sent = _start(asha, "rule-or-luck", values={"rule": "Buy when {from} is\nnear {to}"})
    assert "“Buy when {from} is near {to}”" in _task(db, asha_user, sent)["given"]["task"]


@pytest.mark.parametrize(
    ("mission", "values", "words"),
    [
        ("money-to-work", {"amount": "a lot"}, "amount"),
        ("money-to-work", {"amount": "-5"}, "above zero"),
        ("money-to-work", {"most_share": "140"}, "100"),
        ("share-dossier", {"share": "INFY, TCS and all others"}, "symbol"),
        ("share-dossier", {"share": " "}, "share"),
        ("rule-or-luck", {"from": "last year"}, "day"),
        ("rule-or-luck", {"rule": "x" * 1001}, "1,000"),
        ("rule-or-luck", {"from": "2024-01-01", "to": "2020-01-01"}, "before"),
        ("results-week", {"days": "900"}, "days"),
        ("results-week", {"week": "7"}, "week"),
    ],
)
def test_a_wrong_value_is_refused_in_plain_words(asha, mission, values, words) -> None:
    reply = _start(asha, mission, values=values)
    assert reply.status_code == 422
    assert words in str(reply.json()["detail"])


def test_nobody_starts_a_job_that_is_not_there_or_without_signing_in(asha, client) -> None:
    assert _start(asha, "get-rich").status_code == 404
    assert client.get(WHERE).status_code == 401
    assert client.post(f"{WHERE}/share-dossier/runs", headers=FROM, json={}).status_code == 401


def test_the_last_run_is_yours_and_finished(asha, ravi, asha_user, db) -> None:
    def last(client) -> dict | None:
        return next(m for m in client.get(WHERE).json()["missions"] if m["id"] == "share-dossier")[
            "last"
        ]

    run_id = _start(asha, "share-dossier").json()["id"]
    assert last(asha) is None
    with db.space(asha_user.tenant_id) as conn:
        conn.execute(
            "UPDATE runs SET status = 'done', started_at = now() - interval '90 seconds', "
            "finished_at = now(), result = %s WHERE id = %s",
            ('{"status": "ok", "payload": {"headline": "Done", "text": "Done"}}', run_id),
        )
    shown = last(asha)
    assert shown["run"] == run_id and round(shown["seconds"]) == 90 and shown["state"] == "Done"
    assert last(ravi) is None
    with db.space(asha_user.tenant_id) as conn:
        conn.execute(
            "INSERT INTO run_steps (tenant_id, run_id, key, kind, name, request, response) "
            "VALUES (%s, %s, 'ask:1', 'check', 'asked you', '{}', '{}')",
            (asha_user.tenant_id, run_id),
        )
    assert last(asha)["seconds"] is None, "how long it waited for a yes is not known"


def test_a_run_without_an_answer_is_not_shown_as_the_last_one(asha, asha_user, db) -> None:
    run_id = _start(asha, "share-dossier").json()["id"]
    with db.space(asha_user.tenant_id) as conn:
        conn.execute(
            "UPDATE runs SET status = 'failed', finished_at = now() WHERE id = %s", (run_id,)
        )
    shown = {m["id"]: m for m in asha.get(WHERE).json()["missions"]}
    assert shown["share-dossier"]["last"] is None

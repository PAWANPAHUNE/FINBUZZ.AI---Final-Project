"""The page to see and start workflows, with the questions they wait on and their state."""

from __future__ import annotations

import re

import pytest

from finbuzz.core.identity import User
from finbuzz.files import store
from finbuzz.workflows.library import ready

from .conftest import HOME
from .portfolio_help import flow_on, market, saved
from .test_portfolio_files import STATEMENT


@pytest.fixture
def me(asha, owner) -> User:
    row = owner.execute("SELECT id, tenant_id FROM auth.users WHERE email = 'asha@example.com'")
    return User(*row.fetchone(), "asha@example.com", "founder")


@pytest.fixture
def held(asha, me, db):
    """Made-up holdings that Asha said yes to."""
    return saved(db, asha.app.state.db, me, holdings=[{"symbol": "INFY", "quantity": 10}])


def _start(browser, workflow_id: str, **sent):
    return browser.post(f"/workflows/{workflow_id}", data=sent, headers={"Origin": HOME})


def test_every_workflow_is_listed_and_has_a_form(asha) -> None:
    page = asha.get("/workflows").text
    for held in ready().values():
        assert f'href="/workflows/{held.id}"' in page and held.does in page
        form = asha.get(f"/workflows/{held.id}")
        assert form.status_code == 200
        for name in held.inputs:
            assert re.search(rf'name="{name}[".]', form.text), (held.id, name)
    assert 'href="/workflows"' in asha.get("/services").text
    assert asha.get("/workflows/no-such-one").status_code == 404


def test_the_page_says_what_it_does_and_where_it_asks(asha) -> None:
    page = asha.get("/workflows/portfolio-import").text
    assert "Read holdings without saving" in page and "asks you first" in page


def test_a_form_never_arrives_filled_with_the_example(asha) -> None:
    page = asha.get("/workflows/portfolio-build").text
    assert "tobacco" not in page
    boxes = re.findall(r"<textarea[^>]*>(.*?)</textarea>", page, re.DOTALL)
    assert not [b for b in boxes if "banks" in b or "ITC" in b]
    assert "Example" in page and "ITC" in page


def test_a_decision_is_never_written_for_a_person(asha) -> None:
    assert _start(asha, "portfolio-weekly", portfolio="Main").status_code == 422
    assert (
        "No change this week"
        not in re.findall(r'name="decision"[^>]*', asha.get("/workflows/portfolio-weekly").text)[0]
    )


def test_a_workflow_started_here_waits_for_a_yes_given_here(asha, me, held, db) -> None:
    started = _start(asha, "portfolio-rebalance", portfolio="Main", band="0.5", name="Way back")
    assert started.status_code == 303, started.text
    assert "Waiting to start" in asha.get("/workflows").text

    file = store.save(db, me, "made-up.csv", _csv())
    started = _start(asha, "portfolio-import", file=str(file.id), name="Broker")
    run_id = started.headers["location"].rsplit("/", 1)[1]
    run = flow_on(db, me, run_id, data=market())
    assert run["status"] == "paused", run["reason"]

    page = asha.get("/workflows").text
    assert "Save these holdings as a new version of Broker?" in page and "Nobody Knows Ltd" in page
    action = re.search(r'action="(/approvals/[^"]+)"', page)[1]
    assert asha.post(action, data={"answer": "yes"}, headers={"Origin": HOME}).status_code == 303
    assert flow_on(db, me, run_id, data=market())["status"] == "done"
    page = asha.get("/workflows").text
    assert "Save these holdings" not in page and "Done" in page


def _csv() -> bytes:
    from . import file_samples as make

    return make.csv(STATEMENT)


def test_a_workflow_that_could_do_nothing_is_not_called_done(asha, me, db) -> None:
    started = _start(asha, "portfolio-holdings-review", portfolio="Nowhere")
    run = flow_on(db, me, started.headers["location"].rsplit("/", 1)[1], data=market())
    assert "no saved portfolio called Nowhere" in run["reason"]
    row = re.search(r"<tr>(?:(?!</tr>).)*Review of your holdings.*?</tr>",
                    asha.get("/workflows").text, re.DOTALL)[0]  # fmt: skip
    assert "Not done" in row and "Nowhere" in row and "Done<" not in row


def test_wrong_values_are_named_and_what_was_typed_stays(asha) -> None:
    page = _start(asha, "portfolio-rebalance", portfolio="Mine", band="many")
    assert page.status_code == 422 and "band" in page.text and 'value="Mine"' in page.text


def test_only_ones_own_runs_and_questions_are_shown(asha, ravi, me, held, db) -> None:
    _start(asha, "portfolio-holdings-review", portfolio="Main")
    assert "Review of your holdings" in asha.get("/workflows").text.split("Your runs")[1]
    assert "Review of your holdings" not in ravi.get("/workflows").text.split("Your runs")[1]


def test_nobody_starts_one_from_another_site_or_without_signing_in(asha, client) -> None:
    assert asha.post("/workflows/report-daily", data={}).status_code == 403
    assert client.get("/workflows").status_code in (303, 401)

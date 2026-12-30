"""Asking, watching, stopping and undoing through the pages, with scripted models behind them."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness.engine import advance
from finbuzz.improve import cycle
from finbuzz.models.contracts import ProviderError, Reply, Usage

from .conftest import HOME
from .fakes import Fake
from .test_improve import improver, solver

ORIGIN = {"Origin": HOME}
SECRET = "canary question 7431"


def user_of(owner: psycopg.Connection, email: str) -> User:
    return User(
        *owner.execute(
            "SELECT id, tenant_id, email, user_class FROM auth.users WHERE email = %s", (email,)
        ).fetchone()
    )


@pytest.fixture
def me(owner: psycopg.Connection, asha: TestClient) -> User:
    return user_of(owner, "asha@example.com")


def ask(browser: TestClient, question: str, **more: str) -> str:
    """The plain way, without services. test_ask_services.py has the other one."""
    given = {"question": question, "plain": "on", **more}
    reply = browser.post("/ask", data=given, headers=ORIGIN)
    assert reply.status_code == 303, reply.text
    return reply.headers["location"]


def answer(db: Database, user: User, where: str, groq: Fake, claude: Fake, **more) -> None:
    run_id = where.rsplit("/", 1)[1]
    advance(
        db, user.tenant_id, run_id, {"groq": groq, "claude": claude}, sleep=lambda _: None, **more
    )


def test_an_answer_shows_who_wrote_it_and_what_it_cost(
    asha: TestClient, me: User, db: Database
) -> None:
    where = ask(asha, "How does interest compound?")
    waiting = asha.get(where).text
    reply = Reply(text="**Interest** earns <b>interest</b>.", usage=Usage(input_tokens=321))
    answer(db, me, where, Fake(reply), Fake("no"))
    page = asha.get(where).text

    assert "data-open" in waiting and "data-open" not in page
    assert "<strong>Interest</strong> earns &lt;b&gt;interest&lt;/b&gt;." in page
    assert "openai/gpt-oss-120b" in page and "₹0" in page and "321" in page
    assert "unqualified" in page


def test_a_deep_question_goes_to_claude_and_pauses_in_plain_words(
    asha: TestClient, me: User, db: Database
) -> None:
    where = ask(asha, "Compare two ways to save.", deep="on")
    down = Fake(ProviderError("busy", "down"))
    answer(db, me, where, Fake("no"), down)
    page = asha.get(where).text

    assert "Waiting" in page and "Go on now" in page
    assert asha.post(f"{where}/resume", headers=ORIGIN).status_code == 303
    assert asha.post(f"{where}/cancel", headers=ORIGIN).status_code == 303


def test_a_stopped_run_does_not_show_a_half_written_answer(
    asha: TestClient, owner: psycopg.Connection
) -> None:
    where = ask(asha, "What is a bond?")
    owner.execute("UPDATE runs SET status = 'cancelled', partial = 'Half of'")

    assert "Half of" not in asha.get(where).text


def test_a_finished_run_can_be_repeated_from_its_record(
    asha: TestClient, me: User, db: Database
) -> None:
    where = ask(asha, "What is a bond?")
    answer(db, me, where, Fake("A loan."), Fake("no"))

    assert "came out the same" in asha.get(f"{where}?replay=1").text


@pytest.mark.parametrize("question", ["", "   ", "x" * 4001])
def test_an_empty_or_endless_question_is_refused(asha: TestClient, question: str) -> None:
    reply = asha.post("/ask", data={"question": question}, headers=ORIGIN)

    assert reply.status_code == 422


def test_models_page_shows_limits_exams_and_the_worker(
    asha: TestClient, me: User, db: Database
) -> None:
    before = asha.get("/models").text
    where = ask(asha, "What is a bond?")
    answer(db, me, where, Fake(Reply(text="A loan.", ms=61_000)), Fake("no"))
    page = asha.get("/models").text

    assert "Not running" in before
    assert "not examined" in page and "openai/gpt-oss-120b" in page
    assert "Slow" in page


def test_a_stopped_provider_and_its_reason_are_shown(
    asha: TestClient, me: User, db: Database
) -> None:
    where = ask(asha, "Should I buy Reliance?")
    answer(db, me, where, Fake("no"), Fake(ProviderError("billing", "paid credits are on")))

    assert "Stopped: Claude Opus: paid credits are on" in asha.get("/models").text
    assert "Go on now" in asha.get(where).text


def test_an_exam_and_a_cycle_are_started_once(asha: TestClient) -> None:
    first = asha.post("/exams", data={"task_class": "check"}, headers=ORIGIN)
    again = asha.post("/exams", data={"task_class": "explain"}, headers=ORIGIN)
    cycle_ = asha.post("/improve", headers=ORIGIN)

    assert first.status_code == cycle_.status_code == 303
    assert again.headers["location"] == first.headers["location"]
    assert asha.post("/exams", data={"task_class": "x"}, headers=ORIGIN).status_code == 422


def test_a_change_is_shown_word_for_word_and_can_be_undone(
    asha: TestClient, ravi: TestClient, me: User, db: Database
) -> None:
    where = asha.post("/improve", headers=ORIGIN).headers["location"]
    answer(db, me, where, Fake(solver), Fake(improver), work=cycle.work)
    page = asha.get("/improve").text
    undo = page.split('action="/changes/', 1)[1].split('"', 1)[0]

    assert "Read each notice twice" in page and "Fill one form for each" in page
    assert "Order wins: " in page and "extract.orders" not in page and "(s)" not in page
    assert asha.get(where).status_code == 200
    assert ravi.post(f"/changes/{undo}", headers=ORIGIN).status_code == 409
    assert asha.post(f"/changes/{undo}", headers=ORIGIN).status_code == 303
    assert "undone" in asha.get("/improve").text


def test_nobody_else_can_see_or_steer_a_run(
    asha: TestClient, ravi: TestClient, me: User, db: Database
) -> None:
    where = ask(asha, SECRET)
    answer(db, me, where, Fake("ok"), Fake("no"))

    for path in ("/ask", "/models", "/improve", "/api/runs", "/activity"):
        assert SECRET not in ravi.get(path).text, path
    assert ravi.get(where).status_code == 404
    assert ravi.get(f"/api{where}").status_code == 404
    assert ravi.post(f"{where}/cancel", headers=ORIGIN).status_code == 409


def test_the_api_offers_the_same_as_the_pages(asha: TestClient, me: User, db: Database) -> None:
    made = asha.post(
        "/api/runs", json={"question": "What is a bond?", "plain": True}, headers=ORIGIN
    )
    run_id = made.json()["id"]
    answer(db, me, f"/runs/{run_id}", Fake("A loan."), Fake("no"))
    run = asha.get(f"/api/runs/{run_id}").json()

    assert made.status_code == 201
    assert run["status"] == "done" and run["result"]["payload"]["text"] == "A loan."
    assert asha.get("/api/runs").json()["runs"][0]["id"] == run_id
    assert asha.post(f"/api/runs/{run_id}/cancel", headers=ORIGIN).status_code == 409
    assert {c["name"] for c in asha.get("/api/models").json()["classes"]} >= {"explain", "critical"}
    assert asha.get("/api/improve").json() == {"changes": [], "lessons": []}


def test_everything_asks_for_a_sign_in(client: TestClient, settings: Settings) -> None:
    for path in ("/ask", "/models", "/improve", "/runs/00000000-0000-0000-0000-000000000000"):
        assert client.get(path).headers["location"] == "/sign-in"
        assert client.get(f"/api{path}").status_code in (401, 404, 405)


def test_a_refused_service_is_not_called_done(asha: TestClient, me: User, db: Database) -> None:
    from .service_help import run_capability

    wrong = {"account": 500000, "entry": 1500, "stop": 1575}
    run = run_capability(db, me, "risk.position_size", wrong)
    page = asha.get(f"/runs/{run['id']}").text

    assert "<strong>No answer</strong>" in page and "<strong>Done</strong>" not in page
    assert "<title>No answer: Position size" in page and "must be below" in page
    assert "<td>No answer</td>" in asha.get("/ask").text
    [listed] = asha.get("/api/runs").json()["runs"]
    assert listed["state"] == asha.get(f"/api/runs/{run['id']}").json()["state"] == "No answer"


def test_a_doubt_is_answered_on_the_page_of_the_run(
    asha: TestClient, me: User, db: Database
) -> None:
    from .fake_data import FakeData
    from .service_help import go_on, run_capability

    given = {"symbol": "INFY", "statement": "Base", "planned_entry": 1160, "stop": 1120}
    made = run_capability(db, me, "journal.new_idea", given, data=FakeData())
    deal = {"quantity": 6, "price": 11600, "day": "2026-01-05"}
    given = {"idea": made["result"]["payload"]["data"]["id"], "deal": deal}
    run = run_capability(db, me, "journal.entry", given, data=FakeData())
    where = f"/runs/{run['id']}"
    page = asha.get(where).text
    assert "from your planned entry" in page and "Go on now" not in page

    link = page.split('action="/approvals/')[1].split('"')[0]
    sent = {"answer": "yes", "back": where}
    assert asha.post(f"/approvals/{link}", data={**sent, "back": "//evil.example"},
                     headers=ORIGIN).status_code == 422  # fmt: skip
    reply = asha.post(f"/approvals/{link}", data=sent, headers=ORIGIN)
    assert reply.headers["location"] == where
    assert go_on(db, me, run["id"], data=FakeData())["state"] == "Done"

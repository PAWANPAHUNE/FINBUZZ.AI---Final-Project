"""A second press, a page loaded again or a second tab: nothing happens twice in silence."""

from __future__ import annotations

import pytest

from finbuzz.harness import runs
from finbuzz.web import workflows
from finbuzz.workflows.spec import Workflow

from .conftest import HOME, signed_in
from .form_help import Form
from .service_help import decide, go_on, run_capability
from .test_pages_work import me  # noqa: F401
from .test_rvb_kept import _bought, _held, market  # noqa: F401

ORIGIN = {"Origin": HOME}
SALE = {"quantity": 20, "price": 1190, "day": "2026-01-14", "charges": 10}


@pytest.fixture
def bought(db, founder, market):  # noqa: F811
    """An idea with one saved purchase of 60 shares."""
    one, deal = _bought(db, founder, market)
    send(db, founder, market, one, deal)
    return one, deal


def send(db, user, market, one, deal, name="journal.entry"):  # noqa: F811
    return run_capability(db, user, name, {"idea": one, "deal": deal}, data=market)


def question(owner) -> str:
    return owner.execute("SELECT says FROM approvals ORDER BY asked_at DESC LIMIT 1").fetchone()[0]


@pytest.mark.parametrize(("yes", "held"), [(True, 120), (False, 60)])
def test_the_same_purchase_is_saved_twice_only_after_a_yes(
    db, founder, market, bought, settings, owner, yes, held  # noqa: F811
):  # fmt: skip
    one, deal = bought
    run = send(db, founder, market, one, deal)
    assert run["status"] == "paused"
    asked = question(owner)
    assert "The same purchase, 60 shares at ₹1,160, was saved a minute ago." in asked
    assert "A yes counts it as a second purchase. Save it all the same?" in asked
    decide(settings, db, founder, run, yes)
    go_on(db, founder, run["id"], data=market)
    assert _held(db, founder, one) == held


@pytest.mark.parametrize(
    "change", [{"quantity": 61}, {"price": 1161}, {"day": "2026-01-06", "price": 1170}]
)
def test_another_purchase_is_not_asked_about(db, founder, market, bought, change):  # noqa: F811
    one, deal = bought
    assert send(db, founder, market, one, deal | change)["status"] == "done"


def test_after_ten_minutes_the_same_purchase_is_a_new_one(
    db, founder, market, bought, owner  # noqa: F811
):  # fmt: skip
    one, deal = bought
    owner.execute("UPDATE thesis_events SET saved_at = saved_at - interval '11 minutes'")
    assert send(db, founder, market, one, deal)["status"] == "done"
    assert _held(db, founder, one) == 120


def test_the_same_purchase_under_another_idea_is_asked_about(
    db, founder, market, bought, owner  # noqa: F811
):  # fmt: skip
    _, deal = bought
    given = {"symbol": "INFY", "statement": "Another reason", "planned_entry": 1160, "stop": 1100}
    other = run_capability(db, founder, "journal.new_idea", given, data=market)
    other = other["result"]["payload"]["data"]["id"]
    assert send(db, founder, market, other, deal)["status"] == "paused"


def test_a_sale_and_a_short_sale_are_named_as_what_they_are(
    db, founder, market, bought, owner  # noqa: F811
):  # fmt: skip
    one, _ = bought
    for _ in range(2):
        run = send(db, founder, market, one, SALE, "journal.exit")
    assert run["status"] == "paused" and "The same sale, 20 shares" in question(owner)
    given = {"symbol": "INFY", "statement": "Falls", "short": True, "stop": 1250}
    short = run_capability(db, founder, "journal.new_idea", given, data=market)
    short = short["result"]["payload"]["data"]["id"]
    deal = {"quantity": 5, "price": 1200, "day": "2026-01-09"}
    for _ in range(2):
        run = send(db, founder, market, short, deal)
    assert run["status"] == "paused" and "The same sale, 5 shares" in question(owner)


def test_the_same_form_is_asked_about_also_after_an_hour(
    asha, me, db, market, owner  # noqa: F811
):  # fmt: skip
    one, deal = _bought(db, me, market)
    form = Form(asha.get("/capabilities/journal.entry").text)
    sent = {f"deal.{k}": str(v) for k, v in deal.items()}
    for wanted in ("done", "paused"):
        assert form.send(asha, sent, idea=one).status_code == 303
        [last] = owner.execute("SELECT id FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()
        run = go_on(db, me, last, data=market)
        assert run["status"] == wanted, run["reason"]
        owner.execute("UPDATE runs SET created_at = created_at - interval '1 hour'")
        owner.execute("UPDATE thesis_events SET saved_at = saved_at - interval '1 hour'")
    assert "from the same form" in question(owner)


# Forms


def _count(owner) -> int:
    return owner.execute("SELECT count(*) FROM runs").fetchone()[0]


@pytest.mark.parametrize(
    ("page", "typed"),
    [
        ("/ask", {"question": "What is a stop?", "plain": "on"}),
        ("/ask", {"question": "What is a stop?"}),
        ("/gym", {"task": "What is a stop?"}),
    ],
)
def test_a_second_press_leads_to_the_first_run(asha, owner, page, typed):
    before = asha.get(page).text
    key = before.split('name="_key" value="')[1].split('"')[0]
    typed = typed | {"_key": key}
    first, second = (asha.post(page, data=typed, headers=ORIGIN) for _ in range(2))
    assert first.status_code == second.status_code == 303 and _count(owner) == 1
    assert second.headers["location"] == first.headers["location"] + "?twice=1"
    assert "came twice in a row" in asha.get(second.headers["location"]).text
    assert "came twice in a row" not in asha.get(first.headers["location"]).text
    assert key not in asha.get(page).text


def test_other_values_an_older_press_and_a_failed_run_start_anew(asha, owner):
    form = Form(asha.get("/capabilities/risk.set_limits").text)
    form.send(asha, account="500000")
    form.send(asha, account="600000")
    assert _count(owner) == 2
    owner.execute("UPDATE runs SET status = 'failed'")
    form.send(asha, account="600000")
    assert _count(owner) == 3
    owner.execute("UPDATE runs SET created_at = created_at - interval '2 minutes'")
    form.send(asha, account="600000")
    assert _count(owner) == 4


def test_a_file_sent_twice_is_kept_once(asha, owner):
    def add(password: str = "") -> None:
        sent = {"file": ("made-up.csv", b"Symbol,Quantity\nINFY,1\n")}
        form = {"password": password}
        assert asha.post("/files", files=sent, data=form, headers=ORIGIN).status_code == 303

    add()
    add()
    assert owner.execute("SELECT count(*) FROM files").fetchone() == (1,)
    add("the right one this time")
    assert owner.execute("SELECT count(*) FROM files").fetchone() == (2,)


# Programs


def test_a_program_may_safely_repeat_a_request(asha, client, settings, owner):
    where = "/api/capabilities/risk.set_limits/runs"

    def sent(browser, account: int = 500000, key: str = "order 1"):
        head = ORIGIN | {"Idempotency-Key": key}
        return browser.post(where, json={"given": {"account": account}}, headers=head)

    first, second = sent(asha), sent(asha)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == {"id": first.json()["id"], "again": True} and _count(owner) == 1
    other = sent(asha, 600000)
    assert other.status_code == 409 and "other values" in other.json()["detail"]
    assert sent(asha, 600000, "order 2").status_code == 201
    assert sent(signed_in(client, settings, "ravi@example.com")).status_code == 201
    assert sent(asha, key="x" * 201).status_code == 422
    owner.execute("UPDATE runs SET created_at = created_at - interval '25 hours'")
    assert sent(asha).status_code == 201


@pytest.mark.parametrize(
    ("where", "sent"),
    [
        ("/api/runs", {"question": "What is a stop?", "plain": True}),
        ("/api/runs", {"question": "What is a stop?"}),
        ("/api/gym", {"task": "What is a stop?"}),
        ("/api/workflows/one/runs", {"given": {}}),
        ("/api/forms/risk.set_limits", {"sent": {"account": "5,00,000"}}),
        ("/api/tour/market/try", None),
        ("/api/gym/missions/share-dossier/runs", {"values": {"share": "INFY"}}),
    ],
)
def test_every_request_that_starts_a_run_takes_a_key(asha, owner, monkeypatch, where, sent):
    step = {"id": "a", "uses": "data.archive"}
    one = Workflow(id="one", title="One", does="One step", steps=[step])
    monkeypatch.setattr(workflows, "ready", lambda: {"one": one})
    head = ORIGIN | {"Idempotency-Key": "k"}
    first, second = (asha.post(where, json=sent, headers=head) for _ in range(2))
    assert first.status_code == 201, first.text
    assert second.status_code == 200 and second.json()["id"] == first.json()["id"]
    assert _count(owner) == 1


def test_every_route_that_starts_a_run_takes_a_key(asha):
    """A new address that starts something has to stand in the list above."""
    from finbuzz.web import once

    starts = {
        "/api/runs", "/api/gym", "/api/workflows/{workflow_id}/runs", "/api/forms/{capability_id}",
        "/api/capabilities/{capability_id}/runs", "/api/tour/{key}/try",
        "/api/gym/missions/{mission_id}/runs",
    }  # fmt: skip
    keyed, made = set(), set()
    for route in _routes(asha.app):
        if "POST" in route.methods and route.path.startswith("/api/"):
            if route.status_code == 201 and route.path != "/api/files":
                made.add(route.path)
            if any(d.call is once._of_request for d in route.dependant.dependencies):
                keyed.add(route.path)
    assert keyed == made == starts


def _routes(app) -> list:
    held = [r for one in app.routes for r in getattr(one, "original_router", app).routes]
    return [r for r in held if hasattr(r, "dependant")]


def test_another_question_with_the_same_key_is_refused(asha, owner):
    head = ORIGIN | {"Idempotency-Key": "k"}
    first, second = (
        asha.post("/api/runs", json={"question": q}, headers=head)
        for q in ("What is a stop?", "What is a target?")
    )
    assert (first.status_code, second.status_code) == (201, 409) and _count(owner) == 1


def test_a_key_is_not_kept_as_it_was_sent(db, founder, owner):
    once = runs.Once("my own secret words")
    runs.ask(db, founder, "What is a stop?", once=once)
    assert "secret" not in str(owner.execute("SELECT * FROM runs").fetchall())
    [[made]] = owner.execute("SELECT id FROM runs").fetchall()
    assert "once" not in runs.read(db, founder, made)

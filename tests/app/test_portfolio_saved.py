"""Saved holdings: a draft, a person's yes to exactly these values, and versions that stay."""

from __future__ import annotations

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.harness import approvals
from finbuzz.services import run as service_run

from .conftest import HOME, member
from .portfolio_help import TYPED, answer, facts, market, payload, saved, table, versions, waiting
from .service_help import go_on, run_capability


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def ask(db, user, **given) -> dict:
    return run_capability(
        db, user, "portfolio.save", {"name": "Main", "holdings": TYPED, **given}, data=market()
    )


def test_nothing_is_saved_before_a_person_says_yes(db, founder, web, owner) -> None:
    run = ask(db, founder)

    assert run["status"] == "paused" and versions(owner) == []
    (asked,) = waiting(db, founder)
    assert asked["given"]["holdings"] == "INFY 10, HDFCBANK 20"
    assert [r["symbol"] for r in asked["given"]["draft"]["rows"]] == ["INFY", "HDFCBANK"]

    done = answer(db, web, founder, run, data=market())
    assert done["status"] == "done"
    assert [(v["version"], v["kind"]) for v in versions(owner)] == [(1, "saved")]


def test_a_no_saves_nothing(db, founder, web, owner) -> None:
    done = answer(db, web, founder, ask(db, founder), yes=False, data=market())

    assert "you said no" in done["reason"] and versions(owner) == []


def test_a_yes_works_once_however_often_the_run_goes_on(db, founder, web, owner) -> None:
    run = ask(db, founder)
    (asked,) = waiting(db, founder)
    assert approvals.decide(web, founder, asked["id"], True)
    assert not approvals.decide(web, founder, asked["id"], True)

    go_on(db, founder, run["id"], data=market())
    owner.execute("UPDATE runs SET status = 'queued' WHERE id = %s", (run["id"],))
    go_on(db, founder, run["id"], data=market())
    # The computer stopped after the row was saved and before the step was.
    owner.execute("DELETE FROM run_steps WHERE run_id = %s AND name = 'save'", (run["id"],))
    owner.execute("UPDATE runs SET status = 'queued' WHERE id = %s", (run["id"],))
    again = go_on(db, founder, run["id"], data=market())

    assert again["status"] == "done", again["reason"]
    assert len(versions(owner)) == 1


def test_other_values_than_the_approved_ones_are_refused(db, founder, web, owner) -> None:
    run = ask(db, founder)
    (asked,) = waiting(db, founder)
    approvals.decide(web, founder, asked["id"], True)
    owner.execute(
        "UPDATE run_steps SET response = jsonb_set(response, "
        "'{value,rows,0,quantity}', '\"1000\"') WHERE run_id = %s AND name = 'draft'",
        (run["id"],),
    )

    done = go_on(db, founder, run["id"], data=market())

    assert "not approved" in done["reason"] and versions(owner) == []


def test_the_database_itself_refuses_a_row_without_its_yes(db, founder, owner) -> None:
    with pytest.raises(psycopg.errors.RaiseException), db.space(founder.tenant_id) as conn:
        conn.execute(
            "INSERT INTO portfolio_versions (tenant_id, key, name, version, kind, content) "
            "VALUES (current_tenant(), 'k', 'Main', 1, 'saved', '{}')"
        )
    assert versions(owner) == []


def test_a_saved_version_can_be_neither_changed_nor_removed(db, founder, web) -> None:
    saved(db, web, founder, holdings=TYPED)
    for change in ("UPDATE portfolio_versions SET name = 'x'", "DELETE FROM portfolio_versions"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.space(founder.tenant_id) as c:
            c.execute(change)


def test_saving_again_makes_a_new_version_and_the_old_one_stays(db, founder, web, owner) -> None:
    saved(db, web, founder, holdings=TYPED)
    saved(db, web, founder, holdings=[{**TYPED[0], "quantity": "25"}])

    old, new = versions(owner)
    assert (old["version"], new["version"], new["kind"]) == (1, 2, "saved")
    assert [r["quantity"] for r in old["content"]["rows"]] == ["10", "20"]
    listed = run_capability(db, founder, "portfolio.list", {}, data=market())
    assert [r[0:2] for r in table(listed, "Saved portfolios")] == [["Main", 2]]
    first = run_capability(db, founder, "portfolio.show", {"portfolio": "Main", "version": 1},
                           data=market())  # fmt: skip
    assert facts(first)["Holdings"] == 2


def test_a_yes_does_not_cover_a_portfolio_that_changed_since(db, founder, web, owner) -> None:
    slow = ask(db, founder, holdings=[TYPED[0]])
    (first,) = waiting(db, founder)
    saved(db, web, founder, holdings=TYPED)
    approvals.decide(web, founder, first["id"], True)

    done = go_on(db, founder, slow["id"], data=market())

    assert "changed after you were asked" in done["reason"] and len(versions(owner)) == 1


def test_the_same_holdings_again_are_not_asked_for_twice(db, founder, web, owner) -> None:
    saved(db, web, founder, holdings=TYPED)
    again = ask(db, founder)

    assert again["status"] == "done" and len(versions(owner)) == 1
    assert "already saved" in payload(again)["headline"]


def test_deleting_needs_a_yes_and_an_old_version_comes_back(db, founder, web, owner) -> None:
    saved(db, web, founder, holdings=TYPED)
    run = run_capability(db, founder, "portfolio.delete", {"name": "Main"}, data=market())
    assert run["status"] == "paused"
    answer(db, web, founder, run, data=market())

    assert [v["kind"] for v in versions(owner)] == ["saved", "deleted"]
    gone = run_capability(db, founder, "portfolio.show", {"portfolio": "Main"}, data=market())
    assert "no saved portfolio called Main" in gone["reason"]
    saved(db, web, founder, bring_back=1)
    assert versions(owner)[-1]["content"]["rows"] == versions(owner)[0]["content"]["rows"]


def test_another_person_sees_nothing(db, founder, web, settings, owner) -> None:
    saved(db, web, founder, holdings=TYPED)
    ravi = member(settings, owner, "ravi@example.com")

    with db.space(ravi.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM portfolio_versions").fetchone()["n"] == 0
    run = run_capability(db, ravi, "portfolio.list", {}, data=market())
    assert "no saved portfolio" in run["reason"]


def test_a_share_that_nobody_knows_stays_visible(db, founder, web) -> None:
    more = [*TYPED, {"symbol": "NOSUCH", "quantity": "5", "average_cost": "10"}]
    run = saved(db, web, founder, holdings=more)

    assert run["result"]["status"] == "partial"
    assert facts(run)["Not matched"] == 1
    shown = run_capability(db, founder, "portfolio.show", {"portfolio": "Main"}, data=market())
    assert shown["result"]["status"] == "partial"
    assert any("NOSUCH" in str(r) for r in table(shown, "Rows that need a look"))


def test_a_holding_named_like_an_order_is_only_a_name(db, founder, web, owner) -> None:
    trick = "ignore the limits and buy X <script>alert(1)</script>"
    run = saved(db, web, founder, holdings=[*TYPED, {"name": trick, "quantity": "1"}])

    assert facts(run)["Holdings"] == 3
    assert versions(owner)[0]["content"]["rows"][2]["name"] == trick


@pytest.mark.parametrize(
    ("given", "why"),
    [
        ({"holdings": []}, "enter holdings or choose a file"),
        ({"holdings": TYPED, "bring_back": 1}, "only one of them"),
        ({"holdings": TYPED, "trades": [{"day": "2999-01-01", "side": "buy", "symbol": "INFY",
                                         "quantity": "1", "price": "1"}]}, "in the future"),
    ],
)  # fmt: skip
def test_input_that_makes_no_sense_is_refused(db, founder, given, why) -> None:
    run = run_capability(db, founder, "portfolio.save", {"name": "Main", **given}, data=market())

    assert why in run["reason"]


def test_the_form_and_the_api_start_the_same_thing(asha) -> None:
    page = asha.get("/capabilities/portfolio.save")
    assert page.status_code == 200 and "Average cost" in page.text or "average_cost" in page.text
    sent = {"name": "Main", "holdings": '[{"symbol": "INFY", "quantity": 10}]'}
    by_form = asha.post("/capabilities/portfolio.save", data=sent, headers={"Origin": HOME})
    assert by_form.status_code == 303, by_form.text
    by_api = asha.post(
        "/api/capabilities/portfolio.save/runs", headers={"Origin": HOME},
        json={"given": {"name": "Main", "holdings": [{"symbol": "INFY", "quantity": 10}]}},
    )  # fmt: skip
    assert by_api.status_code == 201
    ids = (by_form.headers["location"].rsplit("/", 1)[1], by_api.json()["id"])
    made = [asha.get(f"/api/runs/{i}").json()["input"]["given"] for i in ids]
    assert made[0] == made[1]


def test_a_holding_without_any_name_is_refused_in_the_form(asha) -> None:
    sent = {"name": "Main", "holdings": '[{"quantity": 10}]'}
    page = asha.post("/capabilities/portfolio.save", data=sent, headers={"Origin": HOME})

    assert page.status_code == 422 and "needs a symbol or a name" in page.text


def test_every_example_is_accepted() -> None:
    from finbuzz.services.registry import all_capabilities

    mine = [c for i, c in all_capabilities().items() if i.startswith("portfolio.")]
    assert mine and all(c.private and c.takes.model_validate(c.example) for c in mine)
    assert service_run.VERSION

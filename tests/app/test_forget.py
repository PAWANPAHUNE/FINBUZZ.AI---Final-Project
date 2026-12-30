"""Deleting a run, and what goes with a file. Made-up holdings."""

from __future__ import annotations

from datetime import date, datetime
from uuid import uuid4

import psycopg
import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.harness import approvals, forget, runs
from finbuzz.quant import store as quant
from finbuzz.services import saving
from finbuzz.services.theses import store

from .fake_data import FakeData
from .service_help import decide, go_on, run_capability
from .test_quant_store import END, MANDATE, account, rules
from .test_rvb_kept import _browser, _where
from .test_sign_in import ORIGIN

boxed = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
CSV = (b"Holdings as on 05-01-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\n"
       b"INFY,INE009A01021,4321,1234.5\nTCS,INE467B01029,8765,2345.5\n")  # fmt: skip


@pytest.fixture
def market(monkeypatch) -> FakeData:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    data = FakeData(today=date(2026, 1, 16))
    for symbol, isin in (("INFY", "INE009A01021"), ("TCS", "INE467B01029")):
        data.share(symbol, start=date(2025, 12, 1), days=34, price=1400, name=symbol, isin=isin)
    return data


@pytest.fixture
def web(settings):
    """The web app's own sign-in to the database. The worker may delete nothing."""
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def do(db, founder, settings, market):
    files.use(settings.finbuzz_data_dir)

    def run(name: str, **given) -> dict:
        made = run_capability(db, founder, name, given, data=market)
        if made["status"] == "paused":
            decide(settings, db, founder, made)
            made = go_on(db, founder, made["id"], data=market)
        assert made["result"]["payload"], made["reason"]
        return made

    return run


def test_a_run_goes_with_every_step_and_nothing_else(do, db, founder, client, owner) -> None:
    browser = _browser(client, founder)
    made = do("journal.new_idea", symbol="INFY", statement="wombatidea to keep")
    other = do("journal.ideas")
    page = browser.get(f"/runs/{made['id']}").text
    assert "Delete this run" in page and "your journal" in page
    reply = browser.post(f"/runs/{made['id']}/delete", headers=ORIGIN)
    assert (reply.status_code, reply.headers["location"]) == (303, "/ask")
    assert browser.get(f"/runs/{made['id']}").status_code == 404
    assert owner.execute("SELECT count(*) FROM run_steps WHERE run_id = %s", (made["id"],)
                         ).fetchone() == (0,)  # fmt: skip
    assert runs.read(db, founder, other["id"])
    assert "theses" in " ".join(_where(owner, "wombatidea")), "the journal keeps it"
    said = [e["action"] for e in browser.get("/api/activity").json()["events"]]
    assert said[0] == "run.delete"
    assert browser.post(f"/runs/{made['id']}/delete", headers=ORIGIN).status_code == 404
    assert browser.delete(f"/api/runs/{other['id']}", headers=ORIGIN).status_code == 200


def test_nobody_else_and_no_program_deletes_a_run(do, db, founder, ravi, owner, web) -> None:
    made = do("journal.new_idea", symbol="INFY", statement="mine")
    assert ravi.post(f"/runs/{made['id']}/delete", headers=ORIGIN).status_code == 404
    with pytest.raises(psycopg.Error, match="permission|only a person"):
        forget.run(db, founder, made["id"])
    with pytest.raises(psycopg.Error, match="permission"), web.space(founder.tenant_id) as conn:
        conn.execute("DELETE FROM runs")
    assert runs.read(db, founder, made["id"])


def test_a_run_that_is_open_or_belongs_to_an_open_one_stays(db, founder, web, owner) -> None:
    first = runs.start_work(db, founder, "workflow", "x", "Outer", {})
    below = runs.start_work(db, founder, "service", "y", "Inner", {}, parent_id=first)
    with pytest.raises(forget.StillOpen):
        forget.run(web, founder, first)
    owner.execute("UPDATE runs SET status = 'done' WHERE id = %s", (below,))
    with pytest.raises(forget.StillOpen):
        forget.run(web, founder, below)
    owner.execute("UPDATE runs SET status = 'done'")
    assert forget.run(web, founder, first)
    assert runs.read(db, founder, below) is None, "it goes with the one above"


def test_an_exam_stays(db, founder, web, owner) -> None:
    exam = runs.start(db, founder, "exam", "Exam", {})
    owner.execute("UPDATE runs SET status = 'done'")
    assert not forget.run(web, founder, exam) and runs.read(db, founder, exam)


def test_the_yes_that_opened_the_switch_outlives_its_run(do, founder, web, owner) -> None:
    do("risk.stop_orders", reason="test")
    made = do("risk.allow_orders", reason="test")
    assert forget.run(web, founder, made["id"])
    assert owner.execute("SELECT stopped, approval_id FROM risk_switch ORDER BY version DESC "
                         "LIMIT 1").fetchone() == (False, None)  # fmt: skip


@boxed
def test_the_yes_of_a_strategy_outlives_its_run(db, founder, web, owner) -> None:
    run = runs.start_work(db, founder, "service", "x", "It asked", {})
    with db.space(founder.tenant_id) as conn:
        dips, held = quant.save_version(conn, "Dips", rules(), "you"), account(conn)
        about = {"account_id": str(held["id"]), "version_id": str(dips["id"]),
                 "ends_on": END.isoformat(), "most_order_value": 1000}  # fmt: skip
        asked = approvals.request(conn, founder.tenant_id, "practice.mandate", "May it?", about,
                                  run)  # fmt: skip
        other = approvals.request(conn, founder.tenant_id, "x", "And this?", {}, run)
    assert approvals.decide(web, founder, asked, True)
    with db.space(founder.tenant_id) as conn:
        approvals.use(conn, asked, "practice.mandate", about)
        conn.execute(MANDATE, (held["id"], dips["id"], asked, END, 1000))
        with pytest.raises(psycopg.Error), conn.transaction():
            conn.execute("UPDATE approvals SET run_id = NULL WHERE id = %s", (asked,))
    owner.execute("UPDATE runs SET status = 'done'")
    assert forget.run(web, founder, run)
    left = owner.execute("SELECT id, run_id, status FROM approvals").fetchall()
    assert left == [(asked, None, "used")], f"{other} goes with its run"
    assert owner.execute("SELECT approval_id FROM practice_mandates").fetchall() == [(asked,)]


def test_deleting_a_file_asks_about_its_runs_and_holdings(
    do, db, founder, client, owner, market
) -> None:
    browser = _browser(client, founder)
    file = files.save(db, founder, "made-up.csv", CSV)
    do("files.holdings", file=str(file.id))
    taken = do("journal.from_file", file=str(file.id))
    listed = do("journal.ideas")
    assert "4321" in str(listed["result"]), "what was read from the journal rests on the file too"
    note = do("memory.save", title="Rule", text="Never average down")
    infy = next(i["id"] for i in taken["result"]["payload"]["data"]["ideas"]
                if i["symbol"] == "INFY")  # fmt: skip
    do("journal.exit", idea=infy, deal={"quantity": 21, "price": 1500, "day": "2026-01-14"})

    page = browser.get(f"/files/{file.id}/delete").text
    assert "holding that came from it" in page.replace("\n", " "), page
    assert "1 of its holdings in your journal has sales" in page
    assert files.about(db, founder, file.id), "asking deletes nothing"

    ticks = {"runs": "on", "holdings": "on"}
    assert browser.post(f"/files/{file.id}/delete", data=ticks, headers=ORIGIN).status_code == 303
    assert files.about(db, founder, file.id) is None
    # The checksum of a migration can hold any four digits.
    left = [t for t in _where(owner, "8765") if t != "public.schema_migrations"]
    assert left == [], "of the untouched holding nothing is left"
    assert runs.read(db, founder, listed["id"]) is None
    assert runs.read(db, founder, note["id"]), "it has nothing to do with the file"
    with db.space(founder.tenant_id) as conn:
        assert [t["symbol"] for t in store.listing(conn, market="IN")] == ["INFY"]


@boxed
def test_without_ticks_only_the_file_goes(do, db, founder, client) -> None:
    browser = _browser(client, founder)
    file = files.save(db, founder, "made-up.csv", CSV)
    read = do("files.holdings", file=str(file.id))
    do("journal.from_file", file=str(file.id))
    asked = browser.get(f"/api/files/{file.id}/left").json()
    assert asked["holdings"] == 2 and asked["runs"] >= 1 and asked["portfolios"] == []
    reply = browser.delete(f"/api/files/{file.id}", headers=ORIGIN).json()
    assert reply["left"]["holdings"] == 2 and str(read["id"]) in reply["left"]["runs"]
    assert runs.read(db, founder, read["id"])


def test_a_file_with_an_open_run_goes_only_without_its_runs(db, founder, client, settings) -> None:
    files.use(settings.finbuzz_data_dir)
    browser = _browser(client, founder)
    file = files.save(db, founder, "made-up.csv", CSV)
    runs.start_work(db, founder, "service", "files.read", "Read", {"given": {"file": str(file.id)}})
    reply = browser.post(f"/files/{file.id}/delete", data={"runs": "on"}, headers=ORIGIN)
    assert reply.status_code == 409 and "Stop it first" in reply.text
    assert files.about(db, founder, file.id), "all of it or nothing"
    assert browser.post(f"/files/{file.id}/delete", headers=ORIGIN).status_code == 303


def test_a_stranger_sees_and_deletes_nothing(db, founder, ravi, settings) -> None:
    files.use(settings.finbuzz_data_dir)
    file = files.save(db, founder, "secretname.csv", CSV)
    for reply in (ravi.get(f"/files/{file.id}/delete"), ravi.get(f"/api/files/{file.id}/left"),
                  ravi.put(f"/api/files/{file.id}/privacy", json={"wanted": "model"},
                           headers=ORIGIN),
                  ravi.post(f"/files/{file.id}/delete", data={"runs": "on"}, headers=ORIGIN),
                  ravi.delete(f"/api/files/{file.id}?runs=true", headers=ORIGIN),
                  ravi.get(f"/files/{uuid4()}/delete")):  # fmt: skip
        assert reply.status_code == 404 and "secretname" not in reply.text

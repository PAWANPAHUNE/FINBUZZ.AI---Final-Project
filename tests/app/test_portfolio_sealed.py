"""Saved holdings and drafts are encrypted in the database, as uploaded files are."""

from __future__ import annotations

import json
import random
from contextlib import suppress

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.core.secrets import redact_all
from finbuzz.files import store as files
from finbuzz.harness import approvals

from .portfolio_help import Stopped as PowerCut
from .portfolio_help import (
    answer,
    flow,
    flow_on,
    market,
    payload,
    saved,
    stop_at,
    versions,
    waiting,
)
from .service_help import go_on, run_capability

SECRET = "Zebra Made-up Textiles"
HELD = [{"symbol": "INFY", "quantity": 12345}, {"name": SECRET, "quantity": 7}]


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _raw(owner) -> str:
    rows = owner.execute("SELECT content::text FROM portfolio_versions").fetchall()
    return "\n".join(r[0] for r in rows)


def _asked(owner) -> str:
    return "\n".join(r[0] for r in owner.execute("SELECT given::text FROM approvals").fetchall())


def test_the_database_holds_no_readable_holding(db, web, founder, owner) -> None:
    saved(db, web, founder, holdings=HELD, limits=[{"what": "one_holding", "most": 33}])
    for text in (_raw(owner), _asked(owner)):
        assert "sealed" in text
        assert not [w for w in (SECRET, "INFY", "12345") if w in text]
    # What a person reads is the same as before.
    run = run_capability(db, founder, "portfolio.show", {"portfolio": "Main"}, data=market())
    assert SECRET in json.dumps(payload(run)["tables"])
    assert versions(owner)[0]["content"]["rows"][0]["symbol"] == "INFY"


def test_the_question_shows_what_is_approved(db, web, founder, owner) -> None:
    run = run_capability(db, founder, "portfolio.save", {"name": "Main", "holdings": HELD},
                         data=market())  # fmt: skip
    (asked,) = waiting(db, founder)
    assert [r["quantity"] for r in asked["given"]["draft"]["rows"]] == ["12345", "7"]
    assert "tenant_id" not in asked
    assert SECRET not in _asked(owner)
    assert answer(db, web, founder, run, data=market())["status"] == "done"
    assert versions(owner)[0]["content"] == asked["given"]["draft"]


def test_the_database_refuses_a_version_that_anybody_could_read(owner, founder) -> None:
    owner.execute("ALTER TABLE portfolio_versions DISABLE TRIGGER USER")
    try:
        with pytest.raises(psycopg.errors.CheckViolation):
            owner.execute(
                "INSERT INTO portfolio_versions (tenant_id, key, name, version, kind, content) "
                "VALUES (%s, 'k', 'Main', 1, 'saved', '{\"rows\": []}')", (founder.tenant_id,)
            )  # fmt: skip
    finally:
        owner.execute("ALTER TABLE portfolio_versions ENABLE TRIGGER USER")


def test_a_sealed_portfolio_cannot_be_moved_to_another_name(db, web, founder, owner) -> None:
    saved(db, web, founder, holdings=HELD)
    saved(db, web, founder, "Other", holdings=[{"symbol": "ITC", "quantity": 1}])
    owner.execute(
        "UPDATE portfolio_versions SET content = (SELECT content FROM portfolio_versions "
        "WHERE name = 'Main') WHERE name = 'Other'"
    )
    run = run_capability(db, founder, "portfolio.show", {"portfolio": "Other"}, data=market())
    assert run["result"]["payload"] is None and "cannot be opened" in run["reason"]


def test_a_missing_key_is_said_in_plain_words(db, web, founder, tmp_path, settings) -> None:
    saved(db, web, founder, holdings=HELD)
    files.use(tmp_path)
    try:
        run = run_capability(db, founder, "portfolio.show", {"portfolio": "Main"}, data=market())
        assert files.KEY_FILE in run["reason"] and "backup" in run["reason"]
    finally:
        files.use(settings.finbuzz_data_dir)


def test_a_workflow_seals_its_draft_too(db, web, founder, owner) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 12345}],
          limits=[{"what": "one_holding", "most": 90}], cash=100)  # fmt: skip
    run = flow(db, founder, "portfolio-build", {
        "shares": ["ITC"], "limits": [{"what": "one_holding", "most": 60}]
    })  # fmt: skip
    assert run["status"] == "paused", run["reason"]
    (asked,) = waiting(db, founder)
    assert asked["given"]["draft"]["rows"]
    assert '"rows"' not in _asked(owner)
    approvals.decide(web, founder, asked["id"], True)
    done = flow_on(db, founder, run["id"])
    assert done["status"] == "done", done["reason"]
    assert versions(owner)[-1]["content"] == asked["given"]["draft"]


@pytest.mark.parametrize("number", range(1, 7))
@pytest.mark.parametrize("before", [True, False])
def test_a_stop_at_any_step_saves_the_same_sealed_rows_once(
    db, web, founder, owner, monkeypatch, number, before
) -> None:  # fmt: skip
    given = {"name": "Main", "holdings": HELD}
    with monkeypatch.context() as cut:
        stop_at(cut, number, before=before)
        with suppress(PowerCut):
            run_capability(db, founder, "portfolio.save", given, data=market())
    run_id = owner.execute("SELECT id FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()[0]
    owner.execute("UPDATE runs SET status = 'queued' WHERE id = %s AND status = 'running'",
                  (run_id,))  # fmt: skip
    run = go_on(db, founder, run_id, data=market())
    if run["status"] == "paused":
        run = answer(db, web, founder, run, data=market())
    assert run["status"] == "done", run["reason"]
    assert [v["version"] for v in versions(owner)] == [1]


def test_sealed_text_never_looks_like_a_key_that_is_removed(settings, founder) -> None:
    files.use(settings.finbuzz_data_dir)
    text = "".join(random.choices("abcdefgh", k=200_000))
    held = files.seal(founder.tenant_id, "x", {"text": text})
    assert redact_all(held) == held
    assert files.unseal(founder.tenant_id, held, "x") == {"text": text}
    for wrong in ({**held, "place": "y"}, {**held, "sealed": held["sealed"][:-8]}):
        with pytest.raises(files.Locked):
            files.unseal(founder.tenant_id, wrong, wrong["place"])
    assert files.opened(founder.tenant_id, {"a": [held, 1]}) == {"a": [{"text": text}, 1]}


def test_rows_that_were_swapped_after_the_yes_are_refused(db, web, founder, owner) -> None:
    run = run_capability(db, founder, "portfolio.save", {"name": "Main", "holdings": HELD},
                         data=market())  # fmt: skip
    approvals.decide(web, founder, waiting(db, founder)[0]["id"], True)
    draft = owner.execute("SELECT response -> 'value' FROM run_steps WHERE run_id = %s AND "
                          "name = 'draft'", (run["id"],)).fetchone()[0]  # fmt: skip
    draft["rows"][0]["quantity"] = "99999"
    other = files.seal(founder.tenant_id, "portfolio:Main", draft)
    for name, value in (("draft", draft), ("sealed", other)):
        owner.execute(
            "UPDATE run_steps SET response = jsonb_set(response, '{value}', %s) "
            "WHERE run_id = %s AND name = %s", (json.dumps(value), run["id"], name),
        )  # fmt: skip
    done = go_on(db, founder, run["id"], data=market())
    assert "not approved" in done["reason"] and versions(owner) == []


def test_the_page_of_the_question_opens_what_is_sealed(asha, settings, owner, db) -> None:
    row = owner.execute("SELECT id, tenant_id FROM auth.users WHERE email = 'asha@example.com'")
    user_id, tenant_id = row.fetchone()
    me = User(user_id, tenant_id, "asha@example.com", "founder")
    run_capability(db, me, "portfolio.save", {"name": "Main", "holdings": HELD}, data=market())
    page = asha.get("/approvals").text
    assert "INFY 12345" in page and SECRET in page
    assert "<dt>place<" not in page and str(tenant_id) not in page
    assert "sealed" not in json.dumps(asha.get("/api/approvals").json())

"""Review: what a person entered is never lost, doubled or changed; and what is deleted is gone."""

from __future__ import annotations

import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path

import psycopg
import pytest

from finbuzz.core.cluster import _program
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.services import saving
from finbuzz.services.risk import limits
from finbuzz.services.theses import store

from .conftest import HOME
from .fake_data import FakeData
from .form_help import Form
from .service_help import run_capability

ORIGIN = {"Origin": HOME}
MONDAY = date(2026, 1, 5)


@pytest.fixture
def market(monkeypatch) -> FakeData:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    fake = FakeData(today=date(2026, 1, 16))
    fake.share("INFY", start=MONDAY, closes=[1160, 1170, 1180, 1190, 1200, 1195, 1190, 1185, 1190])
    return fake


def _bought(db, founder, market, quantity=60):
    made = run_capability(
        db,
        founder,
        "journal.new_idea",
        {"symbol": "INFY", "statement": "Base", "planned_entry": 1160, "stop": 1120},
        data=market,
    )
    one = made["result"]["payload"]["data"]["id"]
    deal = {"quantity": quantity, "price": 1160, "day": str(MONDAY), "charges": 50}
    return one, deal


def _held(db, founder, one):
    with db.space(founder.tenant_id) as conn:
        return store.get(conn, one)["quantity"]


def test_the_same_purchase_sent_twice_is_not_counted_twice_in_silence(db, founder, market):
    """A double click, a reload of the page, or two tabs."""
    one, deal = _bought(db, founder, market)
    first = run_capability(db, founder, "journal.entry", {"idea": one, "deal": deal}, data=market)
    second = run_capability(db, founder, "journal.entry", {"idea": one, "deal": deal}, data=market)
    print(second["status"], second["reason"], (second["result"] or {}).get("payload", {}))
    assert first["status"] == "done"
    asked = second["status"] == "paused"
    assert asked or _held(db, founder, one) == 60, f"holds {_held(db, founder, one)} shares"


def test_the_same_sale_sent_twice_is_not_counted_twice_in_silence(db, founder, market):
    one, deal = _bought(db, founder, market)
    run_capability(db, founder, "journal.entry", {"idea": one, "deal": deal}, data=market)
    sale = {"quantity": 20, "price": 1190, "day": "2026-01-14", "charges": 10}
    for _ in range(2):
        last = run_capability(db, founder, "journal.exit", {"idea": one, "deal": sale}, data=market)
    assert last["status"] == "paused" or _held(db, founder, one) == 40, _held(db, founder, one)


def test_a_button_pressed_twice_starts_one_run(asha, owner):
    page = asha.get("/capabilities/risk.set_limits")
    form = Form(page.text)
    for _ in range(2):
        form.send(asha, account="500000")
    [n] = owner.execute("SELECT count(*) FROM runs WHERE ref = 'risk.set_limits'").fetchone()
    assert n == 1, f"{n} runs"


def test_a_page_opened_earlier_does_not_take_back_a_tighter_limit_in_silence(
    client, settings, db, founder, market, owner
):
    """Tab 2 was open before tab 1 saved a tighter daily limit. Tab 2 changes another box."""
    browser = _browser(client, founder)
    run_capability(
        db, founder, "risk.set_limits", {"account": 500000, "daily_loss": 3}, data=market
    )
    old_tab = Form(browser.get("/capabilities/risk.set_limits").text)
    run_capability(
        db, founder, "risk.set_limits", {"account": 500000, "daily_loss": 1}, data=market
    )

    reply = old_tab.send(browser, losing_streak="4")

    assert reply.status_code in (303, 422)
    given = owner.execute(
        "SELECT input -> 'given' FROM runs WHERE ref = 'risk.set_limits' "
        "ORDER BY created_at DESC LIMIT 1"
    ).fetchone()[0]
    print("sent by the old tab:", given)
    if reply.status_code == 422:
        return
    last = run_capability(db, founder, "risk.set_limits", given, data=market)
    with db.space(founder.tenant_id) as conn:
        now = limits.newest(conn, "IN")
    payload = (last["result"] or {}).get("payload") or {}
    text = " ".join([payload.get("headline", ""), *payload.get("notes", [])]).lower()
    with db.space(founder.tenant_id) as conn:
        now = limits.newest(conn, "IN")
    print("answer:", last["status"], text)
    said = last["status"] == "paused" or any(
        w in text for w in ("looser", "loosen", "from 1", "was 1")
    )
    assert now.daily_loss == 1 or said, f"daily loss is {now.daily_loss} again; nothing was said"


def test_a_note_on_an_item_saved_from_an_older_tab_is_not_lost(asha, owner):
    for tab in ("my long note from tab one", "tab two"):
        asha.post("/items/N-01", data={"note": tab}, headers=ORIGIN)
    page = asha.get("/items/N-01").text
    held = owner.execute("SELECT note FROM item_notes").fetchall()
    assert "my long note from tab one" in page + str(held), held


def _browser(client, user):
    from fastapi.testclient import TestClient

    from .conftest import PASSWORD

    browser = TestClient(client.app, base_url=HOME, follow_redirects=False)
    browser.post("/sign-in", data={"email": user.email, "password": PASSWORD}, headers=ORIGIN)
    return browser


# A crash in the middle


@pytest.mark.parametrize("service", ["journal.entry", "journal.new_idea", "memory.save"])
def test_a_crash_after_saving_does_not_save_twice(db, founder, market, owner, monkeypatch, service):
    """The change is in the database, the computer stops before the run knows of it."""
    from finbuzz.harness.engine import Run

    from .service_help import go_on

    one, deal = _bought(db, founder, market)
    given = {"journal.entry": {"idea": one, "deal": deal},
             "journal.new_idea": {"symbol": "INFY", "statement": "Second crash idea"},
             "memory.save": {"title": "Crash", "text": "Crash rule"}}[service]  # fmt: skip
    real, count = Run._save, {"n": 0}

    def stops(self, *args, **more):
        if not count["n"] and _saved():
            count["n"] += 1
            raise SystemExit("power cut")
        return real(self, *args, **more)

    before = {t: owner.execute(f"SELECT max(xmin::text::bigint) FROM {t}").fetchone()[0]
              for t in ("theses", "memories")}  # fmt: skip

    def _saved() -> bool:
        """True as soon as the change itself is in the database."""
        return any(
            owner.execute(f"SELECT max(xmin::text::bigint) FROM {t}").fetchone()[0] != v
            for t, v in before.items()
        )

    def stops_late(self, **values):
        if not count["n"] and "result" in values and _saved():
            count["n"] += 1
            raise SystemExit("power cut")
        return late(self, **values)

    late = Run.update
    monkeypatch.setattr(Run, "_save", stops)
    monkeypatch.setattr(Run, "update", stops_late)
    from finbuzz.services import run as service_run

    run_id = service_run.start(db, founder, service, given)
    try:
        go_on(db, founder, run_id, data=market)
    except BaseException as cut:
        print("stopped by", type(cut).__name__, cut)
    monkeypatch.setattr(Run, "_save", real)
    last = go_on(db, founder, run_id, data=market)
    held = _held(db, founder, one)
    [ideas] = owner.execute("SELECT count(*) FROM theses").fetchone()
    [notes] = owner.execute("SELECT count(*) FROM memories").fetchone()
    print(service, "cut:", count["n"], last["status"], last["reason"], held, ideas, notes)
    assert count["n"] == 1, "the test must cut the run"
    assert last["status"] == "done"
    assert (held, ideas, notes) == {"journal.entry": (60, 1, 0), "journal.new_idea": (0, 2, 0),
                                    "memory.save": (0, 1, 1)}[service]  # fmt: skip


# Deleting


def _where(owner, word) -> list[str]:
    tables = owner.execute(
        "SELECT schemaname || '.' || quote_ident(tablename) FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema')"
    ).fetchall()
    return [
        t
        for (t,) in tables
        if owner.execute(
            f"SELECT count(*) FROM {t} x WHERE x::text ILIKE %s", (f"%{word}%",)
        ).fetchone()[0]
    ]


def test_a_deleted_note_and_file_are_nowhere(db, founder, client, owner, settings, market):
    files.use(settings.finbuzz_data_dir)
    browser = _browser(client, founder)
    made = run_capability(
        db,
        founder,
        "memory.save",
        {"title": "Quokka", "text": "quokkacanary in a note"},
        data=market,
    )
    note = made["result"]["payload"]["data"]
    print("before:", _where(owner, "quokkacanary"), list(note))
    file = files.save(db, founder, "quokkacanary.csv", b"Symbol,Quantity\nINFY,60\n")
    gone = run_capability(db, founder, "memory.delete", {"note": str(note["id"])}, data=market)
    browser.post(f"/files/{file.id}/delete", headers=ORIGIN)
    print("deleted:", gone["status"], gone["reason"], "| left in:", _where(owner, "quokkacanary"))
    assert _where(owner, "quokkacanary") == []


def test_the_password_of_a_file_is_nowhere(client, founder, owner, settings, db):
    files.use(settings.finbuzz_data_dir)
    browser = _browser(client, founder)
    reply = browser.post(
        "/files",
        files={"file": ("a.csv", b"Symbol,Quantity\nINFY,60\n", "text/csv")},
        data={"password": "wombatpassword"},
        headers=ORIGIN,
    )
    print(reply.status_code, "in:", _where(owner, "wombatpassword"))
    assert _where(owner, "wombatpassword") == []


def test_a_person_can_delete_what_was_read_from_a_statement(
    db, founder, client, owner, settings, market
):
    files.use(settings.finbuzz_data_dir)
    browser = _browser(client, founder)
    csv = b"Symbol,ISIN,Quantity,Average cost\nINFY,INE009A01021,4321,1234.5\n"
    file = files.save(db, founder, "mine.csv", csv)
    run = run_capability(db, founder, "files.holdings", {"file": str(file.id)}, data=market)
    assert "4321" in str(run["result"])
    browser.post(f"/files/{file.id}/delete", headers=ORIGIN)
    routes = client.app.openapi()["paths"]
    ways = [p for p, m in routes.items() if "delete" in m or p.endswith("/delete")]
    [left] = owner.execute("SELECT count(*) FROM runs WHERE result::text LIKE '%4321%'").fetchone()
    [steps] = owner.execute(
        "SELECT count(*) FROM run_steps WHERE response::text LIKE '%4321%'"
    ).fetchone()
    print("ways to delete:", ways, "runs:", left, "steps:", steps)
    assert left == 0 or any("runs" in p for p in ways), "holdings stay, and no page deletes a run"


# A copy, and putting it back


def test_a_copy_made_by_hand_can_be_put_back(db, founder, owner, settings, market):
    """Finbuzz has no backup of its own. This shows whether PostgreSQL's own tools are enough."""
    files.use(settings.finbuzz_data_dir)
    one, deal = _bought(db, founder, market)
    run_capability(db, founder, "journal.entry", {"idea": one, "deal": deal}, data=market)
    run_capability(
        db, founder, "memory.save", {"title": "Rule", "text": "Never average down"}, data=market
    )
    file = files.save(db, founder, "mine.csv", b"Symbol,Quantity\nINFY,60\n")
    folder = Path(settings.finbuzz_data_dir)
    dump = folder / "copy.dump"
    made = subprocess.run(
        [_program("pg_dump"), "-Fc", "-f", str(dump), settings.owner_url],
        capture_output=True,
        text=True,
        check=False,
    )
    assert made.returncode == 0, made.stderr
    with psycopg.connect(settings.cluster.url("finbuzz_owner", "postgres"), autocommit=True) as a:
        a.execute("DROP DATABASE IF EXISTS putback")
        a.execute("CREATE DATABASE putback")
    back = subprocess.run(
        [
            _program("pg_restore"),
            "--exit-on-error",
            "-d",
            settings.cluster.url("finbuzz_owner", "putback"),
            str(dump),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    print(back.returncode, back.stderr[-1500:])
    assert back.returncode == 0
    again = Database(settings.cluster.url("finbuzz_worker", "putback"))
    again.open()
    try:
        with again.space(founder.tenant_id) as conn:
            assert store.get(conn, one)["quantity"] == 60
        assert files.read(again, founder.tenant_id, file.id).content.endswith(b"INFY,60\n")
    finally:
        again.close()
        with psycopg.connect(
            settings.cluster.url("finbuzz_owner", "postgres"), autocommit=True
        ) as a:
            a.execute("DROP DATABASE putback WITH (FORCE)")
        dump.unlink()


def test_a_lost_file_key_is_said_and_not_replaced_in_silence(db, founder, settings, owner):
    """The database is put back without the key file: a new key would be made without a word."""
    files.use(settings.finbuzz_data_dir)
    files.save(db, founder, "mine.csv", b"Symbol,Quantity\nINFY,60\n")
    key = Path(settings.finbuzz_data_dir) / files.KEY_FILE
    kept = key.read_bytes()
    key.unlink()
    files._load.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            files.save(db, founder, "second.csv", b"Symbol,Quantity\nTCS,5\n")
    finally:
        key.unlink(missing_ok=True)
        key.write_bytes(kept)
        key.chmod(0o600)
        files._load.cache_clear()


def test_finbuzz_has_a_backup_command():
    import finbuzz.__main__ as main

    text = Path(main.__file__).read_text()
    assert "backup" in text or "copy" in text.lower().split("add_parser")[0]
    assert shutil.which("true")

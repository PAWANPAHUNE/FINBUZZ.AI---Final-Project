"""The rule of a file or source stays with what was made from it: in the journal, in the risk
services, in a workflow and in a note. Made-up statements and prices, scripted models."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.services import kit, saving
from finbuzz.services.registry import all_capabilities

from .fake_data import LOCAL_ONLY, FakeData
from .fakes import Fake
from .gym_help import call, play, use
from .service_help import decide, go_on, run_capability
from .test_base_holds import Nothing
from .test_gym_holds import seen

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
STATEMENT = (
    "Holdings as on 05-01-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\nINFY,,4321,1357.25\n"
)
TELLING = ("4321", "4,321", "1357", "1,357")


@pytest.fixture
def market(monkeypatch) -> FakeData:
    evening = datetime(2026, 1, 16, 20, tzinfo=saving.ZONES["IN"])
    monkeypatch.setattr(saving, "now", lambda market: evening)
    made = FakeData(today=date(2026, 1, 16))
    for symbol in ("INFY", "TCS"):
        made.share(symbol, start=date(2025, 12, 1), days=34, price=1400, name=symbol)
    return made


@pytest.fixture
def do(db, founder, market, settings):
    """Runs one service. Where it asks first, the person says yes."""

    def run(name: str, data=None, **more) -> dict:
        extra = {k: more.pop(k) for k in ("groq", "explain", "question") if k in more}
        made = run_capability(db, founder, name, more, data=data or market, **extra)
        if made["status"] == "paused":
            decide(settings, db, founder, made)
            made = go_on(db, founder, made["id"], data=data or market)
        return made

    return run


@pytest.fixture
def web(settings):
    """The web app's own sign-in to the database. Only through it a person changes a file."""
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def upload(db, founder, settings):
    files.use(settings.finbuzz_data_dir)

    def save(privacy: str = "local", text: str = STATEMENT) -> str:
        return str(files.save(db, founder, "made-up.csv", text.encode(), privacy=privacy).id)

    return save


def payload(run: dict) -> dict:
    assert run["result"] and run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def asked_about(do, name: str, **given) -> str:
    """What a model gets to see when a person asks for an explanation of this service."""
    groq = Fake("ok")
    payload(do(name, groq=groq, explain=True, **given))
    assert groq.seen, "the test must reach the model"
    return seen(groq)


def typed(do, symbol="TCS", quantity=77, price=1234.5) -> str:
    one = payload(do("journal.new_idea", symbol=symbol, statement="Base"))["data"]["id"]
    deal = {"quantity": quantity, "price": price, "day": "2026-01-05", "charges": 5}
    run = do("journal.entry", idea=one, deal=deal)
    assert run["status"] == "done", run["reason"]
    return one


READS = [
    ("journal.ideas", {}), ("journal.ideas", {"show": "open"}), ("journal.results", {}),
    ("risk.loss_stop", {}), ("risk.center", {}),
]  # fmt: skip


@pytest.mark.parametrize(("name", "given"), READS)
def test_what_a_local_file_brought_in_reaches_no_model(do, upload, name, given):
    file = upload()
    made = payload(do("journal.from_file", file=file))
    assert any("stays on this computer" in note for note in made["notes"])
    one = made["data"]["ideas"][0]["id"]
    do("risk.set_limits", account=10_000_000)
    if name == "journal.results":
        do("journal.exit", idea=one, deal={"quantity": 4321, "price": 1400, "day": "2026-01-14"})
    sent = asked_about(do, name, **given)
    assert not [t for t in TELLING if t in sent]
    sent = asked_about(do, "journal.idea", idea=one)
    assert not [t for t in TELLING if t in sent]


def test_what_you_typed_yourself_stays_open(do):
    typed(do)
    assert "77" in asked_about(do, "journal.ideas")


def test_an_agent_sees_slots_for_a_journal_with_a_local_file_in_it(do, upload, db, founder, market):
    do("journal.from_file", file=upload())
    groq = Fake(call(use("journal.ideas")), "You hold {{r1.1}}.")
    run = play(db, founder, "How many do I hold?", groq, data=market)
    assert "{{r1.1}}" in seen(groq) and not [t for t in TELLING if t in seen(groq)]
    assert "You hold 1" in run["result"]["payload"]["text"]


def test_a_later_change_of_the_trade_does_not_open_it(do, upload):
    one = payload(do("journal.from_file", file=upload()))["data"]["ideas"][0]["id"]
    assert do("journal.change_plan", idea=one, stop=1300, note="x")["status"] == "done"
    assert do("journal.review", idea=one, note="fine")["status"] == "done"
    assert "1357" not in asked_about(do, "journal.idea", idea=one)


def test_the_journal_follows_the_file_when_you_open_or_close_it(do, upload, db, founder, web):
    file = upload()
    one = payload(do("journal.from_file", file=file))["data"]["ideas"][0]["id"]
    assert files.set_privacy(web, founder, file, "model")
    assert "1357.25" in asked_about(do, "journal.idea", idea=one)
    assert files.set_privacy(web, founder, file, "local")
    assert "1357" not in asked_about(do, "journal.idea", idea=one)


def test_a_file_that_models_may_read_can_be_closed_after_the_import(do, upload, founder, web):
    file = upload("model")
    one = payload(do("journal.from_file", file=file))["data"]["ideas"][0]["id"]
    assert "1357.25" in asked_about(do, "journal.idea", idea=one)
    files.set_privacy(web, founder, file, "local")
    assert "1357" not in asked_about(do, "journal.idea", idea=one)


def test_two_files_with_the_same_content_keep_their_own_rule(do, upload, founder, web):
    first, second = upload(), upload()
    one = payload(do("journal.from_file", file=first))["data"]["ideas"][0]["id"]
    files.set_privacy(web, founder, second, "model")
    assert "1357" not in asked_about(do, "journal.idea", idea=one)


def test_it_stays_closed_when_the_file_is_gone(do, upload, db, founder, web):
    file = upload()
    do("journal.from_file", file=file)
    assert files.delete(web, founder, file)
    assert "4321" not in asked_about(do, "journal.ideas")


def test_only_the_figures_from_closed_prices_are_closed_not_the_whole_journal(do, market):
    one = typed(do)
    shut = FakeData(today=market.today, rights=LOCAL_ONLY)
    shut.share("TCS", start=date(2025, 12, 1), days=34, price=1234)
    assert do("journal.look_back", data=shut, idea=one)["status"] == "done"
    assert "77" in asked_about(do, "journal.ideas")
    assert "Best price" in str(payload(do("journal.idea", idea=one))["facts"])
    assert "77" not in asked_about(do, "journal.idea", idea=one)


def test_a_loss_stop_from_closed_prices_stays_closed_when_all_is_sold(do, db, founder, market):
    """The stop is kept for its whole time, and with it the loss that closed prices gave."""
    do("risk.set_limits", account=100_000)
    one = typed(do, quantity=77, price=1400)
    shut = FakeData(today=market.today, rights=LOCAL_ONLY)
    shut.share("TCS", start=date(2025, 12, 1), closes=[1400.0] * 34 + [1300.0])
    assert payload(do("risk.loss_stop", data=shut))["data"]["losses"]["day"] == 7700
    do(
        "journal.exit",
        data=shut,
        idea=one,
        deal={"quantity": 77, "price": 1300, "day": "2026-01-16"},
    )
    with db.space(founder.tenant_id) as conn:
        kept = conn.execute("SELECT made_from FROM risk_trips").fetchall()
    assert kept and all(row["made_from"] for row in kept)


def test_a_query_that_forgets_the_sources_is_a_fault(db, founder, do, monkeypatch):
    typed(do)

    def careless(ctx, given):
        with ctx.space() as conn:
            conn.execute("SELECT symbol, quantity FROM theses").fetchall()
        return kit.Answer(headline="x")

    made = kit.Capability(id="t.careless", service="Data & Rulebook", title="It", does="Does it",
                          takes=Nothing, run=careless)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), "t.careless", made)
    assert do("t.careless")["status"] == "failed"


def test_nobody_reads_rows_with_an_older_connection_row_type(db, founder, do):
    """The way rows are read belongs to one use of a connection, not to the pool."""
    typed(do)
    with db.space(founder.tenant_id) as conn:
        [row] = conn.execute("SELECT symbol FROM theses").fetchall()
    assert row == {"symbol": "TCS"}


KEPT_ELSEWHERE = {
    # What the harness keeps of a run has its sources inside.
    "runs", "run_steps", "capsules", "approvals",
    # Memory has rights of its own (ai_process, privacy).
    "memories", "memory_versions", "documents", "chunks", "filed_figures",
    "memory_vectors", "chunk_vectors",
    "memory_origins", "entities", "mentions", "entity_links", "memory_uses", "own_cases",
    "memory_conflicts", "vault_files", "vault_changes",
    # What only a person or an exam writes.
    "item_notes", "item_notes_before", "audit_log", "settings", "open_kinds", "answer_marks",
    "files", "prompts", "active_prompts", "exam_results", "lessons", "changes",
    "skills", "skills_in_use",
    # Days, and no figure of a source.
    "quant_holdouts", "quant_holdout_looks",
    # Only which files are closed.
    "closed_files",
    # Switches and days of the jobs that run by themselves.
    "schedules", "schedule_days",
}  # fmt: skip
NOT_USED_YET = {"quant_models"}
"""Tables that no code reads or writes today. The first that does decides: the column and its
trigger (migration 0019), or a place above with the reason."""


def test_every_table_of_a_user_keeps_rights_or_says_why_not(owner):
    rows = owner.execute(
        "SELECT c.relname, bool_or(a.attname = 'made_from'), "
        "EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = c.oid "
        "AND t.tgname = 'keep_made_from')"
        " FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid "
        "WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace "
        "AND EXISTS (SELECT 1 FROM pg_attribute b WHERE b.attrelid = c.oid "
        "AND b.attname = 'tenant_id') GROUP BY c.oid, c.relname"
    ).fetchall()
    without = {name for name, column, trigger in rows if not (column and trigger)}
    without -= NOT_USED_YET
    assert without <= KEPT_ELSEWHERE, without - KEPT_ELSEWHERE


@pytest.mark.parametrize("table", sorted(NOT_USED_YET))
def test_a_table_without_a_decision_is_really_unused(table):
    code = Path(kit.__file__).parents[1].rglob("*.py")
    users = [p.name for p in code if re.search(rf"\b{table}\b", p.read_text(encoding="utf-8"))]
    assert not users, f"{table} is used now, so it keeps the rule of a source or says why not"

# ruff: noqa: F811
"""What a fresh reader of the joined parts broke, each as it was broken: closed texts that came out
as open, and practice orders that counted wrong. Made-up files and prices, scripted models."""

from __future__ import annotations

from pathlib import Path

import pytest

from finbuzz import sandbox
from finbuzz.files import store as files
from finbuzz.services import kit, rights
from finbuzz.services.registry import all_capabilities
from finbuzz.workflows import engine
from finbuzz.workflows.spec import Workflow

from . import file_samples as sample
from . import test_research_issues as offers
from .fake_data import FakeData
from .fakes import Fake
from .gym_help import call, play, use
from .memory_help import home  # noqa: F401
from .portfolio_help import flow_on
from .research_help import REPORT, do, put, saved, world  # noqa: F401
from .service_help import decide, go_on, run_capability
from .test_base_holds import Nothing, source
from .test_gym_holds import make, seen  # noqa: F401
from .test_practice_service import World, allowed
from .test_research_rights import closed, file_of, told_a_model, web  # noqa: F401
from .test_strategy_saved import TEXT

needs_sandbox = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
MIGRATION = Path(__file__).parents[2] / "migrations/0026_research_made_from.sql"
LOT = {"company": "Alpha Pumps Limited", "where": "NSE page", "lot": 75}


# Two copies of one text, and a file that is opened later


@pytest.fixture
def copies(do, put, world, db, founder) -> str:
    """The same offer document twice: one copy open to models, the other not."""
    world.share("APUMP", name="Alpha Pumps Limited")
    body = sample.pdf(offers.DOCUMENT)
    open_ = files.save(db, founder, "b.pdf", body, privacy="model")
    shut = files.save(db, founder, "a.pdf", body + b"\n%copy\n", privacy="local")
    held = saved(do, str(open_.id), symbol="APUMP", **offers.OF)
    saved(do, str(shut.id), symbol="APUMP", **offers.OF)
    return held["payload"]["data"]["document"]


@needs_sandbox
def test_a_text_closed_by_its_other_copy_stays_closed(
    do, copies, db, founder, world, settings
) -> None:
    run = do("research.read_offer", {"filing": copies})
    theirs = [kit.SourceRef.model_validate(s) for s in run["result"]["sources"]]
    with db.space(founder.tenant_id) as conn:
        assert not all(s.rights.ai_process for s in rights.now(conn, theirs))
    assert closed(db, founder, "issue_facts") == {False}
    # What was saved before is told beside the new figure.
    groq = Fake("ok")
    run = run_capability(db, founder, "research.save_issue", LOT, data=world, groq=groq,
                         explain=True)  # fmt: skip
    decide(settings, db, founder, run)
    run = go_on(db, founder, run["id"], data=world, groq=groq)
    assert ["Shares in one lot", "75", "70"] in run["result"]["payload"]["tables"][0]["rows"]
    sent = seen(groq)
    assert groq.seen and '\\"70\\"' not in sent


@needs_sandbox
def test_a_saved_text_stays_closed_when_its_file_is_opened(
    do, put, world, db, founder, web
) -> None:
    world.share("APUMP", name="Alpha Pumps Limited")
    held = saved(do, put(offers.DOCUMENT), symbol="APUMP", **offers.OF)
    assert files.set_privacy(web, founder, file_of(db, founder), "model")
    do("research.read_offer", {"filing": held["payload"]["data"]["document"]})
    assert closed(db, founder, "issue_facts") == {False}


# Titles


@needs_sandbox
@pytest.mark.parametrize("name", ["research.filings", "research.timeline"])
def test_the_title_of_a_closed_filing_reaches_no_model(do, put, db, founder, world, name) -> None:
    saved(do, put(REPORT))
    given = {"symbol": "ALPHA"} if name.endswith("timeline") else {}
    sent = told_a_model(do, name, given)
    groq = Fake(call(use(name, **given)), "Done.", "Done.")
    play(db, founder, "Which papers do I have?", groq, data=world)
    assert "FY2025" not in sent + seen(groq) and "annual report" not in sent.lower()


@needs_sandbox
def test_an_error_names_no_closed_filing_to_a_model(do, put, db, founder, world) -> None:
    saved(do, put(REPORT))
    papers = {"old": "zzz", "new": "yyy"}
    groq = Fake(call(use("research.compare_filings", **papers)), "Done.", "Done.")
    play(db, founder, "Compare two papers", groq, data=world)
    # The example in the description of the tool names a period, but no filing of the person.
    assert "Alpha" not in seen(groq) and "Saved are" not in seen(groq)
    assert "Saved are: Alpha Motors" in do("research.compare_filings", papers)["reason"]


@needs_sandbox
def test_the_title_of_an_open_filing_may_be_told(do, put) -> None:
    saved(do, put(REPORT, "model"))
    assert "FY2025" in told_a_model(do, "research.filings", {})


# Strategies


SECRET = TEXT.replace("sma(close, 50)", "sma(close, 73)")


@pytest.fixture
def imported(db, founder, settings) -> str:
    """A strategy from a file that stays on this computer."""
    files.use(settings.finbuzz_data_dir)
    held = files.save(db, founder, "mine.yaml", SECRET.encode())
    given = {"file": str(held.id), "name": "Mine"}
    run = run_capability(db, founder, "strategy.import", given)
    assert run["result"]["payload"], run["reason"]
    return str(held.id)


def shown_to_an_agent(db, founder, name: str, /, **given) -> str:
    groq = Fake(call(("use", {"name": name, "values": given})), "Done.", "Done.")
    play(db, founder, "What do my rules say?", groq)
    return seen(groq)


def test_the_rules_of_a_closed_strategy_file_reach_no_model(db, founder, imported, web) -> None:
    assert "73" not in shown_to_an_agent(db, founder, "strategy.show", name="Mine")
    assert "Mine" not in shown_to_an_agent(db, founder, "strategy.list")
    assert files.set_privacy(web, founder, imported, "model")
    assert "73" in shown_to_an_agent(db, founder, "strategy.show", name="Mine")
    assert files.set_privacy(web, founder, imported, "local")
    assert "73" not in shown_to_an_agent(db, founder, "strategy.show", name="Mine")


def test_the_file_of_a_closed_strategy_cannot_be_opened(db, founder, imported, web) -> None:
    run = run_capability(db, founder, "strategy.export", {"name": "Mine"})
    made = run["result"]["payload"]["data"]["file"]
    with pytest.raises(files.kinds.Refused, match="no model may read"):
        files.set_privacy(web, founder, made, "model")


def test_rules_you_typed_stay_open_also_as_the_next_version(db, founder, imported) -> None:
    def save(name: str, days: int) -> None:
        text = TEXT.replace("sma(close, 50)", f"sma(close, {days})")
        given = {"name": name, "strategy": text}
        assert run_capability(db, founder, "strategy.save", given)["status"] == "done"

    save("Typed", 61)
    assert "61" in shown_to_an_agent(db, founder, "strategy.show", name="Typed")
    save("Mine", 62)
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute("SELECT version, made_from FROM strategy_versions v WHERE EXISTS "
                            "(SELECT 1 FROM strategies s WHERE s.id = v.strategy_id "
                            "AND s.name = 'Mine')").fetchall()  # fmt: skip
    assert {r["version"]: bool(r["made_from"]) for r in rows} == {1: True, 2: False}
    # What changed is told beside it, so the answer as a whole stays closed.
    assert "73" not in shown_to_an_agent(db, founder, "strategy.show", name="Mine")


# Rows from before the column


@needs_sandbox
def test_rows_from_before_the_column_are_closed(do, put, world, db, founder, owner) -> None:
    world.share("APUMP", name="Alpha Pumps Limited")
    held = saved(do, put(offers.DOCUMENT, "model"), symbol="APUMP", **offers.OF)
    do("research.read_offer", {"filing": held["payload"]["data"]["document"]})
    for name, given in (("save", {"strategy": TEXT, "name": "Typed"}),
                        ("import", {"text": SECRET, "name": "Came in"})):  # fmt: skip
        assert do(f"strategy.{name}", given)["result"]["payload"]
    tables = ("promises", "setups", "practices", "issues", "issue_facts", "strategies",
              "strategy_versions")  # fmt: skip
    # The state of a database that stopped before it, and then the migration itself.
    for table in tables:
        owner.execute(f"DROP TRIGGER keep_made_from ON {table}")
        owner.execute(f"ALTER TABLE {table} DROP COLUMN made_from")
    owner.execute(MIGRATION.read_text())
    with db.space(founder.tenant_id) as conn:
        facts = conn.execute("SELECT made_from FROM issue_facts").fetchall()
        rules = conn.execute("SELECT name, made_from FROM strategies").fetchall()
        kept = conn.execute("SELECT made_by, made_from FROM strategy_versions").fetchall()
    assert facts and all(not s["rights"].get("ai_process") for r in facts for s in r["made_from"])
    assert all(r["made_from"] for r in facts)
    assert {r["name"]: bool(r["made_from"]) for r in rules} == {"Typed": False, "Came in": True}
    assert {r["made_by"]: bool(r["made_from"]) for r in kept} == {"you": False, "import": True}
    forced = owner.execute("SELECT bool_and(relforcerowsecurity) FROM pg_class WHERE relname "
                           "IN ('strategies', 'strategy_versions')").fetchone()  # fmt: skip
    assert forced == (True,)


# A correction must not tell what was kept back


def test_a_correction_does_not_tell_the_day_of_a_closed_figure(db, founder, make) -> None:
    def hidden(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        return kit.Answer(headline="x", facts=[
            kit.Fact(label="Times subscribed", value=3.5, unit="times", how="on 16 Dec 2025")
        ])  # fmt: skip

    make(hidden)
    wrong = "On 3 March 2024 it was subscribed {{r1.0}}."
    groq = Fake(call(use("test.it")), wrong, wrong, wrong)
    run = play(db, founder, "How often was it subscribed?", groq)
    assert not [t for t in ("2025-12-16", "16 Dec", "Dec 2025") if t in seen(groq)]
    assert "3.5" not in run["result"]["payload"]["text"], "you are not told a wrong day either"


# A workflow whose left-out step names a closed figure


def test_the_reason_of_a_left_out_step_keeps_its_rule(db, founder, monkeypatch) -> None:
    def fails(ctx: kit.Context, given: Nothing) -> kit.Answer:
        ctx.source(source())
        raise kit.CannotDo("the close of 1537.35 is too high", "x")

    def works(ctx: kit.Context, given: Nothing) -> kit.Answer:
        return kit.Answer(headline="Fine")

    for name, run in (("test.fails", fails), ("test.works", works)):
        made = kit.Capability(id=name, service="Data & Rulebook", title="It", does="Does it",
                              takes=Nothing, run=run)  # fmt: skip
        monkeypatch.setitem(all_capabilities(), name, made)
    two = Workflow(id="two", title="Two", does="Two steps", steps=[
        {"id": "a", "uses": "test.fails", "if_missing": "skip"}, {"id": "b", "uses": "test.works"},
    ])  # fmt: skip
    run = flow_on(db, founder, engine.start(db, founder, two, {}), data=FakeData())
    result = run["result"]
    assert "1537.35" in str(result["payload"]["left_out"])
    assert not all(s["rights"]["ai_process"] for s in result["sources"])


# Practice orders


@pytest.fixture
def practice(db, founder, settings, monkeypatch) -> World:
    """At most 0.8% of 5,00,000 may be lost in a day: 4,000."""
    made = World(db, founder, settings, monkeypatch)
    made.ready(daily_loss=0.8)
    return made


def placed(world: World, **given) -> list[str]:
    """The questions that were asked before the order was placed."""
    run, asked = world.buy(**given), []
    while run["status"] == "paused":
        asked += [r["says"] for r in world.rows_of(
            "SELECT says FROM approvals WHERE run_id = %s AND status = 'waiting'", run["id"]
        )]  # fmt: skip
        run = world.answer(run)
    world.told(run)
    return asked


@pytest.mark.parametrize(("second", "quantity"), [("TCS", 20), ("INFY", 30)])
def test_practice_orders_keep_the_limit_of_a_day_together(practice, second, quantity) -> None:
    """30 INFY lose about 2,300 at their stop and 20 TCS about 3,200."""
    assert not placed(practice, symbol="INFY", quantity=30)
    [asked] = placed(practice, symbol=second, quantity=quantity)
    assert "more than your limit for a day, with your other practice orders" in asked


def test_a_cancelled_practice_order_counts_no_more(practice) -> None:
    placed(practice, symbol="INFY", quantity=40)
    [row] = practice.rows_of("SELECT id FROM practice_orders")
    practice.do("practice.cancel", number=f"{row['id']}"[:8])
    assert not placed(practice, symbol="TCS", quantity=20)


def test_a_real_order_does_not_narrow_a_practice_one(practice) -> None:
    assert allowed(practice, quantity=40)["decision"] == "GO"
    assert not placed(practice, symbol="TCS", quantity=20)
    # Two real ones do count together.
    two = allowed(practice, symbol="TCS", entry=3000, stop=2850, quantity=20)
    assert two["decision"] == "REVIEW_REQUIRED"


def test_practice_does_not_stand_in_your_log_and_among_your_rules(practice) -> None:
    practice.do("risk.set_rule", rule_id="no-whim", text="No whim")
    placed(practice, rules=[{"rule": "no-whim", "answer": "followed"}])
    assert "have not checked a trade" in practice.try_("risk.check_log")["reason"]
    [row] = practice.do("risk.rules")["tables"][0]["rows"]
    assert row[:4] == ["no-whim", "No whim", "in force", 0]

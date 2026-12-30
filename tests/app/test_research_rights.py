# ruff: noqa: F811
"""The rule of a file or a source stays with what research and the screens keep of it. Made-up
filings and prices, scripted models."""

from __future__ import annotations

from datetime import timedelta

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.services import saving
from finbuzz.upstream import source

from . import test_research_issues as offers
from . import test_research_promises as calls
from . import test_screens_setups as book
from .fake_data import LOCAL_ONLY
from .fakes import Fake
from .gym_help import call, play, use
from .memory_help import home  # noqa: F401
from .research_help import do, put, saved, world  # noqa: F401
from .test_gym_holds import seen
from .test_research_promises import found  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
OFFER = ("2,200", "₹220", "190", "28.4", "Repayment of borrowings", "New plant at Pune")
"""What only the closed offer document says."""


@pytest.fixture
def web(settings):
    """Only the web app's own sign-in may change a file."""
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def told_a_model(do, name: str, given: dict, **more) -> str:
    """What a model gets when a person asks for an explanation of this answer."""
    groq = Fake("ok")
    run = do(name, given, groq=groq, explain=True, **more)
    assert run["result"]["payload"], run["reason"]
    return seen(groq)


def file_of(db, founder) -> str:
    with db.space(founder.tenant_id) as conn:
        [row] = conn.execute("SELECT id FROM files").fetchall()
    return str(row["id"])


def closed(db, founder, table: str) -> set[bool]:
    """Whether the sources kept with each row let a model read it."""
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute(f"SELECT made_from FROM {table}").fetchall()
    assert rows and all(r["made_from"] for r in rows), f"{table} names no source"
    return {all(s["rights"]["ai_process"] for s in r["made_from"]) for r in rows}


@pytest.fixture
def offer(do, put, world, db, founder):
    """A closed offer document whose figures are saved."""
    world.share("APUMP", name="Alpha Pumps Limited")
    held = saved(do, put(offers.DOCUMENT), symbol="APUMP", **offers.OF)
    run = do("research.read_offer", {"filing": held["payload"]["data"]["document"]})
    assert run["result"]["payload"], run["reason"]
    return file_of(db, founder)


def test_an_offer_document_keeps_its_rule_also_when_the_file_is_opened(do, offer, db, founder, web):
    """The saved text of a filing never opens again: another copy may have stricter terms."""
    asked = ("research.issues", {"show": "all"})
    assert not [t for t in OFFER if t in told_a_model(do, *asked)]
    assert closed(db, founder, "issue_facts") == {False}
    assert files.set_privacy(web, founder, offer, "model")
    assert not [t for t in OFFER if t in told_a_model(do, *asked)]


def test_an_open_offer_document_closes_with_its_file(do, put, world, db, founder, web):
    world.share("APUMP", name="Alpha Pumps Limited")
    held = saved(do, put(offers.DOCUMENT, "model"), symbol="APUMP", **offers.OF)
    do("research.read_offer", {"filing": held["payload"]["data"]["document"]})
    asked = ("research.issues", {"show": "all"})
    assert "190" in told_a_model(do, *asked)
    assert files.set_privacy(web, founder, file_of(db, founder), "local")
    assert not [t for t in OFFER if t in told_a_model(do, *asked)]


def test_it_stays_closed_when_the_document_is_gone(do, offer, db, founder, web):
    assert files.delete(web, founder, offer)
    assert not [t for t in OFFER if t in told_a_model(do, "research.issues", {"show": "all"})]


def test_an_agent_learns_nothing_of_a_closed_offer(do, offer, db, founder, world):
    groq = Fake(call(use("research.issues", show="all")), "Done.", "Done.")
    play(db, founder, "Which public issues do I follow?", groq, data=world)
    assert "may not leave this computer" in seen(groq) and not [t for t in OFFER if t in seen(groq)]


def test_an_issue_you_typed_stays_open_beside_a_closed_one(do, offer, db, founder):
    typed = {"company": "Beta Foods", "where": "NSE page", "opens": "2025-12-15",
             "closes": "2025-12-17", "price_low": 311, "price_high": 322}  # fmt: skip
    assert do("research.save_issue", typed)["result"]["payload"]
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute(
            "SELECT i.company, f.made_from FROM issue_facts f JOIN issues i ON i.id = f.issue_id"
        ).fetchall()
    own = [r for r in rows if r["company"] == "Beta Foods"]
    assert own and all(s["rights"]["ai_process"] for r in own for s in r["made_from"])


def test_a_typed_figure_of_a_closed_issue_does_not_open_it(do, offer):
    typed = {"company": "Alpha Pumps Limited", "where": "NSE page", "times": 3}
    run = do("research.save_issue", typed, yes=True)
    assert run["result"]["payload"], run["reason"]
    sent = told_a_model(do, "research.issues", {"show": "all"})
    assert not [t for t in OFFER if t in sent]


# Promises


def test_promises_follow_their_filing(do, found, db, founder, web, world):
    run, file = found(), file_of(db, founder)
    assert run["result"]["payload"] and closed(db, founder, "promises") == {True}
    asked = ("research.promises", {"symbol": "ALPHA"})
    assert calls.PLANT in told_a_model(do, *asked)
    assert files.set_privacy(web, founder, file, "local")
    assert closed(db, founder, "promises") == {False}
    sent = told_a_model(do, *asked)
    assert not [t for t in (calls.PLANT, calls.DEBT, calls.GROW, calls.MARGIN) if t in sent]


def test_your_judgement_does_not_open_a_closed_promise(do, found, db, founder, web):
    found()
    files.set_privacy(web, founder, file_of(db, founder), "local")
    given = {"promise": "plant is to open", "verdict": "kept", "why": "It runs"}
    assert do("research.judge_promise", given)["result"]["payload"]
    assert closed(db, founder, "promises") == {False}


def test_no_model_reads_a_closed_filing_for_promises(do, found, db, founder, web):
    file = file_of(db, founder)
    files.set_privacy(web, founder, file, "local")
    assert found()["result"]["reason_code"] == "right_missing:ai_process"


# Filings


def test_a_file_closed_while_it_is_read_gives_a_closed_text(do, put, founder, web, monkeypatch):
    from finbuzz.memory import evidence

    file, add = put(calls.CALL, "model"), evidence.add

    def late(ctx, document, chunks):
        assert document.source.rights.ai_process, "it was open when it was read"
        assert files.set_privacy(web, founder, file, "local")
        return add(ctx, document, chunks)

    monkeypatch.setattr(evidence, "add", late)
    held = saved(do, file, kind="call transcript", published_on="2024-05-25", period="Q4 FY2024")
    assert any("No model reads this text" in n for n in held["payload"]["notes"])
    asked = {"question": "new plant at Pune", "symbols": ["ALPHA"]}
    assert calls.PLANT not in told_a_model(do, "research.find_in_filings", asked)


def test_the_timeline_closes_with_the_journal(do, put, db, founder, web, world):
    world.share("INFY", name="INFY")
    statement = (
        b"Holdings as on 05-01-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\nINFY,,4321,1357.25\n"  # noqa: E501
    )
    file = str(files.save(db, founder, "made-up.csv", statement, privacy="local").id)
    assert do("journal.from_file", {"file": file}, yes=True)["result"]["payload"]
    run = do("research.timeline", {"symbol": "INFY"})
    assert run["result"]["payload"], run["reason"]
    assert not all(s["rights"]["ai_process"] for s in run["result"]["sources"])
    assert "4321" not in told_a_model(do, "research.timeline", {"symbol": "INFY"})


# Setups and practice


@pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here")
def test_setups_from_closed_prices_stay_closed(do, db, founder):
    market = book.market.__wrapped__()
    market.rights = LOCAL_ONLY
    assert book.kept(do, market)["data"]["new"] == 1
    assert closed(db, founder, "setups") == {False}
    # Later the prices themselves come from an open source: what was kept stays closed.
    later = book.market.__wrapped__()
    run = do("screens.setup_results", {}, data=later)
    assert not all(s["rights"]["ai_process"] for s in run["result"]["sources"])
    assert "BURST" not in told_a_model(do, "screens.setup_results", {}, data=later)


def test_what_you_typed_keeps_no_foreign_source(do, db, founder):
    past = {"issues": [{"company": "Gamma", "symbol": "GAMMA", "price": 100,
                        "listed_on": (saving.local_day("IN") - timedelta(400)).isoformat()}],
            "where": "NSE list", "whole": False, "board": "main board"}  # fmt: skip
    assert do("research.save_past_issues", past, yes=True)["result"]["payload"]
    with db.space(founder.tenant_id) as conn:
        rows = conn.execute("SELECT made_from FROM issue_facts").fetchall()
    assert {s["provider"] for r in rows for s in r["made_from"]} <= {"you"}

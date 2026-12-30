"""What may name your own money stays out of Obsidian and out of exports, unless you say so."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finbuzz.memory import Entity, Space, correct, evidence, recall, remember, sync
from finbuzz.memory.outlet import Outlet
from finbuzz.memory.private import holds_account, label_for, may_be_private

from . import memory_wordings_fourth as fourth
from . import memory_wordings_fresh as fresh
from . import memory_wordings_second as second
from . import memory_wordings_third as third
from .memory_help import home, let_out  # noqa: F401
from .memory_wordings import WRITTEN_FIRST
from .test_memory_notes import outside
from .test_memory_services import do, fact, table  # noqa: F401

pytestmark = pytest.mark.usefixtures("home", "let_out")
# From the review: 15 of these once went into the vault.
REVIEWED = [
    "Bought 500 INFY at 1400", "I've bought 500 shares of INFY", "I am holding 200 TCS",
    "We are sitting on 300 HDFCBANK", "500 shares of INFY are mine",
    "I own five hundred Infosys shares", "I own Infosys worth 12 lakh",
    "My portfolio: INFY 500, TCS 200", "Holdings\nINFY 500 @ 1400\nTCS 200 @ 3500",
    "mere paas 200 share Infosys ke hain", "maine 500 share Reliance kharide",
    "मेरे पास इन्फोसिस के 200 शेयर हैं", "मैंने 500 शेयर खरीदे",
    "My demat has INFY. Quantity is 500", "Net worth is 2.4 crore, 60% in HDFC Bank",
    "SIP of ₹25,000 in Parag Parikh, units 4,512", "मेरे demat me 300 ITC shares pade hain",
]  # fmt: skip
RULES = [
    "The 2023 2024 2025 results", "Sell when RSI > 70", "Keep 5% cash", "Buy when RSI < 30",
    "I never risk more than 1% on one trade", "Sold off after the 2008 crisis",
]  # fmt: skip


@pytest.fixture
def me(db, founder) -> Space:
    return Space(db, founder.tenant_id)


@pytest.mark.parametrize("text", REVIEWED)
def test_what_you_own_goes_to_no_model_and_not_into_the_vault(text) -> None:
    assert may_be_private(text) and label_for(text, "public") == "holdings"


@pytest.mark.parametrize("text", RULES)
def test_a_plain_rule_is_not_held_back(text) -> None:
    assert not may_be_private(text) and label_for(text, "public") == "public"


@pytest.mark.parametrize(("text", "private"), WRITTEN_FIRST)
def test_wordings_written_before_the_rule(text, private) -> None:
    assert may_be_private(text) is private


def held(text: str, **changes) -> str:
    note = {
        "title": text,
        "text": text,
        "kind": "semantic",
        "privacy": "personal",
        "source": {"provider": "you", "dataset": "your note"},
        "yours": True,
        "let_go": False,
    }
    return Outlet((), frozenset()).why_held(**{**note, **changes})


HELD = [*fresh.PRIVATE, *second.PRIVATE, *third.PRIVATE, *fourth.PRIVATE, *REVIEWED]


@pytest.mark.parametrize("text", HELD)
def test_nothing_private_leaves_by_itself(text) -> None:
    assert held(text)


def test_most_plain_rules_and_terms_leave_by_themselves() -> None:
    """The rest costs you a click. The rule was not fitted to this list."""
    assert sum(not held(t) for t in fresh.HARMLESS) >= 24
    assert sum(not held(t) for t in fourth.HARMLESS) >= 24
    reviewers = (
        "No single stock above 10%", "Prefer index funds over active funds",
        "Show answers in Hindi", "Do not suggest options",
        "Max drawdown is the largest fall from a peak",
    )  # fmt: skip
    assert not [t for t in reviewers if held(t)]


@pytest.mark.parametrize(
    "text",
    ["No profit until next quarter", "The largest position is an index fund",
     "I sell half before the results", "The rest is a bond"],
)  # fmt: skip
def test_known_words_that_say_how_things_stand_are_held(text) -> None:
    assert held(text)


def test_a_public_fact_leaves_only_with_its_source() -> None:
    text = "Kavi Foods earned 70 crore in the June quarter"
    public = {"privacy": "public", "yours": False}
    assert not held(text, **public, source={"provider": "NSE", "dataset": "results"})
    assert held(text, **public)
    assert held(text, yours=False, source={"provider": "NSE", "dataset": "results"})
    assert held("My salary is late", **public, source={"provider": "Mail", "dataset": "x"})


def test_a_word_nobody_thought_of_keeps_a_rule_back() -> None:
    assert not held("Never risk more than 1% on one trade")
    for text in ("Never risk more than 1% on one zorb", "Never risk more than 1% on one trade 🏠",
                 "Never risk more than 5000 on one trade"):  # fmt: skip
        assert held(text)
    assert held("Never risk more than 1%. The rest is in one sector")


@pytest.mark.parametrize(
    "text",
    ["I want to invest ₹10,000 a month in index funds", "Never put more than ₹50,000 in one stock",
     "मुझे हर महीने ₹10,000 निवेश करना है"],
)  # fmt: skip
def test_a_goal_with_an_amount_reaches_the_model_but_not_the_vault(text) -> None:
    assert may_be_private(text) and label_for(text, "personal") == "personal"


@pytest.mark.parametrize(
    "text",
    ["my pan abcde1234f", "a/c 1234-5678-9012-3456", "upi ravi@okhdfc", "acct XXXX1234",
     "खाता १२३४५६७८९०१२"],
)  # fmt: skip
def test_account_numbers_in_every_form(text) -> None:
    assert holds_account(text)


def test_a_known_company_with_an_amount_is_held_back(me) -> None:
    remember(me, "semantic", "I like it", origin="you", about=[Entity("company", "Kavi Foods")])
    remember(me, "semantic", "Kavi Foods: 300 at 1240", origin="you")
    assert sync.sync(me).held_back == 1


def test_the_page_says_so_and_only_you_can_let_one_version_through(do, me, home) -> None:  # noqa: F811
    note = fact(do("save", text="Vayu Power sold 500 shares to its staff"), "Note")
    done = do("sync")
    assert fact(done, "Held back as private") == 1
    held = next(t for t in done["result"]["payload"]["tables"] if "Held back" in t["title"])
    assert held["rows"][0][-1] == note
    assert list((home / "vault").glob("*.md")) == []

    assert do("may_go", notes=[note])["status"] == "done"
    assert fact(do("sync"), "Held back as private") == 0
    [file] = (home / "vault").glob("*.md")
    assert "500 shares" in file.read_text()
    # The next wording is looked at again.
    do("correct", note=note, text="Vayu Power sold 600 shares to me", why="mine")
    assert fact(do("sync"), "Held back as private") == 1
    assert list((home / "vault").glob("*.md")) == []


@pytest.mark.parametrize("text", ["I own 200 shares of Vayu Power", "My PAN is ABCDE1234F"])
def test_holdings_and_account_numbers_cannot_be_let_through(do, text) -> None:  # noqa: F811
    note = fact(do("save", text=text), "Note")
    run = do("may_go", notes=[note])
    assert run["result"]["payload"] is None and "never" in run["reason"]


def test_an_export_leaves_out_what_may_be_private_and_says_how_much(do, me, home) -> None:  # noqa: F811
    first = remember(me, "semantic", "I bought 500 zanzibar shares", origin="you",
                     about=[Entity("company", "Zanzibar Mills")])  # fmt: skip
    correct(me, first.id, text="Nothing to see", why="moved")
    remember(me, "semantic", "Zanzibar summary", origin="model", from_memories=[first.id])
    remember(me, "semantic", "Vayu Power is a mill", origin="you")
    evidence.add(me, evidence.Document(kind="note", title="Statement", source=outside(),
                                       privacy="personal"),
                 [evidence.Chunk("Balance of the zanzibar account: 50,000")])  # fmt: skip
    evidence.add(me, evidence.Document(kind="filing", title="Report", source=outside()),
                 [evidence.Chunk("The company sold 500 shares")])  # fmt: skip
    done = do("export")
    text = Path(fact(done, "File")).read_text()
    assert "zanzibar" not in text.lower() and "Vayu Power is a mill" in text
    assert "The company sold 500 shares" in text
    assert fact(done, "Held back as private") == 3
    assert str(first.id) not in text and json.loads(text)["format"]


def test_a_model_never_gets_your_holdings_in_hindi(me) -> None:
    remember(me, "user", "मेरे पास इन्फोसिस के 200 शेयर हैं", origin="you")
    assert recall(me, "इन्फोसिस के कितने शेयर हैं मेरे पास").found == []

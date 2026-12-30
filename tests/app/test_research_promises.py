# ruff: noqa: F811
"""Promises of management: what code reads from the words, and what later figures say."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from finbuzz import sandbox
from finbuzz.services.research import targets

from .fakes import Fake
from .memory_help import home  # noqa: F401
from .research_help import FILL, do, put, rows, saved, says, world  # noqa: F401
from .test_research_reading import ref_of

DEBT = "We will reduce our total debt to Rs 1,000 crore by FY2025"
GROW = "We expect revenue to grow by at least 15% in FY2025"
MARGIN = "We are targeting an EBITDA margin of 14% by March 2025"
PLANT = "The new plant at Pune will start by FY2030"


@pytest.mark.parametrize(
    ("quote", "measure", "aim", "at_most", "value", "due"),
    [
        (DEBT, "total debt", "level", True, Decimal(10**10), date(2025, 3, 31)),
        (GROW, "revenue", "growth", False, Decimal(15), date(2025, 3, 31)),
        (MARGIN, "ebitda margin", "margin", False, Decimal(14), date(2025, 3, 31)),
        (PLANT, "", "", False, None, date(2030, 3, 31)),
        ("Revenue will reach ₹500 crore in FY2025 and ₹700 crore in FY2026", "", "", False, None,
         None),
    ],
)  # fmt: skip
def test_only_what_is_beyond_doubt_is_read(quote, measure, aim, at_most, value, due):
    t = targets.read(quote)
    assert (t.measure, t.aim, t.at_most, t.value, t.due_on) == (measure, aim, at_most, value, due)


def test_a_figure_that_rounds_to_the_promise_reaches_it():
    grow = targets.read(GROW)
    assert targets.met(grow, Decimal("14.6")) and not targets.met(grow, Decimal("14.4"))
    debt = targets.read(DEBT)
    assert targets.met(debt, Decimal("9.9e9")) and not targets.met(debt, Decimal("1.01e10"))


pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
CALL = [
    [("head", "Alpha Motors Limited Call transcript Q4 FY2024"), FILL],
    [("head", "Outlook"), f"{DEBT}. {GROW}. {MARGIN}. {PLANT}. The past year was hard."],
]  # fmt: skip


@pytest.fixture
def found(do, put, world):
    end = date(2025, 3, 31)
    for name, last, now in (("total_debt", 1.41e10, 1.2e10), ("revenue", 5e10, 5.8e10),
                            ("ebitda", 6e9, 7.54e9)):  # fmt: skip
        world.figure("ALPHA", name, date(2024, 3, 31), last, known_on=date(2024, 5, 20))
        world.figure("ALPHA", name, end, now, known_on=date(2025, 5, 20))
    file = put(CALL, "model")
    held = saved(do, file, kind="call transcript", published_on="2024-05-25", period="Q4 FY2024")
    document = held["payload"]["data"]["document"]

    def answer(request):
        ref = ref_of(request, "Pune")
        return says(
            ("Debt is to come down.", ref, DEBT), ("Sales are to grow.", ref, GROW),
            ("The margin is to widen.", ref, MARGIN), ("A plant is to open.", ref, PLANT),
            ("The year was hard.", ref, "The past year was hard."),
        )  # fmt: skip

    def run() -> dict:
        return do("research.find_promises", {"filing": document}, groq=Fake(answer))

    return run


def outcomes(run: dict) -> dict[str, tuple]:
    held = rows(run, "Promises, those that are due first")
    return {r[1]: (r[0], r[6]) for r in held}


def test_promises_are_saved_once_and_held_against_later_figures(do, found):
    first = found()
    assert [f["value"] for f in first["result"]["payload"]["facts"]] == [4, 3, 1, 0]
    found()
    run = do("research.promises", {"symbol": "ALPHA"})
    # By hand: 1,200 crore is over 1,000. 58/50 - 1 = 16%. 7.54/58 = 13%.
    assert outcomes(run) == {
        "Debt is to come down.": ("missed", 12_000_000_000.0),
        "Sales are to grow.": ("reached", 16.0),
        "The margin is to widen.": ("missed", 13.0),
        "A plant is to open.": ("not yet due", None),
    }


def test_without_promises_the_next_step_is_said(do, put):
    first = do("research.promises", {"symbol": "ALPHA"})
    assert first["result"]["reason_code"] == "no_promise"
    assert "save its annual report with Save a filing as evidence" in first["reason"]
    title = saved(do, put(CALL), kind="call transcript", published_on="2024-05-25",
                  period="Q4 FY2024")["payload"]["data"]  # fmt: skip
    then = do("research.promises", {"symbol": "ALPHA"})
    assert "start Find promises in a filing with Alpha Motors Limited" in then["reason"], title
    assert "save its annual report" not in then["reason"]
    early = do("research.promises", {"symbol": "ALPHA", "known_on": "2024-05-24"})
    assert "save its annual report" in early["reason"], "it was not public on that day"
    other = do("research.promises", {"symbol": "BETA"})
    assert "Alpha" not in other["reason"]


def test_before_the_results_were_public_nothing_is_judged(do, found):
    found()
    run = do("research.promises", {"symbol": "ALPHA", "known_on": "2025-05-19"})
    assert outcomes(run)["Sales are to grow."] == ("due, not judged", None)
    assert run["result"]["reason_code"] == "not_all_judged"
    early = do("research.promises", {"symbol": "ALPHA", "known_on": "2024-05-24"})
    assert early["result"]["payload"] is None


def test_your_own_judgement_counts_from_the_day_you_gave_it(do, found):
    found()
    held = rows(do("research.promises", {"symbol": "ALPHA"}), "Promises, those that are due first")
    plant = next(r for r in held if "plant" in r[1])
    given = {"promise": plant[-1], "verdict": "broken", "why": "The land was sold"}
    assert do("research.judge_promise", given)["result"]["payload"]
    now = do("research.promises", {"symbol": "ALPHA"})
    assert outcomes(now)["A plant is to open."][0] == "missed"
    past = (date.today() - timedelta(3)).isoformat()
    then = do("research.promises", {"symbol": "ALPHA", "known_on": past})
    assert outcomes(then)["A plant is to open."][0] == "not yet due"
    other = {**given, "verdict": "kept", "why": "It opened after all"}
    assert do("research.judge_promise", other)["status"] == "paused"
    assert outcomes(do("research.promises", {"symbol": "ALPHA"}))["A plant is to open."][0] == (
        "missed"
    )
    assert do("research.judge_promise", other, yes=True)["result"]["payload"]
    assert outcomes(do("research.promises", {"symbol": "ALPHA"}))["A plant is to open."][0] == (
        "reached"
    )


def test_deleting_the_filing_deletes_its_promises(do, found, db, founder):
    found()
    with db.space(founder.tenant_id) as conn:
        document = conn.execute("SELECT DISTINCT document_id AS id FROM promises").fetchone()["id"]
    given = {"note": str(document), "what": "copied text or filing"}
    assert do("memory.delete", given)["result"]["payload"]
    assert do("research.promises", {"symbol": "ALPHA"})["result"]["payload"] is None

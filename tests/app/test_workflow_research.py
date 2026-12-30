# ruff: noqa: F811
"""The workflows that only look or study, against stored results for India and the US.

The shares, filings and prices are made up. Each stored result was worked out from the drawn prices
or read off the made-up filing, not copied from a run."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from finbuzz import sandbox
from finbuzz.models.contracts import ProviderError, Reply
from finbuzz.upstream import source
from finbuzz.workflows.library import ready

from . import test_screens_setups as setups
from . import test_screens_vcp as coil
from .fake_data import weekdays
from .fakes import Fake
from .memory_help import home  # noqa: F401
from .portfolio_help import flow, parts, waiting
from .research_help import REPORT, do, put, says, world  # noqa: F401
from .test_research_value import made
from .test_screens_events import moved
from .test_screens_events import quiet as calm
from .test_workflow_trades import LONG, NAMES, finished, go, ideas, left, listed
from .test_workflows import web  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAYS = weekdays(coil.DAYS[-1] - timedelta(LONG * 7 // 5 + 10), LONG + 20)
DAYS = [d for d in DAYS if d <= coil.DAYS[-1]][-LONG:]
ONLY_LOOK = ("screen-opportunities", "research-company-deep")

FOUND = {
    # After 3, 6, 9 and 12 months at 40, 20, 20 and 20 parts: -1.8, 16.9, 44.2 and 88.4% make 29.2
    # for COIL, and 15.5% and three times 71% make 48.8 for HAMMER. One of four may pass.
    "COIL": ["Contraction"],
    # 106 after 100 on five times the volume, closing 93% up its range.
    "BURST": ["Momentum burst"],
    # From 200 down to 172 in ten days, then a day that dips to 160 and closes at 171. That day is
    # far wider than those before, which counts as a burst too.
    "HAMMER": ["Relative strength", "Momentum burst", "Exhaustion hammer"],
}


@pytest.mark.parametrize("name", ONLY_LOOK)
def test_a_workflow_that_looks_changes_nothing_and_asks_for_nothing(name) -> None:
    from finbuzz.services.registry import get

    held = ready()[name]
    assert not [s.id for s in held.steps if s.uses == "approve" or get(s.uses).writes]
    # Every step that can fail alone leaves the others standing, up to the one that joins them.
    assert {s.if_missing for s in held.steps if s.id != "shortlist"} == {"skip"}


@pytest.mark.parametrize("market", ["IN", "US"])
def test_opportunities_equal_the_stored_result(db, founder, market) -> None:
    given = {"symbols": NAMES, "market": market, "on": DAYS[-1].isoformat()}
    runs = [
        flow(db, founder, "screen-opportunities", given, data=listed(market, DAYS))
        for _ in range(2)
    ]
    one, two = (parts(r) for r in runs)
    assert one["shortlist"]["data"]["found_by"] == FOUND, left(runs[0])
    assert {k: v["data"] for k, v in one.items()} == {k: v["data"] for k, v in two.items()}
    head = runs[0]["result"]["payload"]["headline"]
    assert head.startswith("3 shares were found by") and "CANSLIM" in head
    assert set(left(runs[0])) == {"canslim"}
    assert runs[0]["result"]["output_class"] == "security_opinion"
    # Nothing was read that came after the day.
    assert runs[0]["result"]["as_of"][:10] <= DAYS[-1].isoformat()


def test_when_no_screen_works_nothing_is_called_empty(db, founder) -> None:
    given = {"symbols": ["NOBODY"], "on": DAYS[-1].isoformat()}
    run = flow(db, founder, "screen-opportunities", given, data=listed("IN", DAYS))
    assert "none of these screens gave a result" in run["reason"]


def _answered(request) -> Reply:
    """A model that answers from the passage that holds the figure."""
    held = json.loads(request.messages[-1]["content"])["passages"]
    [ref] = [p["ref"] for p in held if "38% of revenue" in p["text"]]
    return says(("One customer brings a large part of the revenue.", ref,
                 "Our largest customer accounted for 38% of revenue in FY2025."))  # fmt: skip


@pytest.mark.parametrize("market", ["IN", "US"])
def test_one_company_in_depth_equals_the_stored_result(db, founder, do, put, market) -> None:
    data = made(market=market)
    filing = {"file": put(REPORT, "model"), "symbol": "ALPHA", "published_on": "2025-06-10",
              "company": "Alpha Motors Limited", "market": market}  # fmt: skip
    assert do("research.save_filing", filing, yes=True, data=data)["result"]["payload"]
    given = {"symbol": "ALPHA", "market": market, "known_on": "2025-06-30",
             "peers": ["P1", "P2", "P3"], "question": "Who is the largest customer?"}  # fmt: skip
    run = flow(db, founder, "research-company-deep", given, data=data, groq=Fake(_answered))
    held = parts(run)
    facts = {f["label"]: f["value"] for f in held["company"]["facts"]}
    # Sales 1100 to 1210, profit 100, own money 500, price 20 for each of 100 shares.
    assert facts["Growth of sales"] == pytest.approx(10) and facts["Price on profit"] == 20
    assert facts["Return on owners' money"] == 20
    assert len(held["filings"]["tables"][0]["rows"]) == 1
    table = held["passages"]["tables"][0]
    page = table["columns"].index("Page")
    assert [r[page] for r in table["rows"] if "38% of revenue" in r[0]] == ["2"]
    answer = str(held["answer"]["tables"])
    assert "One customer brings" in answer and "38% of revenue" in answer and "page 2" in answer
    assert left(run)["debate"] == "runs only if debate is yes"
    # Without a model the answer in words is missing, and the passages are still there.
    down = Fake(ProviderError("setup", "not set up"))
    alone = flow(db, founder, "research-company-deep", given, data=data, groq=down, claude=down)
    if alone["result"]:
        assert "answer" in left(alone) and "38% of revenue" in str(parts(alone)["passages"])
    else:
        assert alone["status"] in ("queued", "paused"), alone["reason"]
    early = flow(db, founder, "research-company-deep", {**given, "known_on": "2025-06-09"},
                 data=data, groq=Fake(_answered))  # fmt: skip
    assert "38% of revenue" not in str(early["result"]["payload"])


def test_the_study_of_big_moves_keeps_only_the_lesson_you_write(db, founder, web) -> None:
    days = finished("IN")
    data = listed()
    # Up from 200 to 250 thirty days ago, and it stays there: a rise of 25%, then 0%.
    jump = moved(calm(), 370, 250)[-len(days) :]
    data.bars_of("JUMP", [b.model_copy(update={"day": d}) for b, d in zip(jump, days, strict=True)])
    given = {"symbols": ["JUMP", "QUIET"]}
    run = flow(db, founder, "stockbee-20pct-study-daily", given, data=data)
    held = parts(run)
    assert held["study"]["data"]["moves"] == 1 and "note" not in held
    assert held["study"]["data"]["newest"] == [["JUMP", days[-30].isoformat(), "UP"]]
    assert run["status"] == "done" and left(run) == {"note": "runs only if lesson is given"}

    lesson = {**given, "lesson": "One jump proves nothing"}
    run = flow(db, founder, "stockbee-20pct-study-daily", lesson, data=data)
    [asked] = waiting(db, founder)
    assert "One jump proves nothing" in asked["says"]
    run = go(db, web, founder, run, True, data=data)
    assert run["status"] == "done" and "note" in parts(run)


def test_the_loop_keeps_todays_setups_and_shows_what_came_of_the_older_ones(
    db, founder, web, do
) -> None:
    market = listed()
    asked = {"symbols": NAMES, "pattern": "momentum burst", "lesson": "Wait for the close"}
    run = flow(db, founder, "stockbee-fluency-loop", asked, data=market)
    [question] = waiting(db, founder)
    assert "study" in question["says"]
    run = go(db, web, founder, run, True, True, data=market)
    held = parts(run)
    assert held["keep"]["data"]["fits"] == ["BURST", "HAMMER"]
    # Both are of the last finished day, so nothing came after them yet.
    assert "too young" in held["results"]["headline"] and "note" in held
    assert ideas(db, founder) == []


def test_the_setups_of_the_loop_are_those_of_the_service(do) -> None:
    fake = setups.market.__wrapped__()
    assert setups.kept(do, fake)["data"]["fits"] == ["BURST"]

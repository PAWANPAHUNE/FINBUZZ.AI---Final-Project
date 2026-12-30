"""US dividends against the original script and against the examples of IRS Publication 550."""

# ruff: noqa: F811
from __future__ import annotations

import itertools
from datetime import date as D
from datetime import timedelta

import pytest

from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import advance
from finbuzz.services.income import review, sop, us_tax
from finbuzz.workflows import engine
from finbuzz.workflows.library import ready

from .fake_data import FakeData
from .fakes import Fake
from .original_scripts import original
from .service_help import run_capability
from .test_dividend_edges import company as sound
from .test_income_review import TODAY, company
from .test_workflows import web  # noqa: F401

RESULTS = {
    "qualified_likely": us_tax.QUALIFIED, "ordinary_likely": us_tax.ORDINARY,
    "assumption_required": us_tax.OPEN, "out_of_scope_mlp": us_tax.OUTSIDE,
}  # fmt: skip
SUITS = {
    "tax_advantaged_preferred": us_tax.SHELTERED, "taxable_preferred": us_tax.TAXABLE,
    "case_by_case": us_tax.EACH,
}  # fmt: skip


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    for module in (review, sop, us_tax):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def ask(db, founder, holdings):
    run = run_capability(db, founder, "income.us_tax", {"holdings": holdings},
                         data=FakeData(today=TODAY))  # fmt: skip
    return run["result"], run["reason"]


def test_every_case_of_the_original_script_gives_the_same(db, founder):
    """But for one: the original asks more than 90 days of every preferred stock. Publication 550
    does so only "if the dividends are due to periods totaling more than 366 days", so 61 to 90
    days stay open here until someone says how long one dividend covers."""
    script = original("kanchi-dividend-us-tax-accounting", "build_tax_planning_sheet")
    cases = list(itertools.product(("stock", "reit", "bdc", "mlp"), ("common", "preferred"),
                                   (None, 0, 60, 61, 90, 91, 181)))  # fmt: skip
    theirs = [
        script.classify_holding({"ticker": "AAA", "instrument_type": kind, "security_type": sort,
                                 "hold_days_in_window": days})
        for kind, sort, days in cases
    ]  # fmt: skip
    mine, _ = ask(db, founder, [
        {"symbol": f"A{n}", "kind": kind, "preferred": sort == "preferred", "days": days}
        for n, (kind, sort, days) in enumerate(cases)
    ])  # fmt: skip
    got = [(r["result"], r["suits"]) for r in mine["payload"]["data"]["holdings"]]
    asked = [kind == "stock" and sort == "preferred" and days in (61, 90)
             for kind, sort, days in cases]  # fmt: skip
    assert sum(asked) == 2
    assert got == [
        (us_tax.OPEN if ask else RESULTS[t.classification], SUITS[t.location_hint])
        for t, ask in zip(theirs, asked, strict=True)
    ]


@pytest.mark.parametrize(("bought", "sold", "result"), [
    ("2025-07-07", "2025-08-08", us_tax.ORDINARY),
    ("2025-07-11", "2025-09-12", us_tax.QUALIFIED),
])  # fmt: skip
def test_the_examples_of_the_tax_office(db, founder, bought, sold, result):
    line = f"XYZ, stock, taxable, bought: {bought}, sold: {sold}, ex_day: 2025-07-14"
    found, _ = ask(db, founder, line)
    assert found["payload"]["data"]["holdings"][0]["result"] == result


def test_days_are_counted_from_the_day_after_and_an_open_window_is_said(db, founder):
    # Bought 1 December, ex-day 10 December, held on: 2 to 24 December are 23 days.
    found, _ = ask(db, founder, "XYZ, stock, taxable, bought: 2026-12-01, ex_day: 2026-12-10")
    row = found["payload"]["data"]["holdings"][0]
    assert (row["days"], row["may_change"]) == (23, True)
    assert found["status"] == "partial"
    _, reason = ask(db, founder, "XYZ, stock, taxable, bought: 2026-12-10, ex_day: 2026-12-10")
    assert "did not own it on the ex-day" in reason


def go(db, user, given: dict, data) -> dict:
    run_id = engine.start(db, user, ready()["income-dividend-weekly"], given)
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, user.tenant_id, run_id, models, lambda run: engine.carry(run, data))
    return runs.read(db, user, run_id)


@pytest.fixture
def world():
    made = FakeData(today=TODAY)
    company(made, "GOOD")
    return made


def test_the_weekly_flow_ends_without_an_idea_when_nothing_passes(db, founder, world):
    flow = ready()["income-dividend-weekly"]
    assert flow.check() == []
    run = go(db, founder, {"symbols": ["GOOD"]}, world)
    assert run["status"] == "done", run["reason"]
    names = {p["step"] for p in run["result"]["payload"]["parts"]}
    assert "five_steps" in names and "keep" not in names


def test_a_share_that_passes_waits_for_a_yes_before_it_is_kept(db, web, founder, world):
    given = {"symbols": ["GOOD"], "looked_up": "GOOD, none, none", "holdings": "GOOD, 10",
             "aim": "growth first"}  # fmt: skip
    run = go(db, founder, given, world)
    assert run["status"] == "paused" and "yes or no" in run["reason"]
    with db.space(founder.tenant_id) as conn:
        (waiting,) = approvals.waiting(conn)
        assert not conn.execute("SELECT 1 FROM theses").fetchall()
    assert approvals.decide(web, founder, waiting["id"], True)
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, founder.tenant_id, run["id"], models, lambda run: engine.carry(run, world))
    done = runs.read(db, founder, run["id"])
    kept = next(p for p in done["result"]["payload"]["parts"] if p["step"] == "keep")
    assert [i["symbol"] for i in kept["data"]["ideas"]] == ["GOOD"]


def test_a_share_that_waits_is_not_kept_again_the_next_week(db, web, founder, world, monkeypatch):
    given = {"symbols": ["GOOD"], "looked_up": "GOOD, none, none", "aim": "growth first"}

    def week(day):
        for module in (review, sop, us_tax):
            monkeypatch.setattr(module, "local_day", lambda market: day)
        run = go(db, founder, given, world)
        with db.space(founder.tenant_id) as conn:
            (waiting,) = approvals.waiting(conn)
        assert approvals.decide(web, founder, waiting["id"], True)
        models = {"groq": Fake("no"), "claude": Fake("no")}
        advance(db, founder.tenant_id, run["id"], models, lambda run: engine.carry(run, world))
        done = runs.read(db, founder, run["id"])["result"]
        return next(p for p in done["payload"]["parts"] if p["step"] == "keep")["headline"]

    assert week(TODAY - timedelta(7)).startswith("1 new ideas saved; 0")
    assert week(TODAY).startswith("0 new ideas saved; 1")


def test_a_special_dividend_and_the_market_reach_the_weekly_flow(db, founder):
    paid = [(D(y, 7, 10), a) for y, a in zip(range(2020, 2027), (6, 6.5, 7, 7.5, 8, 8.5, 9),
                                             strict=True)]  # fmt: skip
    world = sound(FakeData(today=TODAY), "GOOD", [*paid, (D(2024, 1, 16), 40)], market="US")
    given = {"symbols": ["GOOD"], "market": "US", "aim": "growth first"}
    told = {"specials": "GOOD, 2024-01-16"}
    read = {"looked_up": "GOOD, none, none"}

    def verdict(given):
        done = go(db, founder, given, world)["result"]
        assert done["market"] == "US"
        steps = next(p for p in done["payload"]["parts"] if p["step"] == "five_steps")
        return steps["data"]["results"][0]["verdict"]

    assert verdict(given | read) == "fails"  # 47.5 dollars in 2024 and 8.5 in 2025
    assert verdict(given | told) == "look closer"
    # Everything is known: it passes and waits for a yes.
    assert go(db, founder, given | told | read, world)["status"] == "paused"

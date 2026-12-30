"""Scenarios for a headline: the event by words, shares of chance by arithmetic, and a review."""

from __future__ import annotations

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.finance.scenarios import SIGNS, chances, events, fitting

from .fake_data import FakeData
from .fakes import Fake
from .service_help import run_capability
from .test_market_breadth import answer
from .test_studio import form

HEADLINES = {
    "RBI cuts repo rate by 25 basis points": "rate_cut",
    "RBI raises repo rate in surprise move": "rate_hike",
    "Brent crude jumps after OPEC output cut": "oil_up",
    "Oil plunges on fears of weak demand": "oil_down",
    "Rupee slides to record low against dollar": "rupee_weak",
    "US announces 25% tariff on Indian goods": "tariffs",
    "IMD forecasts below-normal monsoon": "weak_monsoon",
    "Budget raises railway capex": "state_spending",
    "GST council cuts tax on small cars": "tax_cut",
    "SEBI curbs weekly index options": "tighter_rules",
    "US recession fears grow after job losses": "us_slowdown",
}


@pytest.mark.parametrize("headline", HEADLINES)
def test_a_headline_leads_to_its_event(headline: str) -> None:
    assert fitting(headline) == [HEADLINES[headline]]


@pytest.mark.parametrize("headline", [
    "RBI rules out a rate cut", "RBI unlikely to cut repo rate", "No rate cut from RBI this year",
    "Shares end flat", "RBI keeps repo rate unchanged",
])  # fmt: skip
def test_a_headline_that_denies_or_says_nothing_fits_no_event(headline: str) -> None:
    assert fitting(headline) == []


def test_every_event_is_whole() -> None:
    for key, event in events().items():
        assert {row.order for row in event.sectors} >= {1, 2, 3}, key
        assert any(row.order == 0 for row in event.sectors) or key in ("tighter_rules", "ai_shift")
        assert {"+", "-"} <= {sign[0] for r in event.sectors for sign in (r.usual, r.good, r.bad)}
        for row in event.sectors:
            assert {row.usual, row.good, row.bad} <= set(SIGNS), (key, row.name)
            assert SIGNS[row.good] >= SIGNS[row.bad] or row.name in (
                "Gold", "Defence", "Software exporters", "Oil producers", "Government bonds",
                "Power and utilities",
            ), (key, row.name)  # fmt: skip


def test_the_chance_of_a_gain_is_the_sum_of_its_scenarios() -> None:
    lender = next(r for r in events()["rate_cut"].sectors if r.name.startswith("Lenders"))
    assert chances(lender, (55, 20, 25)) == (75, 25)
    software = next(r for r in events()["rate_cut"].sectors if r.name.startswith("Software"))
    assert chances(software, (55, 20, 25)) == (25, 0)


def go(db: Database, user: User, name: str = "macro.scenarios", *, claude: Fake | None = None,
       data: FakeData | None = None, **given: object) -> dict:  # fmt: skip
    given = {"headline": "RBI cuts repo rate by 25 basis points", **given}
    return run_capability(db, user, name, given, data=data or FakeData(), claude=claude)


def test_the_three_scenarios_carry_the_chances_of_the_user(db: Database, founder: User) -> None:
    found = answer(go(db, founder, usual=60, good=10, bad=30))
    rows = next(t["rows"] for t in found["tables"] if t["title"] == "Three ways it can go")
    assert [r[1] for r in rows] == [60, 10, 30]
    sectors = next(t["rows"] for t in found["tables"] if t["title"] == "Sectors")
    lender = next(r for r in sectors if r[0].startswith("Lenders"))
    assert lender[-3:-1] == [70, 30]
    assert "your" in " ".join(found["notes"]).lower()


def test_chances_that_do_not_make_a_hundred_are_refused(db: Database, founder: User) -> None:
    with pytest.raises(ValueError, match="100"):
        go(db, founder, usual=60, good=30, bad=30)


def test_an_unclear_headline_asks_for_the_event(db: Database, founder: User) -> None:
    run = go(db, founder, headline="Shares end flat")
    assert run["result"]["status"] == "not_evaluable"
    chosen = answer(go(db, founder, headline="Shares end flat", event="war"))
    assert chosen["data"]["event"] == "war"


def test_without_news_the_gap_is_said_and_nothing_is_made_up(db: Database, founder: User) -> None:
    found = answer(go(db, founder, with_news=True))
    assert any("No news" in n for n in found["notes"])
    assert not any(t["title"] == "News of two weeks" for t in found["tables"])


def problems(run: dict) -> str:
    return str(next(t["rows"] for t in answer(run)["tables"] if t["title"] == "What to look at"))


def test_the_review_sees_lazy_and_rosy_chances(db: Database, founder: User) -> None:
    review = "macro.scenario_review"
    assert "same chance" in problems(go(db, founder, review, usual=60, good=20, bad=20))
    assert "too rosy" in problems(go(db, founder, review, usual=55, good=35, bad=10))
    assert "too sure" in problems(go(db, founder, review, usual=80, good=5, bad=15))
    calm = problems(go(db, founder, review, usual=55, good=20, bad=25))
    assert "too " not in calm and "same chance" not in calm
    assert "Metals and mining" in calm


def test_a_reader_may_add_a_view_but_no_figure(db: Database, founder: User) -> None:
    said = {"findings": [
        {"problem": "It leaves out how fast banks pass on a cut", "change": "Watch new loans"},
        {"problem": "Growth will be 7.5%", "change": "Raise the good course to 40%"},
    ]}  # fmt: skip
    claude = Fake(form(**said))
    run = go(db, founder, "macro.scenario_review", with_model=True, claude=claude)
    text = problems(run)
    assert "pass on a cut" in text and "7.5" not in text and "40" not in text
    assert any("left out" in n for n in answer(run)["notes"])

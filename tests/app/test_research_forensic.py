# ruff: noqa: F811
"""The accounts check on made-up companies: gaps, banks, dates and bonuses."""

from __future__ import annotations

from datetime import date

import pytest

from .fake_data import LOCAL_ONLY, FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .test_accounts_formulas import BEFORE, LAST, NOW

YEARS = {date(2023, 3, 31): BEFORE, date(2024, 3, 31): LAST, date(2025, 3, 31): NOW}


def company(
    sector: str = "Consumer Cyclical",
    *,
    split: bool = True,
    name: str = "",
    market: str = "IN",
    **more,
) -> FakeData:
    """`split`: the accounts tell short-term from long-term money, as those of a maker do."""
    fake = FakeData(today=date(2025, 7, 1), **more)
    fake.share("ALPHA", sector=sector, days=380, market=market, **({"name": name} if name else {}))
    for end, held in YEARS.items():
        for name, value in held.items():
            if name in ("current_assets", "current_liabilities") and not split:
                continue
            fake.figure("ALPHA", name, end, value, known_on=date(end.year, 5, 30),
                        unit="shares" if name == "shares" else "INR", market=market)  # fmt: skip
    return fake


def facts(run: dict) -> dict:
    return {f["label"]: f["value"] for f in run["result"]["payload"]["facts"]}


def notes(run: dict) -> list[str]:
    return run["result"]["payload"]["notes"]


def ask(do, fake: FakeData, **more) -> dict:
    return do("research.forensic", {"symbol": "ALPHA", "known_on": "2025-06-30", **more}, data=fake)


def test_the_scores_reach_the_answer(do):
    run = ask(do, company(rights=LOCAL_ONLY))
    held = facts(run)
    assert held["Piotroski tests passed"] == 8 and held["Altman Z'' says"] == "safe"
    assert held["Altman Z''"] == 4.23
    assert run["result"]["output_class"] == "security_opinion"


def test_a_year_that_was_not_public_yet_is_not_used(do):
    run = ask(do, company(), known_on="2025-05-29")
    assert "Mar 2024" in run["result"]["payload"]["headline"]
    assert run["result"]["status"] == "partial"


@pytest.mark.parametrize(
    ("sector", "says"), [("Financial Services", "bank"), ("", "no source names its business")]
)
def test_banks_and_unknown_companies_get_no_score(do, sector, says):
    run = ask(do, company(sector, split=False))
    assert run["result"]["payload"] is None and says in run["reason"]


def test_your_word_does_not_make_a_bank_something_else(do):
    assert ask(do, company("Financial Services"), not_finance=True)["result"]["payload"] is None
    unknown = company("", split=False)
    assert "Not finance" in ask(do, unknown)["reason"], "the name of the box in the form"
    assert ask(do, unknown, not_finance=True)["result"]["payload"]


def test_the_accounts_show_that_it_is_no_bank_and_the_answer_says_so(do):
    run = ask(do, company(""))
    assert facts(run)["Piotroski tests passed"] == 8
    assert any(n.startswith("No source names the business") for n in notes(run))
    assert not any(n.startswith("No source names") for n in notes(ask(do, company())))


@pytest.mark.parametrize("name", ["Jio Financial Services Ltd.", "Tata Capital Ltd.", "Yes Bank"])
def test_a_lender_whose_accounts_have_the_split_is_known_by_its_name(do, name):
    # Seen with real accounts: the source gives JIOFIN short-term money like a maker's.
    assert "bank, insurer" in ask(do, company("", name=name))["reason"]


def test_a_name_that_only_sounds_like_a_bank_can_be_put_right(do):
    # Oracle Financial Services Software makes programs.
    fake = company("", name="Oracle Financial Services Software Ltd.")
    assert "its name looks like" in ask(do, fake)["reason"]
    assert ask(do, fake, not_finance=True)["result"]["payload"]


def test_the_form_of_accounts_says_nothing_about_an_american_company(do):
    run = ask(do, company("", market="US"), market="US")
    assert "no source names its business" in run["reason"]


def test_a_bonus_is_not_an_issue_of_new_shares(do):
    fake = company()
    fake.bonus("ALPHA", date(2024, 9, 2), 2)
    fake.figure("ALPHA", "shares", date(2025, 3, 31), 200, known_on=date(2025, 5, 31),
                unit="shares")  # fmt: skip
    held = {r[0]: r[1] for r in rows(ask(do, fake), "Piotroski")}
    assert held["No new shares"] == "passed"


def test_a_missing_figure_can_come_from_you_and_is_named(do):
    fake = company()
    fake._figures = [f for f in fake._figures if f[2].name != "retained_earnings"]
    run = ask(do, fake)
    assert facts(run)["Altman Z''"] == "not scored"
    assert facts(run)["Missing for Altman Z''"] == "retained earnings"
    own = "Retained earnings, FY2025, 300"
    run = ask(do, fake, figures=own)
    assert facts(run)["Altman Z''"] == 4.23
    assert any("From you" in n for n in run["result"]["payload"]["notes"])

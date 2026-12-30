# ruff: noqa: F811
"""The company report: figures by hand, and every part that is missing is named."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .test_research_forensic import facts
from .test_research_value import ASK, in_dollars, made

LEFT = "Not done and why"


def test_figures_by_hand_and_the_missing_parts_by_name(do):
    ask = {**ASK, "known_on": "2025-06-27", "peers": ["P1", "P4", "NOPE"]}
    run = do("research.company", ask, data=made())
    found = facts(run)
    # Sales 1100 to 1210; profit 100; own money 500; debt 50; price 20 x 100 shares.
    assert found["Growth of sales"] == pytest.approx(10)
    assert found["Net profit kept from sales"] == pytest.approx(8.3)
    assert found["Return on owners' money"] == 20 and found["Debt on owners' money"] == 0.1
    assert found["Value of the whole company"] == 2000 and found["Price on profit"] == 20
    left = dict(rows(run, LEFT))
    assert {"Your saved filings", "Comparison with NOPE"} <= left.keys()
    beside = {r[0]: r for r in rows(run, "Beside similar companies")}
    assert beside["P1"][6] == 10 and beside["P4"][6] is None
    assert run["result"]["status"] == "partial"
    assert run["result"]["output_class"] == "security_opinion"
    charts = [c["title"] for c in run["result"]["payload"]["charts"]]
    assert charts == ["One candle for each day", "Sales and net profit"]


def test_a_figure_published_later_is_not_in_the_report(do):
    fake = made()
    fake.figure("ALPHA", "net_profit", date(2025, 3, 31), 900, known_on=date(2025, 6, 30))
    before = do("research.company", {**ASK, "known_on": "2025-06-29"}, data=fake)
    assert facts(before)["Return on owners' money"] == 20


def test_a_bank_gets_a_report_without_scores(do):
    run = do("research.company", ASK, data=made(sector="Financial Services"))
    left = dict(rows(run, LEFT))
    assert "bank, insurer" in left["Accounts check"] and "Fair value range" in left
    assert facts(run)["Return on owners' money"] == 20


def test_a_company_with_dollar_accounts_has_a_price_on_profit(do):
    run = do("research.company", {**ASK, "known_on": "2025-06-27"}, data=in_dollars())
    found = facts(run)
    assert found["Value of the whole company"] == 2000 and found["Price on profit"] == 20
    # The years stay as the company reports them.
    assert rows(run, "Year by year")[0][1] == 0 and "in million USD" in str(run["result"])
    assert "Fair value range" not in dict(rows(run, LEFT))


def test_events_ahead_and_news_stand_in_the_report(do):
    fake = made()
    fake.event(
        "results",
        date(2025, 7, 18),
        "Results of the first quarter",
        "ALPHA",
        known_on=date(2025, 6, 20),
    )
    fake.headline("ALPHA wins an order of Rs 500 crore", datetime(2025, 6, 26, 9, tzinfo=UTC),
                  "ALPHA")  # fmt: skip
    run = do("research.company", ASK, data=fake)
    assert "News and events" not in dict(rows(run, LEFT))
    assert [str(r[0]) for r in rows(run, "Ahead")] == ["2025-07-18"]
    assert len(rows(run, "Lately")) == 1


def test_your_word_that_it_is_no_lender_reaches_the_accounts_check(do):
    fake = made(sector="")
    fake.figure("ALPHA", "total_assets", date(2025, 3, 31), 900, known_on=date(2025, 5, 30))
    left = dict(rows(do("research.company", ASK, data=fake), LEFT))
    assert "Not finance" in left["Accounts check"]
    told = do("research.company", {**ASK, "not_finance": True}, data=fake)
    assert "Accounts check" not in dict(rows(told, LEFT))


def test_the_business_comes_from_a_sector_index_when_nobody_names_it(do):
    fake = made(sector="")
    assert facts(do("research.company", ASK, data=fake))["Business"] is None
    fake.index("NIFTYIT", ["ALPHA"], since=date(2020, 1, 1))
    assert facts(do("research.company", ASK, data=fake))["Business"] == "Information Technology"


def test_events_that_no_source_has_are_not_called_none(do):
    fake = made()
    fake.headline("ALPHA wins an order of Rs 500 crore", datetime(2025, 6, 26, 9, tzinfo=UTC),
                  "ALPHA")  # fmt: skip
    run = do("research.company", ASK, data=fake)
    assert "Dates ahead are missing" in dict(rows(run, LEFT))["News and events"]
    assert "News and events" not in dict(rows(run, "The parts of this report"))
    assert len(rows(run, "Lately")) == 1


def test_a_report_in_dollars_says_which_part_is_in_which_money(do):
    notes = do("research.company", ASK, data=in_dollars())["result"]["payload"]["notes"]
    assert any("table and the chart of the years are in million USD" in n for n in notes)
    assert any(
        n.startswith("The accounts are in USD. To set them against the price") for n in notes
    )

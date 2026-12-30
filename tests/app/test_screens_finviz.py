# ruff: noqa: F811
"""The original only opens a page of an American website. Here each of its filter groups and ready
sets has its place in Finbuzz, or the reason why it has none."""

from __future__ import annotations

import re
from datetime import date
from typing import get_args

import pytest

from finbuzz import upstream
from finbuzz.services.screens import filter as screen
from finbuzz.services.screens import ready
from finbuzz.services.screens.measures import MEASURES

from .fake_data import FakeData, weekdays
from .research_help import do, rows, world  # noqa: F401

START = date(2024, 4, 1)
DAYS = weekdays(START, 300)
# Group of the original: measures of ours, or in words where it is or why it is nowhere.
OTHER: dict[str, set[str] | str] = {
    "exch_": "the market is a field of its own", "idx_": "the list is a field of its own",
    "sec_": "a rule: sector is", "geo_": "India or the United States is a field",
    "ind_": "a rule: industry is",
    "earningsdate_": "the calendar of results is a service of its own",
    "cap_": {"market_cap_crore"}, "ipodate_": {"years_listed"},
    "fa_pe_": {"pe"}, "fa_peg_": {"peg"}, "fa_ps_": {"ps"}, "fa_pb_": {"pb"}, "fa_pc_": {"p_cash"},
    "fa_pfcf_": {"p_fcf"}, "fa_evebitda_": {"ev_ebitda"}, "fa_evsales_": {"ev_sales"},
    "fa_div_": {"dividend_yield"}, "fa_divgrowth_": {"dividend_growth", "dividend_growth_3y"},
    "fa_payoutratio_": {"payout"},
    "EPS Growth": {"eps_growth", "eps_growth_quarter", "profit_growth_3y"},
    "Sales Growth": {"revenue_growth", "revenue_growth_quarter", "revenue_growth_3y"},
    "Profitability": {"roe", "roa", "roce"},
    "Margins": {"gross_margin", "operating_margin", "net_margin"},
    "Debt & Liquidity": {"debt_to_equity", "long_debt_to_equity", "current_ratio", "quick_ratio"},
    "ta_rsi_": {"rsi"}, "ta_sma20_": {"above_20_days", "above_50_days", "above_200_days"},
    "ta_change_": {"price_change_1d"}, "ta_changeopen_": {"change_from_open"},
    "ta_highlow52w_": {"below_high_1y", "above_low_1y"},
    "ta_highlow20d_": {"below_high_20", "above_low_20"},
    "ta_highlow50d_": {"below_high_50", "above_low_50"},
    "ta_perf_": {"price_change_1w", "price_change_1m", "price_change_3m", "price_change_6m",
                 "price_change_1y", "price_change_this_year"},
    "ta_perf2_": "the same measures, a second rule", "ta_gap_": {"gap"}, "ta_beta_": {"beta"},
    "ta_volatility_": {"daily_range_1w", "daily_range_1m"},
    "ta_averagetruerange_": {"usual_range"},
    "ta_pattern_": "breakout plans and the chart service look at patterns, one share at a time",
    "ta_candlestick_": "the screen for hammers, others are not looked for",
    "sh_avgvol_": {"average_volume", "turnover_crore"}, "sh_relvol_": {"volume_ratio"},
    "sh_curvol_": {"volume"}, "sh_price_": {"price"}, "sh_outstanding_": {"shares_crore"},
}  # fmt: skip
NOWHERE = {
    "fa_fpe_", "fa_epsrev_", "ta_alltime_", "sh_float_", "sh_short_", "sh_opt_", "sh_insiderown_",
    "sh_insidertrans_", "sh_instown_", "sh_insttrans_", "an_", "targetprice_", "news_date_",
    "theme_", "subtheme_", "etf_return_", "etf_netexpense_", "etf_fundflows_", "etf_assettype_",
    "etf_category_", "etf_sponsor_",
}  # fmt: skip


@pytest.fixture(scope="module")
def reference() -> str:
    return upstream.page("finviz-screener", "references/finviz_screener_filters.md")


def _groups(text: str) -> list[str]:
    """The first code of each heading, or its words when it has none."""
    text = text.split("## Descriptive Filters")[1].split("## Common Screening Recipes")[0]
    made = []
    for line in re.findall(r"^#{2,3} (.+)$", text, re.M):
        if code := re.search(r"`(\w+_)`", line):
            made.append(code[1])
        elif not line.endswith(" Filters"):
            made.append(line.split(" — ")[0])
    return made


def test_every_filter_group_of_the_original_has_its_place(reference):
    groups = [g for g in _groups(reference) if g not in ("fa_", "ta_", "sh_", "etf_")]
    assert len(groups) > 60
    assert set(groups) == OTHER.keys() | NOWHERE
    ours = set().union(*(m for m in OTHER.values() if isinstance(m, set)))
    assert ours <= MEASURES.keys()


def test_what_has_no_place_is_said_to_the_person(do):
    run = do("screens.measures", {}, data=FakeData())
    said = " ".join(run["result"]["payload"]["notes"]).lower()
    for word in ("forecasts", "target prices", "sold short", "insiders", "themes", "news",
                 "highest price of all time", "funds", "float"):  # fmt: skip
        assert word in said, word


def test_every_ready_set_of_the_original_is_here_or_named(reference):
    part = reference.split("## Common Screening Recipes")[1]
    theirs = {}
    for title, body in re.findall(r"^### (.+?) \(.*?\)$(.*?)(?=^### |^## |\Z)", part, re.M | re.S):
        if line := re.search(r"^(?:# URL: )?f=(\S+)$", body, re.M):
            theirs[title] = line[1]
    held = {s.original: s.filters for s in ready.SETS.values()}
    assert len(theirs) == 15
    assert held.items() <= theirs.items()
    assert theirs.keys() - held.keys() == ready.NOT_POSSIBLE.keys()


def test_every_ready_set_can_be_chosen():
    assert {*get_args(screen.FilterInput.model_fields["ready"].annotation)} == {"", *ready.SETS}


@pytest.mark.parametrize("market", ["IN", "US"])
@pytest.mark.parametrize("name", ready.SETS)
def test_a_ready_set_has_a_rule_for_every_filter_of_the_original(name, market):
    held = ready.SETS[name]
    rules = screen.read(held.rules(market))
    theirs = [f for f in held.filters.split(",") if f != "geo_usa"]
    assert len(rules) == len(theirs), (theirs, [str(r) for r in rules])


def test_floors_are_ours_in_india_and_the_originals_in_the_united_states():
    held = ready.SETS["deep value"]
    assert "market value above 2500\n" in held.rules("IN") + "\n"
    # 300 million dollars are 30 crore.
    assert "market value above 30\n" in held.rules("US") + "\n"


@pytest.fixture
def five() -> FakeData:
    """Close 100. Shares in crore, then profit, equity, sales, current assets and liabilities."""
    fake = FakeData(today=date(2025, 7, 1))
    held = {
        "FITS": (100, 1500, 12000, 9000, 300, 100), "DEAR": (100, 900, 12000, 9000, 300, 100),
        "TIGHT": (100, 1500, 12000, 9000, 100, 100), "SMALL": (10, 150, 1200, 900, 300, 100),
        "BOOK": (100, 1500, 8000, 9000, 300, 100),
    }  # fmt: skip
    names = ("shares", "net_profit", "equity", "revenue", "current_assets", "current_liabilities")
    for symbol, values in held.items():
        fake.share(symbol, start=START, closes=[100] * 300, sector="Industrials")
        for name, value in zip(names, values, strict=True):
            fake.figure(symbol, name, date(2025, 3, 31), value * 10**7, known_on=date(2025, 5, 2),
                        unit="shares" if name == "shares" else "INR")  # fmt: skip
    return fake


def test_deep_value_on_five_shares_by_hand(do, five):
    given = {"symbols": ["FITS", "DEAR", "TIGHT", "SMALL", "BOOK"], "on": DAYS[-1].isoformat(),
             "ready": "deep value"}  # fmt: skip
    run = do("screens.filter", given, data=five)
    # Worth 10,000 crore: 6.67 times profit, 0.83 of book, 3 times as many current assets as
    # liabilities. DEAR costs 11.1 times profit, TIGHT has a ratio of 1, SMALL is worth 1,000,
    # BOOK costs 1.25 of book.
    assert run["result"]["payload"]["data"]["fits"] == ["FITS"]
    assert sum(n for _, n in rows(run, "First rule that each other share broke")) == 4
    assert "our choice" in " ".join(run["result"]["payload"]["notes"])


def test_a_ready_set_and_own_rules_count_together(do, five):
    given = {"symbols": ["FITS", "BOOK"], "on": DAYS[-1].isoformat(), "ready": "deep value",
             "rules": "price below 50"}  # fmt: skip
    assert do("screens.filter", given, data=five)["result"]["payload"]["data"]["fits"] == []


def test_a_filter_without_any_rule_is_refused(do, five):
    run = do("screens.filter", {"symbols": ["FITS"], "on": DAYS[-1].isoformat()}, data=five)
    assert run["result"] is None or run["result"]["payload"] is None
    assert "at least one rule" in run["reason"]

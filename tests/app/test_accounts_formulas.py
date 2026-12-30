"""Scores of the accounts against values worked out by hand from the published formulas."""

from __future__ import annotations

import pytest

from finbuzz.finance import accounts

BEFORE = {"total_assets": 800.0}
LAST = {
    "total_assets": 1000.0, "net_profit": 80.0, "operating_cash_flow": 70.0, "revenue": 1000.0,
    "gross_profit": 400.0, "current_assets": 400.0, "current_liabilities": 200.0,
    "long_term_debt": 180.0, "shares": 100.0, "receivables": 100.0, "net_ppe": 500.0,
    "depreciation": 50.0, "sga": 100.0, "ebit": 120.0, "inventory": 80.0, "total_debt": 200.0,
}  # fmt: skip
NOW = {
    "total_assets": 1200.0, "net_profit": 110.0, "operating_cash_flow": 130.0, "revenue": 1200.0,
    "gross_profit": 504.0, "current_assets": 500.0, "current_liabilities": 240.0,
    "long_term_debt": 160.0, "shares": 100.0, "receivables": 150.0, "net_ppe": 580.0,
    "depreciation": 60.0, "sga": 126.0, "ebit": 168.0, "inventory": 90.0, "total_debt": 180.0,
    "retained_earnings": 300.0, "equity": 600.0, "total_liabilities": 600.0,
    "interest_expense": 20.0,
}  # fmt: skip


def test_piotroski_by_hand():
    held = accounts.piotroski(NOW, LAST, BEFORE)
    # Return on opening assets: 110/1000 = 0.11, before 80/800 = 0.10. Cash 130/1000 = 0.13.
    # Debt: 160/1100 against 180/900. Current ratio 2.0833 against 2. Margin 0.42 against 0.40.
    # Turnover: 1200/1000 = 1.2 against 1000/800 = 1.25, the only one that fails.
    assert [t.passed for t in held] == [True] * 8 + [False]
    assert held[2].now == pytest.approx(0.11) and held[2].last == pytest.approx(0.10)
    assert held[4].now == pytest.approx(160 / 1100)


def test_a_missing_figure_is_neither_passed_nor_failed():
    now = {k: v for k, v in NOW.items() if k != "gross_profit"}
    held = {t.name: t for t in accounts.piotroski(now, LAST, BEFORE)}
    margin = held["Gross margin rose"]
    assert margin.passed is None and margin.missing == ("gross profit this year",)
    assert sum(t.passed is None for t in held.values()) == 1


def test_altman_by_hand():
    # 6.56 * 260/1200 + 3.26 * 300/1200 + 6.72 * 168/1200 + 1.05 * 600/600
    score = accounts.altman(NOW)
    assert score.value == pytest.approx(1.42133 + 0.815 + 0.9408 + 1.05, abs=1e-4)
    assert accounts.zone(score.value) == "safe"
    assert accounts.zone(1.1) == "grey" and accounts.zone(1.09) == "distress"


def test_altman_without_kept_profit_has_no_score():
    score = accounts.altman({k: v for k, v in NOW.items() if k != "retained_earnings"})
    assert score.value is None and score.missing == ("retained earnings",)


def test_beneish_by_hand():
    # DSRI 0.125/0.1 = 1.25; GMI 0.40/0.42 = 0.952381; AQI (1-1080/1200)/(1-900/1000) = 1;
    # SGI 1.2; DEPI (50/550)/(60/640) = 0.969697; SGAI 0.105/0.1 = 1.05;
    # TATA (110-130)/1200 = -0.0166667; LVGI (400/1200)/(380/1000) = 0.877193
    by_hand = (-4.84 + 0.92 * 1.25 + 0.528 * 0.952381 + 0.404 + 0.892 * 1.2 + 0.115 * 0.969697
               - 0.172 * 1.05 + 4.679 * -0.0166667 - 0.327 * 0.877193)  # fmt: skip
    assert accounts.beneish(NOW, LAST).value == pytest.approx(by_hand, abs=1e-5)


def test_beneish_says_what_is_missing():
    now = {k: v for k, v in NOW.items() if k != "sga"}
    score = accounts.beneish(now, LAST)
    assert score.value is None and score.missing == ("sga this year",)


def test_one_year_alone_gives_signs_that_could_not_be_checked():
    """As after one saved results page of a company that no other source has."""
    held = accounts.signs([NOW])
    assert held and any(t.passed is None for t in held)
    assert all(t.passed is None for t in accounts.signs([]))


def test_signs():
    held = {t.name: t.passed for t in accounts.signs([LAST, LAST, NOW])}
    # Receivables +50% against sales +20%. Cash of three years: 270 of 270.
    assert held["Receivables did not grow much faster than sales"] is False
    assert held["Profit of three years came in as cash"] is True
    assert held["Profit pays the interest three times"] is True
    two = {t.name: t for t in accounts.signs([LAST, NOW])}
    assert two["Profit of three years came in as cash"].missing == ("three years",)

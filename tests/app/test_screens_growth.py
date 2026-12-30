# ruff: noqa: F811
"""Growing and not dear, on made-up accounts worked out by hand."""

from __future__ import annotations

import json
from datetime import date

import pytest

from finbuzz.services.screens.growth import FIRST_YEAR_DAYS, LIMITS
from finbuzz.upstream import source

from .fake_data import FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, rows, typed, world  # noqa: F401

LAST = date(2025, 11, 28)
ENDS = [date(y, 3, 31) for y in (2022, 2023, 2024, 2025)]
PASS = "Pass by their accounts, fastest growth first"
AHEAD = "With your estimates, if the price stays as many times the profit as today"
OUT, UNSURE = "Do not pass, and why", "Could not be judged"
CRORE = 1e7


def company(
    fake: FakeData, symbol: str, price: float = 200, industry: str = "Pumps", **own
) -> None:
    """Profit per share of 5.79, 7, 8.4 and 10; ten crore shares; all other figures in crore."""
    fake.share(symbol, start=date(2025, 9, 1), closes=[price] * 65, industry=industry,
               sector="Industrials", volume=2_000_000)  # fmt: skip
    held = {
        "net_profit": [57.9, 70, 84, 100], "revenue": [700, 780, 880, 1000],
        "shares": [10, 10, 10, 10], "ebit": [80, 95, 115, 140], "ebitda": [100, 115, 135, 165],
        "equity": [300, 350, 400, 480], "total_debt": [100, 100, 100, 100],
        "cash": [20, 20, 40, 60], "free_cash_flow": [30, 40, 50, 70], **own,
    }  # fmt: skip
    for name, values in held.items():
        for end, value in zip(ENDS, values, strict=True):
            if value is not None:
                fake.figure(symbol, name, end, value * CRORE, known_on=date(end.year, 6, 15))


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    company(fake, "GOOD")
    return fake


def ask(*symbols: str, **more) -> dict:
    return {"symbols": [*symbols], "on": LAST.isoformat(), **more}


def estimates(text: str) -> list[dict]:
    return typed("screens.undervalued_growth", "estimates", text)


def run_it(do, market, *symbols: str, **more) -> dict:
    run = do("screens.undervalued_growth", ask(*symbols, **more), data=market)
    assert run["result"] and run["result"]["payload"], run["reason"]
    return run


def test_the_accounts_by_hand(do, market):
    run = run_it(do, market, "GOOD")
    [row] = rows(run, PASS)
    # Profit per share 10 / 5.79 over three years: 19.98% a year. Sales 1000 / 700: 12.62%.
    assert row[1] == pytest.approx(19.98, abs=0.01) and row[2] == pytest.approx(12.62, abs=0.01)
    # 140 x 75% = 105 on the middle of (480 + 100 - 60) and (400 + 100 - 40): 105 / 490 = 21.43%.
    assert row[3] == pytest.approx(21.43, abs=0.01)
    # The company costs 200 x 10 = 2,000 crore: cash 70 is 3.5%, and (2,000 + 40) / 70 = 29.14.
    assert row[4] == pytest.approx(3.5) and row[5] == pytest.approx(29.14, abs=0.01)
    assert row[6] == pytest.approx(40 / 165, abs=0.01) and row[7] == 0 and row[8] == 20
    # Nobody typed estimates, so nothing is said about the years ahead and the first line says it.
    assert run["result"]["status"] == "partial"
    assert "type the estimates" in run["result"]["payload"]["headline"]
    assert run["result"]["payload"]["data"]["fits"] == []


def test_the_years_ahead_by_hand(do, market):
    box = "GOOD, 2026-03-31, 12, 11.5, 8\nGOOD, 2027-03-31, 14, 13, 8\nGOOD, 2028-03-31, 17, 15, 6"
    run = run_it(do, market, "GOOD", estimates=estimates(box))
    [row] = rows(run, AHEAD)
    # 200 / 12 = 16.67. 17 / 12: 41.67% in two years, 19.02% a year. A fifth less: 13.33%.
    # The lowest estimate: 15 / 12 = 25%.
    assert row[2:7] == [16.67, 19.02, 41.67, 13.33, 25.0]
    assert row[7] == "2028-03-31" and row[8] == 6 and row[9] == "passes"
    assert run["result"]["status"] == "ok"
    assert run["result"]["payload"]["data"]["fits"] == ["GOOD"]


@pytest.mark.parametrize(("lines", "says"), [
    ("GOOD, 2026-03-31, 12, 11, 8\nGOOD, 2028-03-31, 15, 14, 8", "growth alone brings 25%"),
    ("GOOD, 2026-03-31, 12, 11, 8\nGOOD, 2028-03-31, 17, 13, 8", "lowest estimate 8%"),
    ("GOOD, 2026-03-31, 12, 11, 8\nGOOD, 2028-03-31, 17, 15, 2", "only 2 analysts"),
    ("GOOD, 2026-03-31, 9, 8, 8\nGOOD, 2028-03-31, 12, 11, 8", "22.2 times this year's profit"),
    ("GOOD, 2027-03-31, 12, 11, 8\nGOOD, 2028-03-31, 17, 15, 8", "running financial year"),
    ("GOOD, 2026-03-31, 12, 11, 8", "one or two years after"),
])  # fmt: skip
def test_each_limit_of_the_years_ahead(do, market, lines, says):
    run = run_it(do, market, "GOOD", estimates=estimates(lines))
    assert says in rows(run, AHEAD)[0][9]
    assert run["result"]["payload"]["data"]["fits"] == []


@pytest.mark.parametrize(("own", "says"), [
    ({"net_profit": [90, 93, 96, 100]}, "growth of profit per share 3.6%"),
    ({"net_profit": [57.9, 70, 84, -5]}, "no profit last year"),
    ({"ebit": [20, 20, 25, 30]}, "return on capital 4.6%"),
    ({"total_debt": [100, 100, 100, 700]}, "net debt on yearly profit"),
    ({"shares": [6, 7, 8, 10], "net_profit": [30, 45, 70, 100]}, "new shares a year 18.6%"),
    ({"free_cash_flow": [30, 40, 50, -10]}, "left no cash"),
    ({"free_cash_flow": [30, 40, 50, 40]}, "whole price on cash left 51.0 times"),
])  # fmt: skip
def test_each_limit_of_the_accounts(do, market, own, says):
    company(market, "BAD", **own)
    run = run_it(do, market, "GOOD", "BAD")
    [row] = rows(run, OUT)
    assert row[0] == "BAD" and says in row[1]
    assert [r[0] for r in rows(run, PASS)] == ["GOOD"]


def test_little_cash_is_enough_when_the_whole_business_is_cheap(do, market):
    """The two ways of the original: 3% of the price, or 30 times the cash."""
    company(market, "CASHRICH", free_cash_flow=[30, 40, 50, 55], cash=[20, 20, 300, 500],
            equity=[300, 350, 700, 900])  # fmt: skip
    run = run_it(do, market, "CASHRICH")
    # 55 / 2,000 = 2.75%, but (2,000 + 100 - 500) / 55 = 29.09.
    [row] = rows(run, PASS)
    assert row[4] == 2.75 and row[5] == 29.09


def test_what_is_missing_is_named_and_not_called_a_fault(do, market):
    company(market, "GAPS", ebit=[None] * 4)
    company(market, "BANK", industry="Private sector bank")
    run = run_it(do, market, "GOOD", "GAPS", "BANK")
    [row] = rows(run, UNSURE)
    assert row[0] == "GAPS" and "return on capital: no ebit" in row[1]
    [left] = rows(run, "Left out and why")
    assert left[0] == "BANK" and "finance company" in left[1]
    assert "1 could not be judged" in run["result"]["payload"]["headline"]


def test_a_report_published_later_is_not_used(do, market):
    market.figure("GOOD", "net_profit", date(2025, 3, 31), 900 * CRORE, known_on=date(2025, 11, 30))
    assert rows(run_it(do, market, "GOOD"), PASS)[0][8] == 20


def test_a_split_since_the_report_changes_nothing(do, market):
    before = rows(run_it(do, market, "GOOD"), PASS)
    market.split("GOOD", date(2025, 11, 3), 5)
    assert rows(run_it(do, market, "GOOD"), PASS) == before


@pytest.mark.parametrize(("box", "says"), [
    ("GOOD, 2026-03-31, 12, 13, 8", "above the average"),
    ("GOOD, 2026-03-31, 12, 11, 8\nGOOD, 2026-03-31, 13, 12, 8", "two lines"),
    ("OTHER, 2026-03-31, 12, 11, 8", "does not have OTHER"),
])  # fmt: skip
def test_estimates_that_cannot_be_meant_are_refused(do, market, box, says):
    run = do("screens.undervalued_growth", ask("GOOD", estimates=estimates(box)), data=market)
    assert (run["result"] or {}).get("payload") is None and says in run["reason"]


@pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here")
def test_the_limits_are_those_of_the_original():
    folder = source.HOME / "skills/us-undervalued-growth-screener/assets"
    own = json.loads((folder / "screening-config.example.json").read_text(encoding="utf-8"))
    names = {
        "growth": "minimum_per_share_growth_pct", "near": "near_miss_min_per_share_growth_pct",
        "sales": "minimum_revenue_growth_pct", "roic": "minimum_roic_pct_for_eligible",
        "debt": "maximum_net_debt_to_ebitda_for_eligible",
        "dilution": "maximum_dilution_pct_for_eligible",
        "cash_yield": "minimum_sbc_adjusted_fcf_yield_pct_for_eligible",
        "ev_to_cash": "maximum_ev_to_fcf_for_eligible", "multiple": "preferred_forward_pe",
        "fast_multiple": "high_growth_exception_max_forward_pe",
        "fast": "high_growth_exception_growth_pct",
        "upside": "minimum_constant_multiple_upside_pct",
        "low_upside": "minimum_low_case_upside_pct_for_eligible",
        "contraction": "multiple_contraction_pct",
        "analysts": "minimum_analyst_count_for_ranked_horizon",
    }  # fmt: skip
    assert {k: own[v] for k, v in names.items()} == vars(LIMITS)
    assert own["maximum_fy1_horizon_days"] == FIRST_YEAR_DAYS

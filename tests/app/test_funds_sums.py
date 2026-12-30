"""Fund formulas against sums done by hand."""

from __future__ import annotations

from datetime import date as D

import pandas as pd
import pytest

from finbuzz.finance import funds


def line(days, values):
    return pd.Series(values, index=pd.DatetimeIndex(days), dtype=float)


@pytest.mark.parametrize(
    ("name", "plan", "option"),
    [
        ("Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "direct", "growth"),
        ("SBI Bluechip Fund-REGULAR PLAN GROWTH", "regular", "growth"),
        ("HDFC Flexi Cap Fund - Growth Plan", "", "growth"),
        ("Axis Bluechip Fund - Direct Plan - IDCW", "direct", "payout"),
        ("ABC Fund - Dividend Reinvestment", "", "payout"),
        ("ICICI Prudential Dividend Yield Equity Fund Direct Plan Growth Option", "direct",
         "growth"),
        ("Nippon India Growth Fund - Income Distribution cum capital withdrawal option", "",
         "payout"),
        ("Nippon India ETF Nifty 50 BeES", "", ""),
    ],
)  # fmt: skip
def test_what_the_name_of_a_plan_says(name, plan, option):
    said = funds.read_name(name)
    assert (said.plan, said.option) == (plan, option)


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("SBI Bluechip Fund-REGULAR PLAN GROWTH", "SBI BLUE CHIP FUND - Direct Plan - Growth",
         True),
        ("HDFC Flexi Cap Fund - Growth", "HDFC Mid Cap Fund - Direct Plan - Growth", False),
        ("Nippon India Growth Fund - Growth", "Nippon India Fund - Direct - Growth", False),
        ("ABC Dividend Yield Fund - Growth", "ABC Fund - Direct - Growth", False),
    ],
)  # fmt: skip
def test_two_plans_of_one_fund(one, other, same):
    assert (funds.read_name(one).base == funds.read_name(other).base) is same


def test_monthly_payments_by_hand():
    """100 on 1 January at 10, on 1 February at 20 and on 1 March at 25: 10 + 5 + 4 = 19 units.
    On 1 April one is worth 30, so 300 became 570. No payment is made on the last day."""
    values = line([D(2024, 1, 1), D(2024, 2, 1), D(2024, 3, 1), D(2024, 4, 1)], [10, 20, 25, 30])
    put = funds.monthly(values, 100)
    assert (put.paid, put.units, put.worth) == (300, 19, 570)
    assert funds.at_once(values, 300) == 900


def test_a_payment_on_a_day_without_a_value_gets_the_next_one():
    days = [D(2024, 1, 31), D(2024, 3, 1), D(2024, 4, 1), D(2024, 4, 30), D(2024, 5, 2)]
    put = funds.monthly(line(days, [10, 10, 20, 25, 50]), 100)
    # 31 January; 29 February -> 1 March; 31 March -> 1 April; 30 April.
    assert put.days == tuple(days[:4])
    assert put.units == 10 + 10 + 5 + 4


def test_windows_of_one_year_compare_all_at_once_with_monthly():
    """A value that only rises: all at once always wins. One that only falls: never."""
    days = pd.date_range("2020-01-01", "2023-01-01", freq="D")
    up = pd.Series([100 + n for n in range(len(days))], index=days, dtype=float)
    assert funds.once_wins(up, 1).share == 1
    assert funds.once_wins(1e6 / up, 1).share == 0
    assert funds.once_wins(up, 5) is None


def test_a_jump_is_named_and_not_taken_for_a_return():
    values = line([D(2024, 1, 1), D(2024, 1, 2), D(2024, 1, 3)], [100, 10, 10.1])
    assert funds.jump(values) == (D(2024, 1, 2), 100, 10)
    assert funds.jump(line([D(2024, 1, 1), D(2024, 1, 2)], [100, 88])) is None


def test_how_closely_a_fund_follows():
    """The fund loses a tenth of a percent of its index each day in every second day."""
    days = pd.date_range("2024-01-01", periods=5, freq="D")
    index = pd.Series([100.0, 110, 121, 133.1, 146.41], index=days)
    fund = pd.Series([10.0, 11, 12.1, 13.31, 14.641], index=days)
    found = funds.follow(fund, index, least=5)
    assert found.error == pytest.approx(0, abs=1e-12) and found.gap == pytest.approx(0, abs=1e-9)
    behind = funds.follow(pd.Series([10.0, 10.9, 12.0, 13.2, 14.5], index=days), index, least=5)
    assert behind.gap < 0 and behind.error > 0
    with pytest.raises(ValueError, match="days"):
        funds.follow(fund, index, least=6)


def test_overlap_is_the_smaller_part_of_each_share():
    one, other = {"INFY": 10, "TCS": 5, "ITC": 85}, {"INFY": 4, "TCS": 9, "SBIN": 87}
    shared, rows = funds.overlap(one, other)
    assert shared == 4 + 5
    assert rows == [("TCS", 5, 9, 5), ("INFY", 10, 4, 4)]


def test_money_in_gold_bonds_by_hand():
    """Bought at 9,000 a gram, issued at 5,000, two years left, gold flat at 10,000. Interest of
    2.5% of 5,000 is 125 a year in four halves of 62.5, then 10,000 back."""
    flows = funds.bond_flows(D(2026, 1, 1), D(2028, 1, 1), 5000, 9000, 10_000, 2.5)
    assert flows[0] == (D(2026, 1, 1), -9000)
    assert [m for _, m in flows[1:-1]] == [62.5] * 3
    assert flows[-1] == (D(2028, 1, 1), 10_062.5)

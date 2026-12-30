"""Dividend sums by hand."""

from datetime import date as D
from fractions import Fraction as F

import pytest

from finbuzz.finance import dividends as dv
from finbuzz.finance.dividends import Paid


def paid(*rows):
    return [Paid(D.fromisoformat(d), F(str(a))) for d, a in rows]


def test_a_dividend_before_a_bonus_counts_half_and_on_its_day_in_full():
    rows = dv.in_todays_shares(
        paid(("2024-06-03", 5), ("2023-06-01", 9), ("2024-07-01", 5)), [(D(2024, 6, 3), F(2))]
    )
    assert [(p.day.year, p.amount) for p in rows] == [(2023, F(9, 2)), (2024, 5), (2024, 5)]


def test_an_indian_year_runs_from_april():
    rows = paid(("2024-03-28", 1), ("2024-04-01", 2), ("2025-01-10", 3))
    assert dv.by_year(rows, 4) == {2023: 1, 2024: 5}
    assert dv.by_year(rows, 1) == {2024: 3, 2025: 3}


def test_growth_over_three_years():
    assert dv.growth(F(8), F("10.648"), 3) == pytest.approx(10)


def test_rounding_of_the_source_is_no_cut():
    assert not dv.fell(F("3.333333"), F("3.333330"))
    assert dv.fell(F(10), F("9.9"))
    assert not dv.fell(F(10), F("9.6"), dv.CUT) and dv.fell(F(10), F("9.4"), dv.CUT)


def test_rhythm():
    assert dv.rhythm(paid(("2023-07-01", 1), ("2024-07-03", 1), ("2025-06-30", 1))) == 1
    quarters = [f"{y}-{m}-01" for y in (2023, 2024) for m in ("01", "04", "07", "10")]
    assert dv.rhythm(paid(*((d, 1) for d in quarters))) == 4
    # Not yet a year: nobody can say whether it comes again.
    assert dv.rhythm(paid(*((d, 1) for d in quarters[:3]))) is None
    assert dv.rhythm(paid(("2024-01-01", 1), ("2024-09-01", 1), ("2025-05-02", 1))) is None


def test_a_large_final_that_comes_every_year_is_not_odd_and_a_single_one_is():
    rows = paid(
        ("2022-07-15", 8), ("2022-10-15", 8), ("2023-01-16", 75), ("2023-06-15", 24),
        ("2023-07-20", 9), ("2023-10-19", 9), ("2024-01-19", 9), ("2024-05-16", 28),
    )  # fmt: skip
    assert [p.day for p in dv.odd_ones(rows)] == [D(2023, 1, 16)]


def test_the_usual_yield_needs_most_months():
    ends = dv.month_ends(D(2026, 6, 15), 60)
    assert (ends[0], ends[-1]) == (D(2021, 6, 30), D(2026, 5, 31))
    rows = [Paid(D(y, 7, 1), F(5)) for y in range(2019, 2026)]
    closes = [(e, 100.0) for e in ends]
    assert dv.usual_yield(rows, closes, D(2026, 6, 15)) == (pytest.approx(5), 60)
    assert dv.usual_yield(rows, closes[10:], D(2026, 6, 15)) == (None, 50)


def test_the_swing_of_yearly_sums():
    # Mean 2, spread sqrt(2/3).
    assert dv.swing([F(1), F(2), F(3)]) == pytest.approx(0.408248, abs=1e-6)


def test_the_yearly_rate_follows_an_ex_day_that_moves():
    rows = paid(("2023-07-20", 5), ("2024-07-10", 6), ("2025-07-25", 7))
    assert dv.yearly_rate(rows, D(2025, 7, 15)) == 6
    assert dv.yearly_rate(rows, D(2025, 7, 25)) == 7
    assert dv.yearly_rate(rows, D(2027, 7, 25)) == 0


def test_reinvesting_buys_whole_shares_and_follows_a_bonus():
    days = [D(2024, m, d) for m in range(1, 13) for d in (1, 15)]
    # 50 until the 1:1 bonus of 15 June, then 25.
    prices = [(d, F(50) if d < D(2024, 6, 15) else F(25)) for d in days]
    rows = paid(("2024-02-01", 5), ("2024-08-01", 3))
    found = dv.reinvest(F(100), rows, [(D(2024, 6, 15), F(2))], prices, F(3, 10), 30)
    # 100 x 5 x 0.7 = 350 on 15 March: 7 shares at 50. Bonus: 214.
    # 214 x 3 x 0.7 = 449.40 on 1 September: 17 shares at 25 = 425, left 24.40.
    assert [(b.day, b.shares) for b in found.bought] == [(D(2024, 3, 15), 7), (D(2024, 9, 1), 17)]
    assert (found.shares, found.left) == (231, F("24.4"))
    assert (found.kept_shares, found.kept_cash) == (200, 350 + 200 * 3 * F("0.7"))


def test_a_dividend_still_on_its_way_at_the_end_stays_money():
    prices = [(D(2024, 1, 1), F(10)), (D(2024, 1, 31), F(10))]
    found = dv.reinvest(F(100), paid(("2024-01-20", 1)), [], prices, F(0), 30)
    assert (found.shares, found.left, found.bought) == (100, 100, ())

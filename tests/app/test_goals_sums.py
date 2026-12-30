"""Goals under many futures and the balances of schemes, by hand."""

from __future__ import annotations

from datetime import date as D

import numpy as np
import pytest

from finbuzz.finance import goals


def test_without_a_swing_every_future_is_the_steady_rate():
    paths = goals.growth([(24, 0.12, 0.0)], count=10)
    assert paths.prod(axis=1) == pytest.approx([1.12**2] * 10)


def test_half_of_the_futures_grow_by_more_and_the_seed_repeats_them():
    paths = goals.growth([(120, 0.10, 0.18)])
    whole = paths.prod(axis=1)
    assert np.median(whole) == pytest.approx(1.10**10, rel=0.01)
    # The spread of the yearly logarithm is the swing.
    assert np.log(whole).std() / 10**0.5 == pytest.approx(0.18, rel=0.03)
    assert (paths == goals.growth([(120, 0.10, 0.18)])).all()


def test_the_payment_that_is_just_enough_by_hand():
    """No growth: 12,000 needed after 12 months with 3,000 saved leaves 9,000: 750 a month."""
    paths = np.ones((1, 12))
    takes = np.zeros(12)
    takes[-1] = 12000
    assert goals.enough(paths, np.ones(12), takes, 3000)[0] == 750
    assert goals.enough(paths, np.ones(12), takes, 12000)[0] == 0


def test_a_need_on_the_way_counts_and_not_only_the_last_one():
    """1,000 after two months and 1,000 after ten: the first one needs 500 a month."""
    takes = np.zeros(10)
    takes[1] = takes[9] = 1000
    assert goals.enough(np.ones((1, 10)), np.ones(10), takes, 0)[0] == 500


def test_a_need_before_the_first_payment_is_never_met():
    takes, pays = np.array([1000.0, 0]), np.array([0.0, 1])
    assert goals.enough(np.ones((1, 2)), pays, takes, 0)[0] == np.inf


def test_the_exact_payment_agrees_with_walking_the_money_month_by_month():
    """The other way round: pay the found amount in and see that it ends at zero."""
    paths = goals.growth([(36, 0.1, 0.2), (24, 0.06, 0.05)], count=50)
    pays = np.concatenate([goals.raised(36, 0.1), np.zeros(24)])
    takes = np.concatenate([np.zeros(36), np.full(24, 5000.0)])
    takes[20] = 40000
    each = goals.enough(paths, pays, takes, 25000)
    for n in range(50):
        pot, lowest = 25000.0, np.inf
        for month in range(60):
            pot = (pot + each[n] * pays[month]) * paths[n, month] - takes[month]
            if takes[month]:
                lowest = min(lowest, pot)
        assert lowest == pytest.approx(0, abs=1e-5)


def test_the_share_of_futures_and_the_payment_belong_together():
    each = np.array([100.0, 200, 300, 400, 500])
    assert goals.for_share(each, 0.8) == 400
    assert goals.share_of(each, 400) == 0.8
    assert goals.share_of(each, 399) == 0.6
    assert goals.for_share(each, 1) == 500


def test_what_a_goal_leaves_goes_to_the_next_one_by_hand():
    """No growth, 100 a month. The first needs 120 in 2 months: 60 a month. The second then has
    40, 40, 100, 100 and needs 210 of these 280: three quarters, 30, 30, 75, 75."""
    worth = goals.worth_of(np.ones((3, 6)))
    wants = [goals.Want(2, 120, 0), goals.Want(4, 210, 0)]
    first, second = goals.one_after_another(worth, wants, np.full(6, 100.0), 0.8)
    assert first.got.tolist() == [60, 60, 0, 0, 0, 0]
    assert second.had.tolist() == [40, 40, 100, 100, 100, 100]
    assert second.got.tolist() == pytest.approx([30, 30, 75, 75, 0, 0])
    assert first.fits and second.fits and goals.together([first, second]) == 1
    # (P - 60) x 2 + P x 2 = 210: P = 82.50, in whatever order they are named.
    for order in (wants, wants[::-1]):
        assert goals.least_for_all(worth, order, np.ones(6), 0.8) == pytest.approx(82.5, abs=0.011)


def test_a_goal_without_any_money_left_is_reached_only_by_what_is_saved():
    worth = goals.worth_of(np.ones((3, 6)))
    wants = [goals.Want(4, 1000, 0), goals.Want(4, 50, 0), goals.Want(4, 50, 50)]
    first, second, third = goals.one_after_another(worth, wants, np.full(6, 100.0), 0.8)
    assert (first.fits, second.fits, third.fits) == (False, False, True)
    assert (first.reached, second.reached, third.reached) == (0, 0, 1)


def test_what_is_there_at_the_end_by_hand():
    """1,000 for two months at 10% each, 100 at the start of both: 1,210 + 121 + 110."""
    assert goals.ends(np.full((1, 2), 1.1), np.array([100.0, 100]), 1000)[0] == pytest.approx(1441)


# PPF: interest on the month, added in March


def test_ppf_for_a_whole_year_paid_in_april_by_hand():
    """1,00,000 and 1,50,000 more before 5 April at 7.1%: 2,50,000 x 7.1% = 17,750."""
    year = goals.ppf(100000, D(2026, 4, 1), D(2027, 3, 31), 150000, 7.1, monthly=False)
    assert len(year) == 1
    assert year[0].interest == pytest.approx(17750)
    assert year[0].balance == pytest.approx(267750)


def test_ppf_paid_monthly_earns_less_in_the_first_year():
    """12,500 a month: it earns 12 + 11 + ... + 1 = 78 months of 12,500 x 7.1% / 12 = 5,768.75."""
    year = goals.ppf(0, D(2026, 4, 1), D(2027, 3, 31), 150000, 7.1, monthly=True)
    assert year[0].interest == pytest.approx(12500 * 78 * 7.1 / 1200) == pytest.approx(5768.75)


def test_ppf_of_fifteen_years_agrees_with_the_known_sum():
    """1,50,000 each April at 7.1% for 15 years: 1,50,000 x 1.071 x (1.071^15 - 1) / 0.071."""
    years = goals.ppf(0, D(2026, 4, 1), D(2041, 3, 31), 150000, 7.1, monthly=False)
    known = 150000 * 1.071 * (1.071**15 - 1) / 0.071
    assert len(years) == 15 and years[-1].balance == pytest.approx(known)
    assert round(known) == 4068209


# EPF


def test_the_division_of_the_pay_by_hand():
    """50,000 of pay, ceiling 25,000: 6,000 of your own; pension 8.33% of 25,000 = 2,082.50; the
    rest of the employer's 6,000 goes into the fund."""
    full = goals.epf_shares(50000, 12, 8.33, 25000, on_full_pay=True, in_pension=True)
    assert (full.own, full.pension, full.fund) == pytest.approx((6000, 2082.5, 3917.5))
    least = goals.epf_shares(50000, 12, 8.33, 25000, on_full_pay=False, in_pension=True)
    assert (least.own, least.fund) == pytest.approx((3000, 917.5))
    without = goals.epf_shares(50000, 12, 8.33, 25000, on_full_pay=True, in_pension=False)
    assert (without.fund, without.pension) == (6000, 0)


def test_epf_of_one_year_by_hand():
    """1,20,000 at the start and 1,000 at the end of each month at 8.25%.
    Interest: 1,20,000 x 8.25% = 9,900, and 1,000 for 11 + 10 + ... + 0 = 66 months = 453.75."""
    share = goals.Shares(600, 400, 0)
    year = goals.epf(120000, D(2026, 4, 1), 12, 5000, 0, 8.25, lambda pay: share)
    assert year[0].interest == pytest.approx(9900 + 453.75)
    assert year[0].balance == pytest.approx(120000 + 12000 + 10353.75)


def test_the_pay_rises_each_april():
    seen = []

    def share(pay):
        seen.append(pay)
        return goals.Shares(0, 0, 0)

    goals.epf(0, D(2027, 2, 1), 4, 100, 0.1, 8, share)
    assert seen == pytest.approx([100, 100, 110, 110])


def test_what_is_paid_now_and_the_interest_since_april_are_added_in_march():
    """1,00,000 for three months more, 20,000 of it new, and 5,000 of interest from before:
    1,20,000 x 7.1% x 3 / 12 = 2,130."""
    year = goals.ppf(100000, D(2027, 1, 1), D(2027, 3, 31), 150000, 7.1, monthly=False,
                     now=20000, earned=5000)  # fmt: skip
    assert year[0].ends == D(2027, 3, 31) and year[0].paid == 20000
    assert year[0].balance == pytest.approx(120000 + 2130 + 5000)

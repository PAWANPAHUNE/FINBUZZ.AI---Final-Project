"""How one sale is taxed, and how a year is settled. The rule book is the real one; the expected
figures are the tax department's own examples or worked out by hand."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

import pytest

from finbuzz.data import rulebook
from finbuzz.data.contracts import DataGap
from finbuzz.finance import tax
from finbuzz.finance.lots import Event, walk

D, F = date, Fraction


def rule(name, on):
    return rulebook.value(name, on).value


def one(asset, bought, sold, cost, proceeds, *, quantity=100, value_2018=None, way="", **more):
    book = walk([
        Event("buy", bought, "X", quantity=F(quantity), price=F(str(cost)), on_exchange=False),
        Event("sell", sold, "X", quantity=F(quantity), price=F(str(proceeds)), on_exchange=False,
              way=way),
    ])  # fmt: skip
    old = None if value_2018 is None else F(str(value_2018))
    return tax.gain(asset, book.sold[0], rule, value_2018=old, **more)


def year(gains, start, *, old=(), top=None):
    return tax.settle(gains, old, start, rule, top_rate=None if top is None else F(top))


def test_mr_janak_of_the_tax_department():
    """100 shares bought in January 2016 at 1,400, worth 1,800 at most on 31 January 2018, sold in
    August 2024 at 2,600: a gain of 80,000 and nothing to pay.
    https://www.incometaxindia.gov.in/w/tax-on-long-term-capital-gains%E2%80%8B"""
    gain = one("share", D(2016, 1, 5), D(2024, 8, 5), 1400, 2600, value_2018=1800)
    assert (gain.term, gain.amount, gain.rate) == ("long", 80000, F(25, 2))
    assert year([gain], 2024).tax == 0


def test_mr_saurabh_of_the_tax_department():
    """Bought in July 2017 at 2,000, 3,800 on 31 January 2018, sold in June 2024 at 5,200: a gain
    of 1,40,000, of which 15,000 is above the free amount. Sold before 23 July 2024, so 10%."""
    gain = one("share", D(2017, 7, 3), D(2024, 6, 3), 2000, 5200, value_2018=3800)
    assert gain.amount == 140000 and gain.rate == 10
    assert year([gain], 2024).tax == 1500


# Ten cases by hand around the changes of 2023 and 2024

CASES = [
    # What, bought, sold, cost, price, long or short, gain on 100, rate (None: like other income)
    ("share", D(2024, 1, 10), D(2024, 7, 22), 100, 150, "short", 5000, 15),
    ("share", D(2024, 1, 10), D(2024, 7, 23), 100, 150, "short", 5000, 20),
    ("share", D(2023, 7, 22), D(2024, 7, 23), 100, 150, "long", 5000, F(25, 2)),
    ("equity_fund", D(2023, 7, 20), D(2024, 7, 22), 100, 150, "long", 5000, 10),
    # The day before and after 1 April 2023 for a debt fund
    ("debt_fund", D(2023, 3, 31), D(2025, 5, 5), 100, 120, "long", 2000, F(25, 2)),
    ("debt_fund", D(2023, 4, 1), D(2026, 5, 5), 100, 120, "short", 2000, None),
    # 36 months and the index: 100 x 363 / 289 = 125.6055 of cost
    ("debt_fund", D(2019, 5, 6), D(2024, 7, 22), 100, 150, "long", F(15000) - F(3630000, 289), 20),
    ("debt_fund", D(2022, 1, 5), D(2024, 7, 22), 100, 110, "short", 1000, None),
    # A gold ETF bought after April 2023 changes its treatment with the day of the sale
    ("gold_etf", D(2023, 4, 3), D(2025, 3, 28), 50, 70, "short", 2000, None),
    ("gold_etf", D(2023, 4, 3), D(2025, 4, 1), 50, 70, "long", 2000, F(25, 2)),
    ("gold_fund", D(2023, 4, 3), D(2025, 4, 1), 50, 70, "short", 2000, None),
    ("gold_fund", D(2023, 4, 3), D(2025, 4, 4), 50, 70, "long", 2000, F(25, 2)),
    ("unlisted_bond", D(2020, 1, 1), D(2024, 7, 23), 1000, 1100, "short", 10000, None),
    ("listed_bond", D(2024, 1, 1), D(2025, 1, 2), 1000, 1100, "long", 10000, F(25, 2)),
]


@pytest.mark.parametrize("case", CASES)
def test_the_day_of_purchase_and_sale_decide(case):
    asset, bought, sold, cost, price, term, amount, rate = case
    gain = one(asset, bought, sold, cost, price)
    assert (gain.term, gain.amount, gain.rate) == (term, amount, rate)


@pytest.mark.parametrize(
    ("bought", "sold", "long"),
    [
        (D(2024, 1, 10), D(2025, 1, 10), False),  # held exactly twelve months
        (D(2024, 1, 10), D(2025, 1, 11), True),
        (D(2024, 2, 29), D(2025, 2, 28), False), (D(2024, 2, 29), D(2025, 3, 1), True),
    ],
)  # fmt: skip
def test_twelve_months_are_not_yet_more_than_twelve(bought, sold, long):
    assert (one("share", bought, sold, 100, 150).term == "long") is long


@pytest.mark.parametrize(
    ("paid", "in_2018", "price", "gain"),
    [
        (100, 200, 250, 50),  # the value of 2018 stands for the cost
        (100, 200, 150, 0),  # it can wipe out a gain but never make a loss
        (100, 200, 90, -10), (300, 200, 250, -50),
    ],
)  # fmt: skip
def test_the_value_of_january_2018(paid, in_2018, price, gain):
    found = one("share", D(2017, 1, 2), D(2025, 1, 2), paid, price, value_2018=in_2018)
    assert found.amount == gain * 100


def test_the_value_of_january_2018_is_for_the_shares_of_that_day():
    """One share of 2018 is five today, so a value of 1,000 is 200 for each of today's."""
    book = walk([
        Event("buy", D(2016, 1, 4), "X", quantity=F(10), price=F(400)),
        Event("split", D(2021, 1, 4), "X", ratio=F(5)),
        Event("sell", D(2025, 1, 6), "X", quantity=F(50), price=F(300)),
    ])  # fmt: skip
    assert tax.gain("share", book.sold[0], rule, value_2018=F(1000)).amount == 50 * 100


def test_without_the_value_of_2018_the_gain_is_only_an_upper_limit():
    found = one("share", D(2017, 1, 2), D(2025, 1, 2), 100, 250)
    assert found.amount == 15000 and found.open == "value_2018"


def test_a_bonus_share_of_before_2018_also_gets_the_old_value():
    book = walk([
        Event("buy", D(2015, 1, 5), "X", quantity=F(10), price=F(400)),
        Event("bonus", D(2016, 1, 4), "X", ratio=F(1)),
        Event("sell", D(2025, 1, 6), "X", quantity=F(20), price=F(300)),
    ])  # fmt: skip
    found = [tax.gain("share", p, rule, value_2018=F(250)) for p in book.sold]
    # The first ten cost 400 each, more than the value; the bonus ten cost nothing, so 250 counts.
    assert [g.amount for g in found] == [-1000, 500]


@pytest.mark.parametrize(
    ("asset", "bought", "sold", "says"),
    [
        ("share", D(2016, 1, 1), D(2018, 3, 1), "April 2018"),
        ("gold", D(2000, 1, 1), D(2024, 1, 1), "April 2001"),
        ("gold", D(2010, 1, 1), D(2024, 1, 1), "nothing for 01 Jan 2010 on: Cost inflation index"),
        ("listed_bond", D(2020, 1, 1), D(2024, 1, 1), "before 23 July 2024"),
        ("trust", D(2020, 1, 1), D(2024, 1, 1), "before 23 July 2024"),
        ("gold_bond", D(2020, 1, 1), D(2024, 1, 1), "before 23 July 2024"),
    ],
)  # fmt: skip
def test_what_is_not_covered_is_refused_by_name(asset, bought, sold, says):
    with pytest.raises((tax.NotCovered, DataGap), match=says):
        one(asset, bought, sold, 100, 150)


def test_a_gold_bond_given_back_at_its_end():
    free = one("gold_bond", D(2017, 10, 1), D(2025, 10, 1), 2900, 12000, way="redeemed")
    assert free.free and free.amount == 910000
    assert one("gold_bond", D(2020, 1, 1), D(2026, 3, 31), 4000, 9000, way="redeemed").free
    # Since April 2026 nothing is taken for granted: without the word of the person it is taxed.
    taxed = one("gold_bond", D(2020, 1, 1), D(2026, 4, 1), 4000, 9000, way="redeemed")
    assert not taxed.free and (taxed.term, taxed.rate) == ("long", F(25, 2))
    first = {"way": "redeemed", "whole_life": True}
    assert one("gold_bond", D(2018, 4, 1), D(2026, 4, 1), 3000, 9000, **first).free


# A whole year


def g(term, group, rate, amount, asset="share"):
    return tax.Gain(asset, term, group, None if rate is None else F(str(rate)), F(amount))


def test_a_short_loss_goes_to_the_dearest_gain_first():
    done = year([
        g("short", "equity", 20, -100000), g("short", "other", None, 30000),
        g("short", "equity", 15, 20000), g("long", "equity", 12.5, 400000),
    ], 2024, top=30)  # fmt: skip
    # 30,000 at 30%, 20,000 at 15%, and the last 50,000 from the long gain: 350,000 - 125,000.
    assert done.tax == F(28125) and done.carried == ()


def test_a_long_loss_never_touches_a_short_gain():
    done = year([g("long", "other", 12.5, -50000), g("short", "equity", 20, 80000)], 2025)
    assert done.tax == 16000
    assert done.carried == (tax.Loss(2025, "long", F(50000)),)


def test_a_loss_must_be_used_even_when_the_gain_was_free_anyway():
    done = year([g("long", "equity", 12.5, 100000), g("short", "equity", 20, -60000)], 2025)
    assert done.tax == 0 and done.carried == ()


def test_the_free_amount_goes_to_the_dearer_part_of_2024_first():
    done = year([g("long", "equity", 10, 100000), g("long", "equity", 12.5, 100000)], 2024)
    # 125,000 free: all of the 100,000 at 12.5% and 25,000 at 10%.
    assert done.free_used == 125000 and done.tax == 7500


def test_one_loss_carried_forward_oldest_first_and_only_for_eight_years():
    old = [tax.Loss(2016, "short", F(1000)), tax.Loss(2022, "long", F(30000)),
           tax.Loss(2020, "short", F(50000))]  # fmt: skip
    gains = [g("short", "equity", 20, 60000), g("long", "other", 12.5, 10000)]
    done = year(gains, 2025, old=old)
    assert done.lapsed == (tax.Loss(2016, "short", F(1000)),)
    assert done.tax == 2000  # 10,000 of the short gain is left
    assert done.carried == (tax.Loss(2022, "long", F(20000)),)


def test_a_loss_may_still_be_used_in_the_eighth_year():
    old = [tax.Loss(2017, "short", F(1000))]
    assert year([g("short", "equity", 20, 1000)], 2025, old=old).tax == 0
    assert year([], 2025, old=old).carried == ()


def test_gains_taxed_like_income_need_the_rate_of_the_person():
    done = year([g("short", "other", None, 50000)], 2025)
    assert done.tax is None and done.like_income == 50000
    assert year([g("short", "other", None, 50000)], 2025, top=30).tax == 15000


@pytest.mark.parametrize(("day", "start", "name"), [
    (D(2024, 3, 31), 2023, "2023-24"), (D(2024, 4, 1), 2024, "2024-25"), (D(2099, 4, 1), 2099,
     "2099-00"),
])  # fmt: skip
def test_the_financial_year(day, start, name):
    assert tax.year_of(day) == start and tax.name_of(start) == name
    assert tax.first_day(start).year == start


@pytest.mark.parametrize("text", ["2024-25", "FY 2024-25", "fy2025", "FY25", "2024-2025"])
def test_a_written_year_becomes_a_year_by_code(text):
    assert tax.read_year(text) == 2024


@pytest.mark.parametrize("text", ["2024", "2024-26", "last year", "AY 2025-26"])
def test_a_year_that_may_mean_two_things_is_refused(text):
    with pytest.raises(ValueError):
        tax.read_year(text)

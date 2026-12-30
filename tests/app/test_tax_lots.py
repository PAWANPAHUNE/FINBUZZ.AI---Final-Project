"""Lots, first in first out in each demat account. Expected figures are worked out by hand."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

import pytest

from finbuzz.finance.lots import Event, walk

D = date


def buy(day, quantity, price, symbol="ABC", account="", **more):
    return Event("buy", day, symbol, account, quantity=Fraction(str(quantity)),
                 price=Fraction(str(price)), **more)  # fmt: skip


def sell(day, quantity, price, symbol="ABC", account="", **more):
    return Event("sell", day, symbol, account, quantity=Fraction(str(quantity)),
                 price=Fraction(str(price)), **more)  # fmt: skip


def act(kind, day, symbol="ABC", **more):
    return Event(kind, day, symbol, **more)


def pieces(book):
    return [(p.held_from, p.quantity, p.cost) for p in book.sold]


def test_circular_768_of_the_tax_department():
    """2,500 shares sold from one account: 2,000 are those bought on 25 May 1997, which came into
    the account first, and 500 are those of November 1985, which were added to it later.
    https://www.incometaxindia.gov.in/w/768-circular-no.-768-dated-24-6-1998-1"""
    book = walk([
        buy(D(1997, 5, 25), 2000, 100),
        buy(D(1997, 9, 1), 1000, 10, held_from=D(1985, 11, 15)),
        sell(D(1998, 6, 1), 2500, 120),
    ])  # fmt: skip
    assert pieces(book) == [(D(1997, 5, 25), 2000, 200000), (D(1985, 11, 15), 500, 5000)]
    assert [(lot.quantity, lot.cost) for lot in book.held] == [(500, 5000)]


def test_each_account_has_its_own_queue():
    book = walk([
        buy(D(2020, 1, 1), 10, 100, account="A"), buy(D(2021, 1, 1), 10, 200, account="B"),
        sell(D(2022, 1, 3), 10, 300, account="B"),
    ])  # fmt: skip
    assert pieces(book) == [(D(2021, 1, 1), 10, 2000)]


def test_a_bonus_costs_nothing_and_its_time_begins_at_its_own_allotment():
    book = walk([
        buy(D(2023, 1, 2), 100, 50),
        act("bonus", D(2024, 6, 3), ratio=Fraction(1), allotted=D(2024, 6, 5)),
        sell(D(2024, 9, 2), 150, 40),
    ])  # fmt: skip
    assert pieces(book) == [(D(2023, 1, 2), 100, 5000), (D(2024, 6, 5), 50, 0)]


def test_a_bonus_in_one_account_never_leaves_before_the_original_shares():
    """Selling "only the bonus" is not possible within one account."""
    book = walk([
        buy(D(2023, 1, 2), 100, 50), act("bonus", D(2024, 6, 3), ratio=Fraction(1)),
        sell(D(2024, 6, 4), 100, 26),
    ])  # fmt: skip
    assert pieces(book) == [(D(2023, 1, 2), 100, 5000)]
    assert [(lot.held_from, lot.cost) for lot in book.held] == [(D(2024, 6, 3), 0)]


def test_shares_bought_on_the_ex_day_get_no_bonus():
    book = walk([
        buy(D(2024, 6, 3), 100, 25), act("bonus", D(2024, 6, 3), ratio=Fraction(1)),
    ])  # fmt: skip
    assert sum(lot.quantity for lot in book.held) == 100


def test_a_part_share_of_a_bonus_is_cash_and_not_a_share():
    """1 for 3 on 10 shares is 3 shares and a third, which the company pays in money."""
    acts = [buy(D(2023, 1, 2), 10, 90)]
    told = walk([*acts, act("bonus", D(2024, 6, 3), ratio=Fraction(1, 3), cash=Fraction(30))])
    assert [lot.quantity for lot in told.held] == [10, 3]
    assert [(p.quantity, p.proceeds, p.cost) for p in told.sold] == [(Fraction(1, 3), 30, 0)]
    unsaid = walk([*acts, act("bonus", D(2024, 6, 3), ratio=Fraction(1, 3))])
    assert unsaid.sold == () and "part share" in unsaid.open_points[0]


def test_a_split_keeps_day_and_cost():
    book = walk([
        buy(D(2020, 1, 1), 10, 1000), act("split", D(2021, 1, 1), ratio=Fraction(5)),
        sell(D(2022, 1, 3), 20, 300),
    ])  # fmt: skip
    assert pieces(book) == [(D(2020, 1, 1), 20, 4000)]
    assert book.held[0].quantity == 30 and book.held[0].cost == 6000


def test_shares_are_whole_after_a_strange_split():
    """3 for 7 kept as fractions: 70 shares are 30, never 29.999999."""
    book = walk([buy(D(2020, 1, 1), 70, 3), act("split", D(2021, 1, 1), ratio=Fraction(3, 7))])
    assert book.held[0].quantity == 30


def test_rights_count_from_their_allotment_at_the_price_paid():
    book = walk([
        buy(D(2020, 1, 1), 10, 100),
        act("rights", D(2023, 5, 2), quantity=Fraction(4), price=Fraction(60)),
        sell(D(2023, 6, 1), 12, 90),
    ])  # fmt: skip
    assert pieces(book) == [(D(2020, 1, 1), 10, 1000), (D(2023, 5, 2), 2, 120)]


def test_a_merger_keeps_the_cost_and_the_time_of_the_old_shares():
    """42 new for 25 old, as in 100 old -> 168 new."""
    book = walk([
        buy(D(2020, 1, 1), 100, 252, "OLD"), buy(D(2022, 1, 3), 10, 1500, "NEW"),
        act("merger", D(2023, 7, 13), "OLD", ratio=Fraction(42, 25), new_symbol="NEW"),
        sell(D(2023, 9, 1), 94, 1600, "NEW"),
    ])  # fmt: skip
    # The ten were in the account first; then 84 of the 168 at 150 each.
    assert pieces(book) == [(D(2022, 1, 3), 10, 15000), (D(2020, 1, 1), 84, 12600)]
    assert not [lot for lot in book.held if lot.symbol == "OLD"]


def test_a_demerger_splits_the_cost_and_keeps_the_time():
    book = walk([
        buy(D(2020, 1, 1), 100, 2000, "RIL"),
        act("demerger", D(2023, 7, 20), "RIL", ratio=Fraction(1), new_symbol="JIO",
            cost_percent=Fraction("4.68")),
    ])  # fmt: skip
    held = {lot.symbol: lot for lot in book.held}
    assert held["JIO"].cost == 9360 and held["RIL"].cost == 190640
    assert held["JIO"].held_from == D(2020, 1, 1)


def test_moving_shares_to_another_own_account_keeps_the_day_of_purchase_but_not_the_place():
    book = walk([
        buy(D(2020, 1, 1), 10, 100, account="A"), buy(D(2021, 1, 1), 10, 200, account="B"),
        Event("move", D(2022, 1, 3), "ABC", "A", quantity=Fraction(10), to_account="B"),
        sell(D(2022, 2, 1), 15, 300, account="B"),
    ])  # fmt: skip
    assert pieces(book) == [(D(2021, 1, 1), 10, 2000), (D(2020, 1, 1), 5, 500)]


def test_bought_and_sold_on_one_day_is_not_an_investment():
    book = walk([
        buy(D(2020, 1, 1), 10, 100),
        buy(D(2024, 5, 6), 30, 200), sell(D(2024, 5, 6), 35, 210),
    ])  # fmt: skip
    assert [(d.quantity, d.gain) for d in book.same_day] == [(30, 300)]
    assert pieces(book) == [(D(2020, 1, 1), 5, 500)]


def test_fund_units_have_no_day_trades():
    book = walk([
        buy(D(2024, 5, 6), 30, 200, on_exchange=False),
        sell(D(2024, 5, 6), 10, 210, on_exchange=False),
    ])  # fmt: skip
    assert book.same_day == () and pieces(book) == [(D(2024, 5, 6), 10, 2000)]


def test_charges_go_along_and_transaction_tax_is_kept_apart():
    """The law does not let the transaction tax lower a gain."""
    book = walk([
        buy(D(2020, 1, 1), 10, 100, charges=Fraction(20), stt=Fraction(1)),
        sell(D(2022, 1, 3), 5, 200, charges=Fraction(8), stt=Fraction(2)),
    ])  # fmt: skip
    one = book.sold[0]
    assert (one.cost, one.expenses, one.gain) == (510, 8, 482)
    assert one.stt == Fraction(5, 2)


def test_money_given_back_by_a_trust_lowers_the_cost_but_never_below_zero():
    book = walk([
        buy(D(2020, 1, 1), 10, 5, "REIT"), act("repay", D(2021, 1, 1), "REIT", price=Fraction(3)),
        act("repay", D(2022, 1, 1), "REIT", price=Fraction(3)),
    ])  # fmt: skip
    assert book.held[0].cost == 0
    assert "more than their cost" in book.open_points[0]


def test_more_sold_than_bought_is_named_and_not_priced_at_zero():
    book = walk([buy(D(2020, 1, 1), 10, 100), sell(D(2021, 1, 4), 15, 120)])
    assert pieces(book) == [(D(2020, 1, 1), 10, 1000)]
    assert [(u.symbol, u.quantity, u.day) for u in book.unexplained] == [("ABC", 5, D(2021, 1, 4))]


def test_the_scale_since_january_2018_counts_only_later_splits():
    book = walk([
        buy(D(2015, 1, 1), 10, 100), act("split", D(2017, 1, 2), ratio=Fraction(2)),
        act("split", D(2019, 1, 2), ratio=Fraction(5)), sell(D(2020, 1, 2), 100, 90),
    ])  # fmt: skip
    assert book.sold[0].grown == 5


def test_a_merger_after_january_2018_leaves_its_old_value_unclear():
    acts = [buy(D(2015, 1, 1), 10, 100, "OLD"),
            act("merger", D(2023, 7, 13), "OLD", ratio=Fraction(1), new_symbol="NEW")]  # fmt: skip
    assert walk(acts).held[0].grown is None


@pytest.mark.parametrize("bad", [
    lambda: buy(D(2020, 1, 1), 0, 100), lambda: act("bonus", D(2020, 1, 1)),
    lambda: act("merger", D(2020, 1, 1), ratio=Fraction(1)),
    lambda: act("demerger", D(2020, 1, 1), ratio=Fraction(1), new_symbol="X"),
    lambda: Event("move", D(2020, 1, 1), "ABC", "A", quantity=Fraction(1)),
    lambda: buy(D(2020, 1, 1), 1, 100, held_from=D(2021, 1, 1)),
])  # fmt: skip
def test_an_event_without_what_it_needs_is_refused(bad):
    with pytest.raises(ValueError):
        bad()


def test_money_for_part_shares_is_not_counted_once_for_each_account():
    book = walk([
        buy(D(2023, 1, 2), 10, 90, account="A"), buy(D(2023, 1, 2), 10, 90, account="B"),
        act("bonus", D(2024, 6, 3), ratio=Fraction(1, 3), cash=Fraction(30)),
    ])  # fmt: skip
    assert len(book.sold) == 1 and "two accounts" in book.open_points[0]

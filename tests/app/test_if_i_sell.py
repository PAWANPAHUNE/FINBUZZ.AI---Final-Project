"""What is left if I sell. Every figure here was worked out by hand from the rates of the rule book:
short 20%, long 12.5% above ₹1,25,000, cess 4%, on Saturday, 26 December 2026."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from finbuzz.core.db import Database
from finbuzz.services import saving

from . import portfolio_help
from .fake_data import FakeData
from .service_help import run_capability

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=saving.ZONES["IN"])


@pytest.fixture(autouse=True)
def _today(monkeypatch) -> None:
    monkeypatch.setattr(saving, "now", lambda market: NOW.astimezone(saving.ZONES[market]))


@pytest.fixture
def web(settings):
    held = Database(settings.app_url)
    held.open()
    yield held
    held.close()


@pytest.fixture
def sell(db, founder):
    def run(**given) -> dict:
        given = {"resident": True, **given}
        data = given.pop("data", None) or FakeData()
        return run_capability(db, founder, "tax.if_i_sell", given, data=data)["result"]

    return run


def facts(found: dict) -> dict:
    assert found["payload"], found["reason"]
    return {f["label"]: f["value"] for f in found["payload"]["facts"]}


# Without charges, so that every figure can be worked out in the head.
FREE = {"buying_charges": 0, "selling_charges": 0}


def test_eleven_months_at_ten_percent_more_with_all_charges(sell) -> None:
    """The question of the Gym. Charges without STT: 4.61 + 0.15 + 22.50 + 0.86 to buy and
    5.07 + 0.17 + 3.50 + 1.57 to sell, 38.43 together. STT 150 + 165."""
    found = sell(quantity=100, paid=1500, change_percent=10, after_months=11)
    held = facts(found)
    assert held["Charges that lower the taxed gain"] == pytest.approx(38.43)
    assert held["Transaction tax (STT), which does not lower it"] == 315
    assert held["Gain that counts for the tax"] == pytest.approx(14961.57)
    assert held["Tax with cess"] == pytest.approx(14961.57 * 0.20 * 1.04, abs=0.01)
    assert held["Left of the gain after charges and tax"] == pytest.approx(11534.56, abs=0.01)
    assert "26 Nov 2027" in found["payload"]["headline"]
    assert "Today's count for" in str(found["payload"]["notes"]), "2027-28 has no rules yet"
    assert held["Taxed less from"] == "2027-12-27"


def test_charges_of_a_day_before_the_book_begins_are_named(sell) -> None:
    given = {"quantity": 100, "paid": 1500, "price": 1650}
    said = str(sell(**given, bought="2023-06-01")["payload"]["notes"])
    assert "The charges of 01 Jun 2023 are not all in the rule book" in said
    assert "rates of 01 Oct 2024 count" in said
    assert "not all in the rule book" not in str(sell(**given, bought="2025-06-02"))


@pytest.mark.parametrize(
    ("sold", "kind", "tax"),
    [("2026-06-10", "short-term gain", 200_000 * 0.20 * 1.04),
     ("2026-06-11", "long-term gain", (200_000 - 125_000) * 0.125 * 1.04)],
)  # fmt: skip
def test_the_last_day_of_twelve_months_and_the_day_after(sell, sold, kind, tax) -> None:
    held = facts(sell(quantity=1000, paid=100, bought="2025-06-10", price=300, sold=sold, **FREE))
    assert (held["Kind"], held["Tax with cess"]) == (kind, pytest.approx(tax))


def test_the_day_from_which_it_is_taxed_less_and_by_how_much(sell) -> None:
    """Bought on 10 March 2026: long-term from 11 March 2027. Then 41,600 less 9,750. The new year
    in April brings nothing more, because the free amount was not used by anything else."""
    given = {"quantity": 1000, "paid": 100, "bought": "2026-03-10", "price": 300, **FREE}
    found = sell(**given)
    held = facts(found)
    assert held["Tax with cess"] == 41_600
    assert (held["Taxed less from"], held["Less tax then"]) == ("2027-03-11", 41_600 - 9_750)
    assert "From 11 Mar 2027 the same sale is taxed ₹31,850 less" in found["payload"]["headline"]
    assert "Taxed less from (even less)" not in held
    # With the free amount used by another gain, April helps once more: 26,000 and then 9,750.
    held = facts(sell(**given, other_long=125_000))
    assert held["Less tax then"] == 41_600 - 200_000 * 0.125 * 1.04
    assert held["Taxed less from (even less)"] == "2027-04-01"
    assert held["Less tax then (even less)"] == 41_600 - 9_750


def test_a_part_of_the_free_amount_is_used_elsewhere(sell) -> None:
    """45,000 of the 1,25,000 are left: (60,000 - 45,000) x 12.5% x 1.04 = 1,950."""
    given = {"quantity": 100, "paid": 400, "bought": "2025-01-10", "price": 1000, **FREE}
    held = facts(sell(**given, other_long=80_000))
    assert held["Tax with cess"] == 1950 and held["Free amount used"] == 45_000
    assert (held["Taxed less from"], held["Less tax then"]) == ("2027-04-01", 1950)
    assert facts(sell(**given))["Tax with cess"] == 0


def test_a_loss_is_no_tax_and_lowers_that_of_other_gains(sell) -> None:
    given = {"quantity": 200, "paid": 500, "bought": "2026-11-20", "price": 400, **FREE}
    found = sell(**given)
    held, said = facts(found), found["payload"]
    assert held["Kind"] == "short-term loss" and held["Tax with cess"] == 0
    assert (
        "loss of ₹20,000" in said["headline"] and "₹20,000 is carried forward" in said["headline"]
    )
    assert "Sold before 21 Nov 2027 it is a short-term loss" in str(said["notes"])
    assert "Taxed less from" not in held
    found = sell(**given, other_short=50_000)
    assert facts(found)["Tax with cess"] == -20_000 * 0.20 * 1.04
    assert "lowers the tax on your other gains by ₹4,160" in found["payload"]["headline"]
    assert "carried forward" not in found["payload"]["headline"]


def test_a_long_loss_does_not_lower_a_short_gain(sell) -> None:
    given = {"quantity": 200, "paid": 500, "bought": "2024-11-20", "price": 400, **FREE}
    found = sell(**given, other_short=50_000)
    assert facts(found)["Tax with cess"] == 0
    assert "₹20,000 is carried forward" in found["payload"]["headline"]


def test_shares_from_before_2018_count_from_the_price_of_that_january(sell) -> None:
    """Paid 100, worth 400 on 31 January 2018, sold at 700: 300 for each of 1,000 is the gain."""
    given = {"quantity": 1000, "paid": 100, "bought": "2015-05-04", "price": 700, **FREE}
    held = facts(sell(**given, value_2018=400))
    assert held["Gain that counts for the tax"] == 300_000
    assert held["Tax with cess"] == (300_000 - 125_000) * 0.125 * 1.04
    assert held["Left of the gain after charges and tax"] == 600_000 - 22_750 - 800, "STT 100 + 700"
    # Sold below the value of that day, there is neither a gain nor a loss.
    assert facts(sell(**{**given, "price": 300}, value_2018=400))["Tax with cess"] == 0
    open_one = sell(**given)
    assert (open_one["status"], open_one["reason_code"]) == ("partial", "value_2018_missing")
    assert open_one["payload"]["headline"].startswith("At most, a long-term gain of ₹6,00,000")


def test_a_listed_bond(sell) -> None:
    """Long after twelve months at 12.5% without a free amount, before that the own rate."""
    given = {"kind": "listed_bond", "quantity": 100, "paid": 1000, "price": 1100, "top_rate": 30}
    held = facts(sell(**given, bought="2025-12-20"))
    assert held["Tax with cess"] == 10_000 * 0.125 * 1.04
    held = facts(sell(**given, bought="2026-01-20"))
    assert held["Tax with cess"] == 10_000 * 0.30 * 1.04
    assert (held["Taxed less from"], held["Less tax then"]) == ("2027-01-21", 3120 - 1300)
    assert "not counted" in held["Charges"]


def test_a_debt_fund_by_the_day_it_was_bought(sell) -> None:
    given = {"kind": "debt_fund", "quantity": 1, "paid": 200_000, "price": 230_000, **FREE}
    new = facts(sell(**given, bought="2024-01-15", top_rate=30))
    assert new["Tax with cess"] == 30_000 * 0.30 * 1.04
    assert new["Taxed less from"] == "no later day, by the rules of today"
    old = facts(sell(**given, bought="2022-01-14", top_rate=30))
    assert old["Kind"] == "long-term gain" and old["Tax with cess"] == 30_000 * 0.125 * 1.04
    assumed = sell(**given, bought="2024-01-15")
    assert assumed["reason_code"] == "own_rate_missing"
    assert "It counts 30%, the highest slab" in assumed["payload"]["headline"]


def test_an_equity_fund_pays_a_little_transaction_tax_and_stamp_duty(sell) -> None:
    """1,00,000 put in: stamp duty 5. 1,50,000 taken out: STT 0.001% is 1.50, so 2 rupees."""
    held = facts(sell(kind="equity_fund", quantity=1000, paid=100, bought="2026-05-04", price=150))
    assert held["Charges that lower the taxed gain"] == 5
    assert held["Transaction tax (STT), which does not lower it"] == 2
    assert held["Tax with cess"] == pytest.approx(49_995 * 0.20 * 1.04)
    assert "not counted" in held["Exit load"]


@pytest.mark.parametrize(
    ("income", "gain", "tax"),
    [(300_000, 150_000, 50_000 * 0.20 * 1.04), (0, 150_000, 0), (400_000, 150_000, 31_200)],
)
def test_what_is_left_of_the_first_slab_covers_a_gain_on_shares(sell, income, gain, tax) -> None:
    found = sell(quantity=100, paid=1000, price=1000 + gain / 100, bought="2026-06-01",
                 income=income, **FREE)  # fmt: skip
    assert facts(found)["Tax with cess"] == pytest.approx(tax)


@pytest.mark.parametrize(
    ("income", "tax"),
    [
        (900_000, 0),  # 10 lakh in all: the rebate takes it away.
        (1_190_000, (20_000 + 40_000 + 90_000 * 0.15) * 1.04),  # 12.9 lakh: no rebate any more.
        (1_110_000, 10_000 * 1.04),  # 12.1 lakh: never more than what is above 12 lakh.
        (2_500_000, 100_000 * 0.30 * 1.04),
        (1_550_000, (50_000 * 0.15 + 50_000 * 0.20) * 1.04),  # Over the edge of a slab.
    ],
)
def test_a_gain_that_is_taxed_like_income_goes_through_the_slabs(sell, income, tax) -> None:
    found = sell(kind="debt_fund", quantity=1, paid=100_000, price=200_000, bought="2024-06-03",
                 income=income, **FREE)  # fmt: skip
    assert found["reason_code"] == ""
    assert facts(found)["Tax with cess"] == pytest.approx(tax)


def test_what_a_high_or_a_border_income_changes_is_named_and_not_hidden(sell) -> None:
    given = {"quantity": 100, "paid": 1000, "price": 3000, "bought": "2026-06-01", **FREE}
    assert "surcharge" in str(sell(**given, income=5_000_000)["payload"]["notes"])
    assert "ends the waiver" in sell(**given, income=1_150_000)["payload"]["headline"]
    quiet = str(sell(**given, income=2_000_000)["payload"])
    assert "surcharge on the tax" not in quiet and "waive" not in quiet


def test_shares_of_a_saved_portfolio(db, web, founder, sell) -> None:
    data = portfolio_help.market()
    portfolio_help.saved(db, web, founder, data=data, holdings=portfolio_help.TYPED)
    given = {"portfolio": "Main", "symbol": "INFY", "price": 1500, "data": data}
    found = sell(**given, bought="2026-06-01", **FREE)
    held = facts(found)
    assert held["Price difference"] == 1000 and held["Tax with cess"] == 208
    assert "average of your portfolio" in str(found["payload"]["notes"])
    assert sell(**given, bought="2026-06-01", quantity=11)["reason_code"] == "too_many"
    assert sell(**{**given, "symbol": "TCS"}, bought="2026-06-01")["reason_code"] == "not_held"


def test_what_does_not_fit_is_refused_by_name(sell) -> None:
    one = {"quantity": 1, "paid": 100, "price": 110}
    assert sell(**one, bought="2026-12-26")["reason_code"] == "same_day"
    assert sell(**one, bought="2027-01-01")["reason_code"] == "days_in_order"
    assert sell(paid=100, price=110, after_months=2)["reason_code"] == "what_is_sold"
    assert sell(**{**one, "resident": False}, after_months=2)["reason_code"] == "not_resident"
    assert sell(**{**one, "bought": "2016-01-01"}, sold="2017-06-01")["payload"] is None


@pytest.mark.parametrize(
    ("given", "says"),
    [({"price": 110, "sold": "2027-01-01", "after_months": 2}, "the months after buying, not both"),
     ({"price": 110, "change_percent": 5, "after_months": 2}, "the change in percent, not both"),
     ({"after_months": 2}, "enter the price you sell at"),
     ({"price": 110}, "enter the day you bought"),
     ({"portfolio": "Mine", "bought": "2026-01-01"}, "enter the symbol"),
     ({"portfolio": "Mine", "symbol": "INFY"}, "enter the day you bought these shares")],
)  # fmt: skip
def test_what_is_missing_is_said_by_the_form_before_anything_is_read(sell, given, says) -> None:
    """In the Gym a refusal of the service counts as private, and no assistant could act on it."""
    with pytest.raises(ValidationError, match=says):
        sell(quantity=1, paid=100, **given)


def test_what_was_assumed_stands_in_the_facts(sell) -> None:
    held = facts(sell(quantity=100, paid=1500, change_percent=10, after_months=11))
    assert "not entered, so counted as zero" in held["Brokerage"]
    assert held["Depository charge for each share name sold, before GST"] == 3.5
    given = {"broker": {"flat": 0, "depository": 13}}
    held = facts(sell(quantity=100, paid=1500, change_percent=10, after_months=11, **given))
    assert held["Brokerage"] == "as you entered it"
    assert held["Depository charge for each share name sold, before GST"] == 13


def test_the_days_do_not_depend_on_the_clock_of_the_computer() -> None:
    assert saving.local_day("IN") == date(2026, 12, 26)


# Everything earned in the year, not only what the slabs tax


def test_gains_with_a_rate_of_their_own_count_for_the_limit_of_the_rebate(sell) -> None:
    """8 lakh and long gains of 5 lakh are above 12 lakh, so nothing is waived with or without
    this sale: the lakh of gold falls into the slab of 10%."""
    found = facts(sell(kind="gold", quantity=10, paid=6000, bought="2025-01-10", price=16000,
                       income=800_000, other_long=500_000, resident=True))  # fmt: skip
    assert found["Tax with cess"] == pytest.approx(100_000 * 0.10 * 1.04)


def test_a_gain_that_ends_the_rebate_brings_the_tax_on_the_other_income(sell) -> None:
    """11 lakh alone: 50,000 by the slabs, all waived. With a gain of 5 lakh nothing is."""
    given = {"kind": "gold_etf", "quantity": 100, "paid": 1000, "bought": "2024-06-10",
             "price": 6000, "income": 1_100_000, **FREE}  # fmt: skip
    made = sell(**given)
    found = facts(made)
    assert found["Of it, tax on your other income that was waived before"] == 52_000
    assert found["Tax with cess"] == pytest.approx((500_000 * 0.125 + 50_000) * 1.04)
    assert "₹52,000 of this tax is on your other income" in made["payload"]["headline"]


def test_a_little_above_the_limit_no_more_is_due_than_what_is_above(sell) -> None:
    """12 lakh and a gain of 10,000: tax of 60,000 and 1,250, and only 10,000 is above."""
    found = facts(sell(kind="gold_etf", quantity=100, paid=1000, bought="2024-06-10", price=1100,
                       income=1_200_000, resident=True, buying_charges=0,
                       selling_charges=0))  # fmt: skip
    assert found["Tax with cess"] == pytest.approx(10_000 * 1.04)


def test_with_a_slab_of_ones_own_the_waiver_is_named_and_not_counted(sell) -> None:
    made = sell(kind="share", quantity=100, paid=1000, bought="2024-06-10", price=4000,
                income=1_100_000, top_rate=20, resident=True)  # fmt: skip
    assert "no longer waived. That is not counted" in str(made["payload"]["notes"])


# What was assumed, and what is not known


def test_units_of_a_trust_from_before_2018_count_from_the_price_of_that_january(sell) -> None:
    made = sell(kind="trust", quantity=1000, paid=100, bought="2017-06-01", price=300,
                value_2018=250, resident=True)  # fmt: skip
    found = facts(made)
    assert found["Gain that counts for the tax"] == 50_000 and found["Tax with cess"] == 0
    assert "missing" not in made["payload"]["headline"]


def test_the_day_of_purchase_is_asked_for_and_never_taken_as_today_in_silence(sell) -> None:
    with pytest.raises(ValidationError, match="enter the day you bought"):
        sell(kind="gold", quantity=10, paid=6000, price=16000)
    planned = sell(quantity=100, paid=1500, change_percent=10, after_months=11)
    held = {f["label"]: f for f in planned["payload"]["facts"]}["Bought on"]
    assert "you gave no other day" in held["how"]


def test_charges_nobody_has_checked_are_named_in_a_sale(sell) -> None:
    made = sell(quantity=10, paid=1000, bought="2025-02-03", price=1200, sold="2025-06-02")
    assert "Not yet checked at the official page" in str(made["payload"]["notes"])


def test_a_loss_gives_no_free_amount_below_zero(sell) -> None:
    made = sell(quantity=100, paid=2000, bought="2024-06-10", price=1500, other_long=125_000)
    assert "Free amount used" not in facts(made)

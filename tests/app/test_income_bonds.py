"""Bonds, trusts and the comparison after tax, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.income import bonds, compare, trusts

from .fake_data import FakeData
from .service_help import run_capability

TODAY = D(2026, 12, 24)


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (bonds, compare, trusts):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def ask(db, founder, name, data=None, **given):
    run = run_capability(db, founder, f"income.{name}", given, data=data or FakeData(today=TODAY))
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def test_a_bond_on_its_coupon_day_by_hand(db, founder):
    """One yearly coupon left. 100 of face costs 98 and gives 107 in exactly one year: 9.18%."""
    result = ask(db, founder, "bond_ladder",
                 bonds="A, 1,00,000, 7, 2027-12-24, 98, times: 1, issuer: X")  # fmt: skip
    row = table(result, "By bond")[0]
    assert row[2] == round((107 / 98 - 1) * 100, 2) == 9.18
    assert (row[3], row[4], row[5]) == (0, 98000, 1)
    # One point more: 107 / 1.1018... against 98.
    assert row[6] == round((107 / (107 / 98 + 0.01) / 98 - 1) * 100, 2)
    assert table(result, "Money back by year") == [[2027, 100000, 7000]]
    assert any("X owes you 100%" in n for n in result["payload"]["notes"])


def test_ended_and_unpriced_bonds_are_named(db, founder):
    result = ask(db, founder, "bond_ladder",
                 bonds="Old, 1000, 7, 2020-01-01, 100\nNew, 1000, 7, 2030-01-01")  # fmt: skip
    assert (result["status"], result["payload"]["reason_code"]) == ("partial", "no_price")
    assert fact(result, "Average yield") is None
    said = " ".join(result["payload"]["notes"])
    assert "left out: Old" in said and "without a price: New" in said


def test_a_price_that_cannot_be_is_refused(db, founder):
    given = {"bonds": "A, 1000, 7, 2027-01-10, 480"}
    run = run_capability(db, founder, "income.bond_ladder", given, data=FakeData(today=TODAY))
    assert "no sensible yield" in run["reason"]


def test_deposit_bond_and_fund_after_tax_by_hand(db, founder):
    """Exactly one year, 30% slab and 4% cess, so 31.2% of what counts as income."""
    data = FakeData(today=TODAY)
    result = ask(db, founder, "compare", data, amount=100000, until="2027-12-24", top_rate=30,
                 deposit_rate=8, compounding=1, bond_coupon=7, bond_price=98, bond_times=1,
                 fund_return=8)  # fmt: skip
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert rows["Deposit"][1:3] == [8, round(8 * 0.688, 2)]
    assert rows["Debt fund"][1:3] == [8, round(8 * 0.688, 2)]
    # The bond: 7 of interest and 2 of gain, held for no more than twelve months, both at 31.2%.
    assert rows["Bond"][1:3] == [9.18, round((9 * 0.688) / 98 * 100, 2)]


def test_tax_paid_once_at_the_end_is_less_and_a_long_gain_has_its_own_rate(db, founder):
    result = ask(db, founder, "compare", amount=100000, until="2031-12-24", top_rate=30,
                 deposit_rate=7, compounding=1, bond_coupon=0, bond_price=70, bond_times=1,
                 fund_return=7, bond_listed=True)  # fmt: skip
    rows = {r[0]: r for r in table(result, "Side by side")}
    years = (D(2031, 12, 24) - TODAY).days / 365
    fund = 1 + (1.07**years - 1) * 0.688
    assert rows["Debt fund"][2] == pytest.approx((fund ** (1 / years) - 1) * 100, abs=0.006)
    assert rows["Debt fund"][2] > rows["Deposit"][2] == pytest.approx(7 * 0.688, abs=0.006)
    # A bond without interest: 30 of gain at 12.5% and cess.
    bond = (100 - 30 * 0.13) / 70
    assert rows["Bond"][2] == pytest.approx((bond ** (1 / years) - 1) * 100, abs=0.006)


def test_without_a_slab_the_highest_counts_and_one_thing_is_no_comparison(db, founder):
    given = {"amount": 100000, "until": "2029-12-24", "deposit_rate": 7, "fund_return": 7}
    result = ask(db, founder, "compare", **given)
    assert (result["status"], result["reason_code"]) == ("partial", "own_rate_missing")
    assert "30%, the highest slab" in result["payload"]["headline"]
    named = ask(db, founder, "compare", **given, top_rate=30, resident=True)
    assert named["status"] == "ok"
    assert table(named, "Side by side") == table(result, "Side by side")
    given.pop("fund_return")
    run = run_capability(db, founder, "income.compare", given, data=FakeData(today=TODAY))
    assert "at least two" in run["reason"]


@pytest.fixture
def units():
    made = FakeData(today=TODAY)
    for name, price in (("OFFICE", 400), ("ROADS", 100)):
        made.share(name, start=D(2025, 6, 2), days=408, price=price)
    for month in (2, 5, 8, 11):
        made.dividend("OFFICE", D(2026, month, 10), 5)
    return made


def test_what_a_trust_paid_and_what_of_it_was_your_own_money(db, founder, units):
    result = ask(db, founder, "trusts", units, holdings="OFFICE, 100, 350\nROADS, 100",
                 parts="OFFICE, 2026-11-10, interest: 2, capital: 1.5, dividend: 1.5\n"
                       "OFFICE, 2026-08-10, interest: 3, capital: 2")  # fmt: skip
    row = table(result, "By trust")[0]
    # 4 x 5 for one unit at 400.
    assert row[:5] == ["OFFICE", 40000, 80, 2000, 5]
    parts = {r[0]: r[1] for r in table(result, "What the money was")}
    assert parts == {"Interest": 500, "Dividend": 150, "Your own capital back": 350,
                     "Other": 0, "Not known": 1000}  # fmt: skip
    assert result["payload"]["reason_code"] == "not_all_known"
    assert any("ROADS" in n for n in result["payload"]["notes"])


def test_parts_that_do_not_add_up_are_refused(db, founder, units):
    given = {"holdings": "OFFICE, 100", "parts": "OFFICE, 2026-11-10, interest: 2"}
    run = run_capability(db, founder, "income.trusts", given, data=units)
    assert "add up to 2" in run["reason"] and "5" in run["reason"]


def test_trusts_without_a_known_payment_are_not_said_to_have_paid_nothing(db, founder, units):
    result = ask(db, founder, "trusts", units, holdings="ROADS, 100")
    assert result["payload"]["headline"].startswith("No payment of the last year is known")
    assert fact(result, "Paid in a year") is None and fact(result, "Yield") is None
    assert fact(result, "Income without your capital back") is None
    assert table(result, "What the money was") == []
    assert result["status"] == "partial"


def test_payments_from_the_notices_count_where_the_data_knows_none(db, founder, units):
    """2 + 1 + 3 for a unit, 100 units: 600, of which 100 is capital. The one of 2024 is too old."""
    result = ask(db, founder, "trusts", units, holdings="ROADS, 100",
                 parts="ROADS, 2026-11-10, interest: 2, capital: 1\n"
                       "ROADS, 2026-05-10, dividend: 3\nROADS, 2024-05-10, dividend: 9",
                 )  # fmt: skip
    assert fact(result, "Paid in a year") == 600
    assert fact(result, "Income without your capital back") == 500
    assert "paid ₹600" in result["payload"]["headline"]
    said = " ".join(result["payload"]["notes"])
    assert "Those you typed count" in said and "10 May 2024" in said

"""Every other form with tax in it asks for the slab, for where you live and for what the tax hangs
on. Without an answer the dearer case counts and the first line says so. Worked out by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.funds import gold
from finbuzz.services.income import compare, plan, trusts

from .fake_data import FakeData
from .service_help import run_capability

TODAY = D(2026, 12, 24)
ME = {"top_rate": 30, "resident": True}


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    for module in (gold, compare, plan, trusts):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


@pytest.fixture
def ask(db, founder):
    data = FakeData(today=TODAY)
    data.share("ABC", start=D(2025, 1, 1), days=516, price=100)
    data.share("OFFICE", name="Made-up Office REIT", start=D(2025, 1, 1), days=516, price=400)
    for day in (D(2026, 6, 4), D(2026, 11, 5)):
        data.dividend("ABC", day, 5)
        data.dividend("OFFICE", day, 5)

    def run(name, **given):
        made = run_capability(db, founder, name, given, data=data)
        payload = made["result"]["payload"]
        assert payload, made["reason"]
        return {f["label"]: f["value"] for f in payload["facts"]} | {
            "status": made["result"]["status"], "code": made["result"]["reason_code"],
            "first": payload["headline"], "notes": " ".join(payload["notes"]),
            "rows": {r[0]: r for t in payload["tables"] if t["title"] == "Side by side"
                     for r in t["rows"]},
        }  # fmt: skip

    return run


FORMS = {
    "income.plan": {"holdings": "ABC, 200"},
    "income.reinvest": {"symbol": "ABC", "quantity": 1000, "start": "2025-01-02"},
    "income.compare": {"amount": 100000, "until": "2029-12-24", "deposit_rate": 7,
                       "fund_return": 7},
    "funds.gold": {"gold_price": 10000, "etfs": "GOLDX, 0.01, 1, 100",
                   "bonds": "SGBX, 5000, 2028-12-24, 9800", "gold_grows": 5},
}  # fmt: skip


@pytest.mark.parametrize("name", FORMS)
def test_the_slab_and_where_you_live_are_asked(ask, name):
    known, open_ = ask(name, **FORMS[name], **ME), ask(name, **FORMS[name])
    assert (known["status"], "highest slab" in known["first"]) == ("ok", False)
    assert "30%, the highest slab" in open_["first"] and open_["status"] == "partial"
    assert "living in India" in open_["first"]
    figures = [k for k, v in known.items() if isinstance(v, (int, float))]
    assert [known[k] for k in figures] == [open_[k] for k in figures]
    assert known["rows"] == open_["rows"]


@pytest.mark.parametrize("name", FORMS)
def test_no_tax_is_shown_for_people_living_abroad(ask, name):
    said = ask(name, **FORMS[name], top_rate=30, resident=False)
    assert (said["status"], said["code"]) == ("partial", "not_resident")
    assert "before tax" in said["first"].lower() and "Left after tax" not in said


def test_the_first_line_of_the_plan_says_what_is_left(ask):
    # 200 x 10 = 2,000, less 31.2%.
    said = ask("income.plan", holdings="ABC, 200", **ME)
    assert said["Left after tax"] == 1376 and "₹1,376" in said["first"]


def test_the_gain_on_a_bond_that_may_not_be_listed(ask):
    given = {"amount": 100000, "until": "2031-12-24", "deposit_rate": 7, "bond_coupon": 0,
             "bond_price": 70, "bond_times": 1, **ME}  # fmt: skip
    years = (D(2031, 12, 24) - TODAY).days / 365

    def left(tax):
        return pytest.approx((((100 - 30 * tax * 1.04) / 70) ** (1 / years) - 1) * 100, abs=0.006)

    open_, yes = ask("income.compare", **given), ask("income.compare", **given, bond_listed=True)
    assert open_["rows"]["Bond"][2] == left(0.30) and yes["rows"]["Bond"][2] == left(0.125)
    assert "whether it is listed" in open_["first"] and open_["status"] == "partial"
    assert yes["status"] == "ok"
    # At a slab of 5% the listed bond is the dearer one.
    given["top_rate"] = 5
    assert ask("income.compare", **given)["rows"]["Bond"][2] == left(0.125)
    assert ask("income.compare", **given, bond_listed=False)["rows"]["Bond"][2] == left(0.05)


def test_capital_that_a_trust_pays_back_is_no_income(ask):
    said = ask("income.plan", holdings="OFFICE, 200\nABC, 200", **ME)
    assert said["Dividends of a year"] == 4000 and said["status"] == "partial"
    assert "₹2,000 of it is from trusts" in said["first"] and "capital" in said["first"]

    parts = ("OFFICE, 2026-06-04, interest: 1, dividend: 1, capital: 3\n"
             "OFFICE, 2026-11-05, interest: 1, dividend: 1, capital: 3")  # fmt: skip
    said = ask("income.plan", holdings="OFFICE, 200\nABC, 200", parts=parts, **ME)
    # 200 x 4 of income and 200 x 6 of capital, and 2,000 from the company.
    assert said["Dividends of a year"] == 2800 and said["status"] == "ok"
    assert said["Your own capital paid back"] == 1200
    assert said["Left after tax"] == round(2800 * 0.688, 2)
    alone = ask("income.trusts", holdings="OFFICE, 200", parts=parts)
    assert alone["Income without your capital back"] == 800

"""Facts about a person that the tax page asks for. Without an answer the dearer case is shown and
the first line says so. Every figure is worked out by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest

from finbuzz.services.tax import view

from .fake_data import FakeData
from .service_help import run_capability

D = date
TOLD = {"resident": True, "dividends": 0, "top_rate": 30}


@pytest.fixture(autouse=True)
def _on_christmas(monkeypatch):
    monkeypatch.setattr(view, "local_day", lambda market: D(2026, 12, 25))


@pytest.fixture
def ask(db, founder):
    def run(trades, year, *, data=None, **more):
        if data is None:
            data = FakeData(today=D(2026, 12, 25))
            data.share("ABC", start=D(2019, 1, 1), days=1800)
        text = "\n".join(["symbol,date,side,quantity,price", *trades])
        given = {"trades": text, "year": year, **TOLD, **more}
        given = {k: v for k, v in given.items() if v is not None}
        made = run_capability(db, founder, "tax.india", given, data=data)
        payload = made["result"]["payload"]
        assert payload, made["reason"]
        return {f["label"]: f["value"] for f in payload["facts"]} | {
            "status": made["result"]["status"], "first": payload["headline"],
            "notes": " ".join(payload["notes"]),
            "tables": {t["title"]: t["rows"] for t in payload["tables"]},
        }  # fmt: skip

    return run


def bond(ask, bought, given_back, *, kind="gold_bond", end="", **more):
    return ask(
        [f"SGB,{bought},buy,100,5000"], "2026-27", securities=f"SGB, {kind}",
        happened=f"redeemed, SGB, {given_back}, quantity: 100, price: 12000{end}", **more,
    )  # fmt: skip


TAXED = 700_000 * 0.125 * 1.04
"""100 x (12,000 - 5,000), all of it at 12.5% and 4% cess: 91,000."""


# A gold bond


def test_a_bond_held_for_its_eight_years_is_free(ask):
    said = bond(ask, "2018-05-04", "2026-05-04")
    assert (said["Tax in all"], said["Gains free of tax"], said["status"]) == (0, 700_000, "ok")


@pytest.mark.parametrize("bought", ["2020-11-10", "2023-06-05"])
def test_a_bond_held_for_less_is_taxed_and_the_first_line_says_why(ask, bought):
    said = bond(ask, bought, "2026-05-18")
    assert said["Tax in all"] == TAXED == 91_000
    assert "SGB" in said["first"] and "8 years" in said["first"]


def test_a_day_that_fits_both_is_asked_about_and_taxed_until_then(ask):
    # Some days short of eight years: the day the bond came, or bought soon after the issue.
    said = bond(ask, "2018-05-20", "2026-05-04")
    assert said["Tax in all"] == TAXED and said["status"] == "partial"
    assert "SGB" in said["first"] and "worse case" in said["first"]
    assert "bought_at_issue: yes" in said["notes"] and "kept_to_end: yes" in said["notes"]

    sure = bond(ask, "2018-05-20", "2026-05-04", kind="gold_bond, bought_at_issue: yes",
                end=", kept_to_end: yes")  # fmt: skip
    assert (sure["Tax in all"], sure["status"]) == (0, "ok")
    assert bond(ask, "2018-05-20", "2026-05-04", kind="gold_bond, bought_at_issue: no")[
        "Tax in all"] == TAXED  # fmt: skip


def test_an_answer_that_the_days_contradict_is_not_believed(ask):
    said = bond(ask, "2023-06-05", "2026-05-18", kind="gold_bond, bought_at_issue: yes",
                end=", kept_to_end: yes")  # fmt: skip
    assert said["status"] == "partial" and "SGB" in said["first"]
    assert "3.0 years" in said["tables"]["No result for these"][0][1]


def test_before_april_2026_everyone_was_free(ask):
    said = ask(["SGB,2020-11-10,buy,100,5000"], "2025-26", securities="SGB, gold_bond",
               happened="redeemed, SGB, 2025-11-18, quantity: 100, price: 12000")  # fmt: skip
    assert (said["Tax in all"], said["status"]) == (0, "ok")


# Listed or not


NOT_IN_THE_DATA = ["MADEUP,2025-01-06,buy,100,1000", "MADEUP,2026-06-10,sell,100,3000"]


def test_a_share_the_data_does_not_know_may_not_be_listed(ask):
    # Held 17 months. Listed: long, 2,00,000 - 1,25,000 at 12.5%. Not listed: short, all at 30%.
    listed, other = 75_000 * 0.125 * 1.04, 200_000 * 0.30 * 1.04
    said = ask(NOT_IN_THE_DATA, "2026-27", securities="MADEUP, share")
    assert (said["Tax in all"], said["status"]) == (other, "partial") and other == 62_400
    assert "MADEUP as a share that is not listed" in said["first"]
    said = ask(NOT_IN_THE_DATA, "2026-27", securities="MADEUP, share, listed: yes")
    assert said["Tax in all"] == listed == 9_750 and "not listed" not in said["first"]
    for kind in ("share, listed: no", "unlisted_share"):
        said = ask(NOT_IN_THE_DATA, "2026-27", securities=f"MADEUP, {kind}")
        assert said["Tax in all"] == other and "worse case" not in said["first"]


def test_a_share_with_another_kind_in_the_data_is_not_taken_for_one(ask):
    data = FakeData(today=D(2026, 12, 25))
    data.share("GOLDX", kind="etf", start=D(2024, 1, 1), days=700)
    said = ask(["GOLDX,2025-08-04,buy,10,100", "GOLDX,2026-06-10,sell,10,200"], "2026-27",
               securities="GOLDX, share", data=data)  # fmt: skip
    assert "GOLDX" in said["first"] and said["status"] == "partial"
    assert "the data calls it" in said["tables"]["No result for these"][0][1]


def test_a_trust_that_the_exchange_names_is_taxed_as_one(ask):
    # Units of a REIT held 13 months: long, (400 - 300) x 100 = 10,000, below the free 1,25,000.
    data = FakeData(today=D(2026, 12, 25))
    data.share("EMBASSY", kind="reit", start=D(2024, 1, 1), days=700)
    trades = ["EMBASSY,2025-08-04,buy,100,300", "EMBASSY,2026-09-10,sell,100,400"]
    said = ask(trades, "2026-27", data=data)
    assert said["Tax in all"] == 0 and "No result for these" not in said["tables"]
    said = ask(trades, "2026-27", securities="EMBASSY, share", data=data)
    assert "the data calls it trust" in said["tables"]["No result for these"][0][1]


# Which sort of fund


@pytest.mark.parametrize(("slab", "tax"), [(30, 0.30), (5, 0.20)])
def test_a_fund_of_an_unknown_sort_counts_as_the_dearest(ask, slab, tax):
    # Held four months. As a debt fund at the slab, as a share fund at 20%.
    trades = ["120001,2026-04-06,buy,1000,100", "120001,2026-08-10,sell,1000,150"]
    said = ask(trades, "2026-27", securities="120001, fund", top_rate=slab)
    assert said["Tax in all"] == pytest.approx(50_000 * tax * 1.04)
    assert said["status"] == "partial" and "120001 as" in said["first"]


def test_a_fund_that_the_data_knows_is_asked_about_in_the_same_way(ask):
    data = FakeData(today=D(2026, 12, 25))
    data.share("120001", kind="fund", start=D(2026, 1, 1), days=5)
    trades = ["120001,2026-04-06,buy,1000.5,100", "120001,2026-08-10,sell,1000.5,150"]
    said = ask(trades, "2026-27", data=data)
    assert said["Tax in all"] == pytest.approx(50_025 * 0.30 * 1.04, abs=0.01)
    assert "120001 as a debt fund" in said["first"]


# Your slab, where you live, dividends, returns


DEBT = ["120001,2026-04-06,buy,1000,100", "120001,2026-08-10,sell,1000,150"]


def test_without_a_slab_the_highest_one_counts(ask):
    said = ask(DEBT, "2026-27", securities="120001, debt_fund", top_rate=None)
    assert said["Tax in all"] == 50_000 * 0.30 * 1.04 == 15_600
    assert "30%" in said["first"] and said["status"] == "partial"
    # Where nothing is taxed at it, nobody has to say it.
    shares = ["ABC,2025-05-05,buy,10,100", "ABC,2025-09-01,sell,10,200"]
    assert ask(shares, "2025-26", top_rate=None)["status"] == "ok"


def test_where_you_live_is_asked(ask):
    shares = ["ABC,2025-05-05,buy,10,100", "ABC,2025-09-01,sell,10,200"]
    said = ask(shares, "2025-26", resident=None)
    assert "If you lived in India" in said["first"] and said["status"] == "partial"


def test_living_abroad_is_refused(db, founder):
    given = {"trades": "symbol,date,side,quantity,price\nABC,2025-05-05,buy,10,100", **TOLD}
    run = run_capability(db, founder, "tax.india", given | {"resident": False}, data=FakeData())
    assert run["result"]["payload"] is None and "living in India" in run["reason"]


def test_dividends_nobody_entered_are_looked_up(ask):
    data = FakeData(today=D(2026, 12, 25))
    data.share("ITC", start=D(2023, 1, 2), days=1000, price=400)
    data.dividend("ITC", D(2026, 6, 4), 7.5)  # Held 200: 1,500.
    data.dividend("ITC", D(2026, 8, 10), 6.5)  # Sold a week before.
    data.dividend("ITC", D(2025, 6, 4), 7.5)  # The year before.
    trades = ["ITC,2023-06-01,buy,200,400", "ITC,2026-08-03,sell,200,430"]
    said = ask(trades, "2026-27", dividends=None, data=data)
    assert said["Dividends"] == 1_500 and said["Tax in all"] == 1_500 * 0.30 * 1.04
    assert "₹1,500" in said["first"] and said["status"] == "partial"
    assert ask(trades, "2026-27", dividends=0, data=data)["Tax in all"] == 0
    none = ask(["ABC,2025-05-05,buy,10,100", "ABC,2025-09-01,sell,10,200"], "2025-26",
               dividends=None)  # fmt: skip
    assert "dividends" not in none["first"] and "no dividend" in none["notes"]


def test_a_loss_of_the_trades_needs_a_return_filed_in_time(ask):
    trades = ["ABC,2023-06-01,buy,100,500", "ABC,2023-09-01,sell,100,100",
              "ABC,2025-05-02,buy,100,100", "ABC,2025-09-01,sell,100,700"]  # fmt: skip
    with_loss, without = 20_000 * 0.2 * 1.04, 60_000 * 0.2 * 1.04
    said = ask(trades, "2025-26")
    assert said["Tax in all"] == without == 12_480 and "filed in time" in said["first"]
    assert ask(trades, "2025-26", filed_in_time=False)["Tax in all"] == without
    sure = ask(trades, "2025-26", filed_in_time=True)
    assert (sure["Tax in all"], sure["status"]) == (with_loss, "ok") and with_loss == 4_160


def test_a_loss_from_your_return_stands_for_the_loss_of_the_trades(ask):
    trades = ["ABC,2023-06-01,buy,100,500", "ABC,2023-09-01,sell,100,100",
              "ABC,2025-05-02,buy,100,100", "ABC,2025-09-01,sell,100,700"]  # fmt: skip
    said = ask(trades, "2025-26", old_losses="2023-24, 45000, 0")
    assert said["Tax in all"] == 15_000 * 0.2 * 1.04 and said["status"] == "ok"


def test_a_high_income_is_named_in_the_first_line(ask):
    shares = ["ABC,2025-05-05,buy,10,100", "ABC,2025-09-01,sell,10,200"]
    said = ask(shares, "2025-26", income=6_000_000)
    assert "surcharge" in said["first"] and said["status"] == "partial"


# What companies pay back, and losses


def test_a_sale_on_the_exchange_on_the_day_of_a_buyback_is_a_sale(ask):
    said = ask(["ABC,2022-01-10,buy,200,300", "ABC,2024-11-20,sell,100,480"], "2024-25",
               happened="buyback, ABC, 2024-11-20, quantity: 100, price: 500")  # fmt: skip
    # The company: 50,000 is a dividend, 30,000 a long loss. The exchange: 18,000 long.
    assert said["Dividends"] == 50_000 and said["Losses to carry forward"] == 12_000
    assert said["Tax in all"] == 15_600


def test_shares_bought_on_the_day_of_a_buyback_are_no_day_trade(ask):
    said = ask(["ABC,2022-01-10,buy,100,300", "ABC,2026-05-20,buy,100,450"], "2026-27",
               happened="buyback, ABC, 2026-05-20, quantity: 100, price: 500")  # fmt: skip
    assert said["Long-term gains"] == 20_000


def test_both_orders_of_a_short_loss_are_worked_out(ask):
    data = FakeData(today=D(2026, 12, 25))
    for name in ("ABC", "PQR"):
        data.share(name, start=D(2019, 1, 1), days=1800)
    said = ask([
        "PQR,2025-05-05,buy,100,1000", "PQR,2025-08-05,sell,100,500",
        "100001,2024-05-06,buy,1000,100", "100001,2025-08-05,sell,1000,150",
        "ABC,2022-05-05,buy,1000,100", "ABC,2025-08-05,sell,1000,275",
    ], "2025-26", securities="100001, debt_fund", top_rate=5, data=data)  # fmt: skip
    # Against the short gain first: 1,75,000 - 1,25,000 at 12.5%. Against the long one: 5%.
    assert said["Tax in all"] == 50_000 * 0.125 * 1.04 == 6_500
    assert "₹2,600" in said["notes"] and "ask your tax adviser" in said["notes"]
    assert said["Tax with the other order of losses"] == 2_600


def test_a_bond_linked_to_a_market_is_taxed_at_the_slab(ask):
    trades = ["MLD1,2024-05-10,buy,100,1000", "MLD1,2025-12-20,sell,100,1200"]
    said = ask(trades, "2025-26", securities="MLD1, market_linked")
    assert said["Tax in all"] == 20_000 * 0.30 * 1.04
    plain = ask(trades, "2025-26", securities="MLD1, listed_bond")
    assert plain["Tax in all"] == 20_000 * 0.125 * 1.04 and "market_linked" in plain["notes"]


def test_tax_already_taken_off_dividends_stands_beside_the_total(ask):
    shares = ["ABC,2025-05-05,buy,10,100"]
    said = ask(shares, "2025-26", dividends=100_000)
    assert said["Tax in all"] == 31_200 and "10%" in said["notes"]
    assert "taken off" in said["notes"]
    said = ask(shares, "2025-26", dividends=100_000, taken_off=10_000)
    assert said["Left to pay"] == 21_200
    assert ask(shares, "2025-26", dividends=10_000, taken_off=5_000)["To get back"] == 1_880


@pytest.mark.parametrize(("sold", "year"), [("2023-08-01", "2023-24"), ("2025-08-01", "2025-26")])
def test_the_bonus_rule_of_shares_names_both_days_it_may_begin(ask, sold, year):
    y = sold[:4]
    said = ask([f"ABC,{y}-05-04,buy,100,200", f"ABC,{sold},sell,100,100"], year,
               happened=f"bonus, ABC, {y}-06-01, new: 1, held: 1")  # fmt: skip
    # The dearer case: the loss does not count.
    assert said["Losses to carry forward"] == 0 and said["status"] == "partial"
    assert "1 April 2022" in said["notes"] and "1 April 2026" in said["notes"]
    assert "ABC" in said["first"]

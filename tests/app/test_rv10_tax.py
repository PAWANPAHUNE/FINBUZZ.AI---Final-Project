"""Review of part 10: tax cases worked by hand. A failure is a finding."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest

from finbuzz.services.tax import view

from .fake_data import FakeData
from .service_help import run_capability

D = date


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    monkeypatch.setattr(view, "local_day", lambda market: D(2026, 12, 25))


def page(db, founder, trades, year, *, columns="", data=None, **more):
    head = "symbol,date,side,quantity,price" + columns
    if data is None:
        data = FakeData(today=D(2026, 12, 25))
        for s in ("ABC", "XYZ", "PQR"):
            data.share(s, start=D(2015, 1, 1), days=3100)
    run = run_capability(
        db,
        founder,
        "tax.india",
        {"trades": "\n".join([head, *trades]), "year": year, **more},
        data=data,
    )
    r = run["result"]
    if not r["payload"]:
        return {"status": r["status"], "reason": run["reason"]}
    p = r["payload"]
    return {f["label"]: f["value"] for f in p["facts"]} | {
        "status": r["status"],
        "why": r["reason_code"],
        "headline": p["headline"],
        "notes": " ".join(p["notes"]),
        "t": {t["title"]: t["rows"] for t in p["tables"]},
    }


def near(a, b):
    assert a is not None and abs(a - b) < 0.02, f"came {a}, right {b}"


def test_a_shares_and_fund_across_the_day_share_the_free_amount(db, founder):
    # fund 15 Apr 2024: +90,000 at 10; share 5 Aug 2024: +100,000 at 12.5; share short 1 Aug
    # +20,000 at 20
    said = page(
        db,
        founder,
        [
            "120001,2020-01-10,buy,1000,100",
            "120001,2024-04-15,sell,1000,190",
            "ABC,2021-01-11,buy,1000,100",
            "ABC,2024-08-05,sell,1000,200",
            "XYZ,2024-05-06,buy,100,200",
            "XYZ,2024-08-01,sell,100,400",
        ],
        "2024-25",
        securities="120001, equity_fund",
    )
    # 1,25,000: 1,00,000 to the 12.5% part, 25,000 to the 10% part -> 65,000 x 10% = 6,500; 4,000
    near(said["Tax in all"], (6_500 + 4_000) * 1.04)


def test_b_fund_of_before_2018_sold_below_cost(db, founder):
    said = page(
        db,
        founder,
        ["120001,2016-06-10,buy,1000,300", "120001,2025-06-10,sell,1000,250"],
        "2025-26",
        securities="120001, equity_fund, 500",
    )
    near(said["Long-term gains"], -50_000)


@pytest.mark.parametrize(
    ("bought", "sold", "year", "tax"),
    [
        ("2022-09-12", "2024-11-20", "2024-25", 10_000 * 0.125),  # 26 months, after the day: long
        ("2023-01-10", "2024-11-20", "2024-25", 10_000 * 0.30),  # 22 months: short, slab
        ("2021-12-10", "2024-07-10", "2024-25", 10_000 * 0.30),  # 31 months, before the day: short
        ("2023-05-10", "2026-06-10", "2026-27", 10_000 * 0.30),  # bought after April 2023
    ],
)
def test_c_debt_fund(db, founder, bought, sold, year, tax):
    said = page(
        db,
        founder,
        [f"100001,{bought},buy,1000,40", f"100001,{sold},sell,1000,50"],
        year,
        securities="100001, debt_fund",
        top_rate=30,
    )
    near(said["Tax in all"], tax * 1.04)


@pytest.mark.parametrize(
    ("kind", "bought", "sold", "year", "rate"),
    [
        ("gold_fund", "2023-06-10", "2025-02-20", "2024-25", 0.30),
        ("gold_fund", "2023-06-10", "2025-07-20", "2025-26", 0.125),  # 25 months, narrower meaning
        ("gold_fund", "2024-01-10", "2025-07-20", "2025-26", 0.30),  # 18 months: short
        ("gold_etf", "2022-08-10", "2024-08-20", "2024-25", 0.125),
        ("gold_etf", "2022-08-10", "2024-07-10", "2024-25", 0.30),  # 23 months, needed 36
        ("listed_bond", "2024-05-10", "2025-06-20", "2025-26", 0.125),  # 13 months
        ("listed_bond", "2024-08-10", "2025-06-20", "2025-26", 0.30),
        ("unlisted_bond", "2020-05-10", "2025-06-20", "2025-26", 0.30),
    ],
)
def test_d_gold_and_bonds(db, founder, kind, bought, sold, year, rate):
    said = page(
        db,
        founder,
        [f"QQ,{bought},buy,100,1000", f"QQ,{sold},sell,100,1200"],
        year,
        securities=f"QQ, {kind}",
        top_rate=30,
    )
    near(said["Tax in all"], 20_000 * rate * 1.04)


@pytest.mark.parametrize(("year", "left"), [("2024-25", 0), ("2025-26", None)])
def test_e_eighth_and_ninth_year(db, founder, year, left):
    # loss of 2016-17: usable through 2024-25, gone in 2025-26. Short gain 50,000 at 20%.
    y = int(year[:4])
    said = page(
        db,
        founder,
        [f"ABC,{y}-08-10,buy,100,500", f"ABC,{y}-11-10,sell,100,1000"],
        year,
        old_losses="2016-17, 30000, 0",
    )
    near(said["Tax in all"], (20_000 if left == 0 else 50_000) * 0.2 * 1.04)


def test_f_a_loss_of_a_later_year_must_not_lower_an_earlier_one(db, founder):
    # Trades: gain of 40,000 in 2021-22. Old loss typed: 2022-23, 40,000. Year asked: 2024-25
    # with gain 40,000.
    said = page(
        db,
        founder,
        [
            "ABC,2021-05-10,buy,100,100",
            "ABC,2021-08-10,sell,100,500",
            "XYZ,2024-08-10,buy,100,100",
            "XYZ,2024-11-11,sell,100,500",
        ],
        "2024-25",
        old_losses="2022-23, 40000, 0",
    )
    near(said["Tax in all"], 0)


def test_g_two_accounts_split_and_bonus(db, founder):
    # A: 100 at 1000 (2022), B: 50 at 2000 (2024-02). Split 1->2 on 2024-03-01: A 200 at 500, B
    # 100 at 1000.
    # Bonus 1:1 on 2024-05-02: A +200, B +100 at nil. Sold from B on 2024-09-02: 150 at 600.
    # B: 100 originals (held 6 months: short): 60,000 - 1,00,000 = -40,000; 50 bonus: 30,000 short.
    said = page(
        db,
        founder,
        [
            "ABC,2022-01-10,buy,100,1000,A",
            "ABC,2024-02-05,buy,50,2000,B",
            "ABC,2024-09-02,sell,150,600,B",
        ],
        "2024-25",
        columns=",account",
        happened="split, ABC, 2024-03-01, new: 2, held: 1\nbonus, ABC, 2024-05-02, new: 1, held: 1",
    )
    # Changed after finding 16: B was bought three months before the bonus and bonus shares are
    # still held, so the loss of 40,000 may not count. The dearer case is shown, both days named.
    near(said["Short-term gains"], 30_000)
    near(said["Long-term gains"], 0)
    assert "1 April 2022" in said["notes"] and said["status"] == "partial"


@pytest.mark.parametrize("day", ["2024-09-20", "2024-11-20", "2026-05-20"])
def test_h_buyback(db, founder, day):
    year = {"2024-09-20": "2024-25", "2024-11-20": "2024-25", "2026-05-20": "2026-27"}[day]
    said = page(
        db,
        founder,
        ["ABC,2022-01-10,buy,100,300"],
        year,
        top_rate=30,
        happened=f"buyback, ABC, {day}, quantity: 100, price: 500",
    )
    if day == "2024-09-20":
        assert said.get("status") != "ok"  # the company paid; exempt; not covered -> named
    elif day == "2024-11-20":
        near(said["Dividends"], 50_000)
        near(said["Losses to carry forward"], 30_000)
        near(said["Tax in all"], 15_600)
    else:
        near(said["Long-term gains"], 20_000)
        near(said["Tax in all"], 0)


def test_i_a_sale_on_the_exchange_on_the_day_of_a_buyback(db, founder):
    # 100 back to the company at 500 (dividend 50,000, loss 30,000) and 100 sold at 480
    # (+18,000 long)
    said = page(
        db,
        founder,
        ["ABC,2022-01-10,buy,200,300", "ABC,2024-11-20,sell,100,480"],
        "2024-25",
        top_rate=30,
        happened="buyback, ABC, 2024-11-20, quantity: 100, price: 500",
    )
    near(said["Dividends"], 50_000)


def test_j_gold_bond_bought_on_the_exchange_and_paid_back_after_april_2026(db, founder):
    # Finance Act 2026: only who bought at issue and held to the end is free. The form is silent.
    said = page(
        db,
        founder,
        ["SGBMAY26,2023-06-05,buy,100,6000"],
        "2026-27",
        top_rate=30,
        securities="SGBMAY26, gold_bond",
        happened="redeemed, SGBMAY26, 2026-05-08, quantity: 100, price: 12000",
    )
    ok = said["Tax in all"] and abs(said["Tax in all"] - 600_000 * 0.125 * 1.04) < 1
    assert ok or said["status"] != "ok" or "issue" in said["notes"].lower(), said["headline"]


def test_k_gold_bond_given_back_early_after_april_2026(db, founder):
    said = page(
        db,
        founder,
        ["SGBNOV28,2020-11-10,buy,100,5000"],
        "2026-27",
        top_rate=30,
        securities="SGBNOV28, gold_bond",
        happened="redeemed, SGBNOV28, 2026-05-18, quantity: 100, price: 12000",
    )
    ok = said["Tax in all"] and said["Tax in all"] > 80_000
    assert ok or said["status"] != "ok" or "end" in said["notes"].lower(), said["headline"]


def test_l_bonus_stripping_when_the_bonus_is_sold_later_in_the_year(db, founder):
    # Bought 4 May 2026, bonus 1:1 on 1 Jun, originals sold 1 Jul at a loss while the bonus is held:
    # the loss of 10,000 does not count and becomes the cost of the bonus shares sold on 1 Dec.
    trades = [
        "ABC,2026-05-04,buy,100,200",
        "ABC,2026-07-01,sell,100,100",
        "ABC,2026-12-01,sell,100,150",
    ]
    said = page(db, founder, trades, "2026-27", happened="bonus, ABC, 2026-06-01, new: 1, held: 1")
    # right: 15,000 - 10,000 = 5,000 short -> same as counting the loss; so tax is the same here
    near(said["Tax in all"], 5_000 * 0.2 * 1.04)


def test_m_bonus_stripping_loss_not_named_when_the_bonus_is_kept_past_the_sale(db, founder):
    # as before, but 1 of 100 bonus shares sold before the originals; the rest later at the
    # same price
    trades = [
        "ABC,2026-05-04,buy,100,200",
        "ABC,2026-07-01,sell,100,100",
        "XYZ,2026-05-04,buy,100,100",
        "XYZ,2026-08-03,sell,100,200",
    ]
    said = page(db, founder, trades, "2026-27", happened="bonus, ABC, 2026-06-01, new: 1, held: 1")
    near(said["Tax in all"], 10_000 * 0.2 * 1.04)


def test_n_foreign_share_called_share(db, founder):
    data = FakeData(today=D(2026, 12, 25))
    data.share("AAPL", start=D(2023, 1, 2), days=900, market="US")
    said = page(
        db,
        founder,
        ["AAPL,2025-01-06,buy,10,200", "AAPL,2026-06-01,sell,10,300"],
        "2026-27",
        data=data,
    )
    assert "nothing says" in str(said["t"].get("No result for these"))


def test_o_listed_market_linked_debenture_is_named(db, founder):
    said = page(
        db,
        founder,
        ["MLD1,2024-05-10,buy,100,1000", "MLD1,2025-12-20,sell,100,1200"],
        "2025-26",
        securities="MLD1, listed_bond",
        top_rate=30,
    )
    assert "linked" in said["notes"].lower()


def test_p_dividend_with_tax_taken_off(db, founder):
    said = page(
        db, founder, ["ABC,2025-05-05,buy,10,100"], "2025-26", dividends=100_000, top_rate=30
    )
    near(said["Tax in all"], 31_200)
    assert "taken off" in said["notes"].lower() or "deducted" in said["notes"].lower(), (
        "the 10% already paid is not named next to the total"
    )


def test_q_a_short_loss_goes_where_it_saves_most(db, founder):
    # loss 50,000 short; short gain 50,000 at 5% slab (debt fund), long gain 1,75,000 at 12.5%
    # above 1,25,000
    said = page(
        db,
        founder,
        [
            "PQR,2025-05-05,buy,100,1000",
            "PQR,2025-08-05,sell,100,500",
            "100001,2024-05-06,buy,1000,100",
            "100001,2025-08-05,sell,1000,150",
            "ABC,2022-05-05,buy,1000,100",
            "ABC,2025-08-05,sell,1000,275",
        ],
        "2025-26",
        securities="100001, debt_fund",
        top_rate=5,
    )
    # Changed by the lead: the first line shows the higher tax and the text names the lower one.
    near(said["Tax in all"], 50_000 * 0.125 * 1.04)
    near(said["Tax with the other order of losses"], 50_000 * 0.05 * 1.04)
    assert "₹2,600" in said["notes"] and "ask your tax adviser" in said["notes"]

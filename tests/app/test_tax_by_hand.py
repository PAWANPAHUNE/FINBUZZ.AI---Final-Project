"""Twelve Indian tax cases worked by hand, then compared with what the tax page says.

Every figure is worked out here with plain arithmetic, step by step, without any formula of
Finbuzz. The rules, as published by the tax department:

LONG   the rates, the free amount and the value of 31 January 2018
FAQ    what changed on 23 July 2024, answered by the Central Board of Direct Taxes on 24 July 2024
FUNDS  units bought since 1 April 2023, in the memorandum to the Finance Bill of July 2024
INDEX  the cost inflation index

On 2026-12-25 the sites of the tax department and of the press office refused a program (403). LONG
and FAQ were compared through a search engine's extract of them, FUNDS was read before by the
builder of the rule book, and the two index values were not read on the official page.
"""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest

from finbuzz.services.tax import view

from .fake_data import FakeData
from .service_help import run_capability

LONG = "https://www.incometaxindia.gov.in/w/tax-on-long-term-capital-gains%E2%80%8B"
FAQ = "https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2036604"
FUNDS = "https://www.indiabudget.gov.in/budget2024-25/doc/memo.pdf"
INDEX = "https://www.incometaxindia.gov.in/w/view-all-cii"


@pytest.fixture(autouse=True)
def _on_christmas(monkeypatch):
    monkeypatch.setattr(view, "local_day", lambda market: date(2026, 12, 25))


def page(db, founder, trades, year, *, columns="", **more):
    """What the page shows for these trades, by the label of the figure."""
    head = "symbol,date,side,quantity,price" + columns
    data = FakeData(today=date(2026, 12, 25))
    data.share("ABC", start=date(2019, 1, 1), days=1800)
    data.share("XYZ", start=date(2019, 1, 1), days=1800)
    run = run_capability(db, founder, "tax.india",
                         {"trades": "\n".join([head, *trades]), "year": year,
                          "resident": True, "filed_in_time": True, **more},
                         data=data)  # fmt: skip
    result = run["result"]
    assert result["payload"], run["reason"]
    return {f["label"]: f["value"] for f in result["payload"]["facts"]} | {
        "status": result["status"], "tables": {t["title"]: t["rows"] for t in
                                               result["payload"]["tables"]},
    }  # fmt: skip


def test_1_a_short_gain_on_the_last_day_of_the_old_rate(db, founder):
    """Sold on 22 July 2024: 15% (FAQ, question on the rate for listed shares)."""
    gain = 100 * 700 - 100 * 500  # 20,000
    tax = gain * 15 / 100  # 3,000
    cess = tax * 4 / 100  # 120
    assert (gain, tax, cess) == (20_000, 3_000, 120)
    said = page(db, founder, ["ABC,2024-01-10,buy,100,500", "ABC,2024-07-22,sell,100,700"],
                "2024-25")  # fmt: skip
    assert said["Short-term gains"] == gain and said["Tax at fixed rates"] == tax
    assert said["Tax in all"] == tax + cess == 3_120


def test_2_the_same_sale_one_day_later(db, founder):
    """Sold on 23 July 2024: 20% (FAQ)."""
    gain = 100 * 700 - 100 * 500
    tax = gain * 20 / 100  # 4,000
    said = page(db, founder, ["ABC,2024-01-10,buy,100,500", "ABC,2024-07-23,sell,100,700"],
                "2024-25")  # fmt: skip
    assert said["Tax in all"] == tax * 1.04 == 4_160


def test_3_long_gains_on_both_sides_of_the_day_share_one_free_amount(db, founder):
    """1,25,000 are free for the whole year 2024-25, not once for each half (FAQ, LONG)."""
    before = 1_000 * 300 - 1_000 * 150  # 1,50,000 on 10 June 2024, at 10%
    after = 1_000 * 400 - 1_000 * 250  # 1,50,000 on 10 September 2024, at 12.5%
    assert before == after == 150_000
    # The free amount goes to the dearer half. The law leaves that open; this is the lower tax.
    left_after = after - 125_000  # 25,000
    tax = before * 10 / 100 + left_after * 12.5 / 100  # 15,000 + 3,125
    assert tax == 18_125
    said = page(db, founder, [
        "ABC,2022-01-10,buy,1000,150", "ABC,2024-06-10,sell,1000,300",
        "XYZ,2022-01-10,buy,1000,250", "XYZ,2024-09-10,sell,1000,400",
    ], "2024-25")  # fmt: skip
    assert said["Free amount used"] == 125_000
    assert said["Tax in all"] == round(tax * 1.04, 2) == 18_850


def test_4_a_debt_fund_of_before_april_2023_with_the_index(db, founder):
    """Held more than 36 months and sold before 23 July 2024: 20% of the gain above the cost
    raised by the index (LONG). Index of 2019-20: 289, of 2024-25: 363 (INDEX)."""
    cost = 1_000 * 40  # 40,000
    raised = cost * 363 / 289  # 50,242.21
    gain = 1_000 * 60 - raised  # 9,757.79
    tax = gain * 20 / 100  # 1,951.56
    said = page(db, founder, ["100001,2019-06-10,buy,1000,40", "100001,2024-07-15,sell,1000,60"],
                "2024-25", securities="100001, debt_fund")  # fmt: skip
    assert said["Long-term gains"] == round(gain, 2) == 9_757.79
    assert said["Tax in all"] == round(tax * 1.04, 2) == 2_029.62


def test_5_the_same_fund_sold_after_the_day(db, founder):
    """Sold on 15 October 2024, held more than 24 months: 12.5% of the whole gain (FAQ)."""
    gain = 1_000 * 60 - 1_000 * 40  # 20,000
    tax = gain * 12.5 / 100  # 2,500
    said = page(db, founder, ["100001,2019-06-10,buy,1000,40", "100001,2024-10-15,sell,1000,60"],
                "2024-25", securities="100001, debt_fund")  # fmt: skip
    assert said["Tax in all"] == tax * 1.04 == 2_600


@pytest.mark.parametrize(("bought", "held_long"), [("2023-03-31", True), ("2023-04-03", False)])
def test_6_a_debt_fund_bought_just_before_or_after_april_2023(db, founder, bought, held_long):
    """Units bought since 1 April 2023 are taxed like income however long they were held (FUNDS).
    Both are sold on 10 June 2025, more than 24 months later, by a person in the 30% slab."""
    gain = 1_000 * 60 - 1_000 * 40  # 20,000
    tax = gain * 12.5 / 100 if held_long else gain * 30 / 100  # 2,500 or 6,000
    said = page(db, founder, [f"100001,{bought},buy,1000,40", "100001,2025-06-10,sell,1000,60"],
                "2025-26", securities="100001, debt_fund", top_rate=30)  # fmt: skip
    assert said["Tax in all"] == tax * 1.04 == (2_600 if held_long else 6_240)


@pytest.mark.parametrize(
    ("sold", "year", "tax"),
    [
        # Until 31 March 2025 a gold ETF bought after April 2023 counts among those funds.
        ("2025-03-20", "2024-25", 1_000 * (70 - 50) * 30 / 100),
        # Since then only funds that hold mostly debt. Listed units are long after 12 months.
        ("2025-04-21", "2025-26", 1_000 * (70 - 50) * 12.5 / 100),
    ],
)
def test_7_a_gold_etf_changes_with_the_financial_year(db, founder, sold, year, tax):
    """FUNDS: the narrower meaning holds from 1 April 2025. FAQ: listed, so 12 months."""
    said = page(db, founder, ["GOLDX,2023-05-10,buy,1000,50", f"GOLDX,{sold},sell,1000,70"],
                year, securities="GOLDX, gold_etf", top_rate=30)  # fmt: skip
    assert said["Tax in all"] == tax * 1.04


def test_8_a_short_loss_carried_into_the_next_year(db, founder):
    """A short loss lowers short gains and long ones, and what is left goes on for eight years."""
    loss = 500 * 400 - 500 * 240  # 80,000 in 2023-24
    short = 100 * 900 - 100 * 600  # 30,000 in 2024-25, sold in August, at 20%
    long = 1_000 * 400 - 1_000 * 200  # 2,00,000 sold in September, at 12.5%
    assert (loss, short, long) == (80_000, 30_000, 200_000)
    after_short = loss - short  # 50,000 of the loss is left, the short gain is gone
    taxed = long - after_short - 125_000  # 25,000
    tax = taxed * 12.5 / 100  # 3,125
    assert (after_short, taxed) == (50_000, 25_000)
    said = page(db, founder, [
        "ABC,2023-05-10,buy,500,400", "ABC,2023-11-10,sell,500,240",
        "ABC,2024-05-10,buy,100,600", "ABC,2024-08-12,sell,100,900",
        "XYZ,2021-05-10,buy,1000,200", "XYZ,2024-09-10,sell,1000,400",
    ], "2024-25")  # fmt: skip
    assert said["Tax in all"] == tax * 1.04 == 3_250
    assert said["Losses to carry forward"] == 0


def test_9_a_long_loss_waits_for_a_long_gain(db, founder):
    """A long loss of 2023-24 may not lower the short gain of 2024-25. It is kept."""
    loss = 100 * 900 - 100 * 500  # 40,000, held from 2021 to 2023
    short = 100 * 900 - 100 * 600  # 30,000 at 20%
    tax = short * 20 / 100  # 6,000
    said = page(db, founder, [
        "XYZ,2021-05-10,buy,100,900", "XYZ,2023-08-10,sell,100,500",
        "ABC,2024-05-10,buy,100,600", "ABC,2024-08-12,sell,100,900",
    ], "2024-25")  # fmt: skip
    assert said["Tax in all"] == tax * 1.04 == 6_240
    assert said["Losses to carry forward"] == loss == 40_000
    assert said["tables"]["Losses"] == [["2023-24", "long", 40_000, "to carry forward"]]


BONUS = "bonus, ABC, 2024-06-03, new: 1, held: 1"


def test_10_a_bonus_sold_before_the_original_shares(db, founder):
    """The person moved the 100 old shares to a second demat account and sold the 100 bonus
    shares from the first. A bonus share cost nothing and is held from the day it came."""
    gain = 100 * 600 - 0  # 60,000 on 1 August 2024, two months after 3 June 2024: short
    tax = gain * 20 / 100  # 12,000
    said = page(
        db, founder, ["ABC,2022-01-10,buy,100,1000,A", "ABC,2024-08-01,sell,100,600,A"],
        "2024-25", columns=",account",
        happened=f"{BONUS}\nmove, ABC, 2024-07-01, quantity: 100, account: A, to_account: B",
    )  # fmt: skip
    assert said["Short-term gains"] == gain and said["Long-term gains"] == 0
    assert said["Tax in all"] == tax * 1.04 == 12_480


def test_11_the_same_sale_from_one_account_sells_the_old_shares_first(db, founder):
    """First in, first out in each account: the old shares go first, whatever the person meant."""
    gain = 100 * 600 - 100 * 1_000  # a long loss of 40,000
    said = page(db, founder, ["ABC,2022-01-10,buy,100,1000", "ABC,2024-08-01,sell,100,600"],
                "2024-25", happened=BONUS)  # fmt: skip
    assert said["Long-term gains"] == gain == -40_000 and said["Short-term gains"] == 0
    assert said["Tax in all"] == 0 and said["Losses to carry forward"] == 40_000


@pytest.mark.parametrize(
    ("price", "counts", "gain"),
    [
        (900, 500, 400),  # the lower of 500 and 900 is 500, which is above the 200 paid
        (450, 450, 0),  # the lower of 500 and 450 is 450: no gain and no loss
        (150, 200, -50),  # the lower is 150, below the 200 paid, so the real cost counts
    ],
)
def test_12_shares_of_before_february_2018(db, founder, price, counts, gain):
    """Bought at 200 in 2016; the highest price on 31 January 2018 was 500. Sold in December 2024.
    The cost is the higher of what was paid and the lower of 500 and the sale (LONG)."""
    assert counts == max(200, min(500, price)) and gain == price - counts
    taxed = max(1_000 * gain - 125_000, 0)  # 2,75,000 for the first, nothing for the others
    tax = taxed * 12.5 / 100  # 34,375
    said = page(db, founder, ["ABC,2016-05-10,buy,1000,200", f"ABC,2024-12-10,sell,1000,{price}"],
                "2024-25", securities="ABC, share, 500")  # fmt: skip
    assert said["Long-term gains"] == 1_000 * gain
    assert said["Tax in all"] == round(tax * 1.04, 2) == (35_750 if price == 900 else 0)


def test_each_trade_keeps_its_own_account_and_first_day_when_the_newest_stands_first(db, founder):
    """A broker's file often begins with the newest trade. The columns only the tax needs belong to
    the line they stand in, not to the place of the trade in time."""
    gain = 100 * 900 - 100 * 500  # 40,000. Held since 2020 (inherited), so long; 1.25 lakh is free
    said = page(
        db, founder,
        ["ABC,2026-06-10,sell,100,900,B,", "XYZ,2026-05-04,buy,10,100,C,",
         "ABC,2026-05-01,buy,100,500,B,2020-02-03"],
        "2026-27", columns=",account,held_from",
    )  # fmt: skip
    assert said["Long-term gains"] == gain and said["Short-term gains"] == 0

# ruff: noqa: F811
"""Public issues: what an offer document says, the calendar, and past ones. All made up."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.services.research import offer

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import FILL, do, put, rows, saved, typed, world  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
FRONT = (
    "Initial public offering of up to 3,00,00,000 equity shares for cash comprising a fresh issue "
    "of up to 2,00,00,000 Equity Shares aggregating up to Rs. 4,000.00 million and an offer for "
    "sale of up to 1,00,00,000 Equity Shares aggregating up to Rs. 2,000.00 million."
)
DOCUMENT = [
    [("head", "Alpha Pumps Limited Red Herring Prospectus"), FRONT,
     "Bid/Offer opens on: Monday, December 15, 2025. Bid/Offer closes on: 17 December 2025. "
     "The Price Band is Rs. 190 to Rs. 200 per Equity Share and the minimum Bid Lot is 70 Equity "
     "Shares."],
    [("head", "Objects of the Offer"), "(Rs in million)",
     [["Particulars", "Estimated utilisation"], ["Repayment of borrowings", "2,200.00"],
      ["New plant at Pune", "1,000.00"], ["General corporate purposes", "600.00"],
      ["Total", "3,800.00"]]],
    [("head", "Basis for Offer Price"), FILL,
     [["Fiscal", "Basic EPS", "Diluted EPS"], ["FY2025", "8.10", "8.00"],
      ["FY2024", "6.10", "6.00"]]],
    [("head", "Basis for Offer Price"), FILL,
     [["Name of the company", "Face value", "P/E"], ["Beta Pumps Limited", "2", "28.40"],
      ["Gamma Flow Limited", "1", "31.00"], ["Average", "", "29.70"]]],
]  # fmt: skip
OF = {"kind": "offer document", "published_on": "2025-12-08", "company": "Alpha Pumps Limited"}
FOUND = "Found, each with its page"
TYPED = {"company": "Alpha Pumps Limited", "where": "NSE page of the issue"}


@pytest.fixture
def document(do, put, world) -> str:
    world.share("APUMP", name="Alpha Pumps Limited")
    held = saved(do, put(DOCUMENT), symbol="APUMP", **OF)
    return held["payload"]["data"]["document"]


def said(run: dict) -> dict:
    assert run["result"] and run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def test_each_figure_has_its_words_and_its_page(do, document):
    run = do("research.read_offer", {"filing": document})
    held = {r[0]: r[1:] for r in rows(run, FOUND)}
    assert held["New shares, money to the company"][0] == "₹400 crore"
    assert held["Old shares, money to those who sell"][0] == "₹200 crore"
    assert held["Opens"][0] == "15 Dec 2025" and held["Closes"][0] == "17 Dec 2025"
    assert (held["Price band from"][0], held["Price band to"][0]) == ("₹190", "₹200")
    assert held["Shares in one lot"][0] == "70" and held["Profit for one share"][0] == "₹8"
    assert held["Use of the money: Repayment of borrowings"][0] == "₹220 crore"
    assert held["P/E of Beta Pumps Limited"][0] == "28.40"
    assert held["Opens"][2].endswith("page 1")
    assert held["Use of the money: New plant at Pune"][2].endswith("page 2")
    assert "P/E of Average" not in held
    # The document names no face value, so nothing is said of it.
    assert rows(run, "What you must look up") == [["Face value", "Not found"]]
    assert "1 are missing" in said(run)["headline"]


def piece(text: str, section: str = "") -> dict:
    return {"page": 3, "section": section, "text": text}


def test_a_draft_leaves_open_what_it_does_not_know():
    """The amount of the shares for sale is never taken for that of the new ones."""
    read = offer.read([piece(
        "comprising a fresh issue of up to [●] Equity Shares aggregating up to ₹ [●] million and "
        "an offer for sale of up to 50,00,000 Equity Shares aggregating up to ₹ 2,000 million. "
        "Price Band: ₹ [●] per Equity Share. BID/OFFER OPENS ON* [●]"
    )])  # fmt: skip
    assert {s.what: s.value for s in read.found} == {
        "sale": "2000000000", "sale_shares": "5000000"}  # fmt: skip
    assert read.left_open == ["price_low", "price_high", "opens", "fresh"]
    assert "lot" in read.missing


def test_two_places_that_differ_choose_nothing(do, put, world):
    world.share("APUMP", name="Alpha Pumps Limited")
    other = [*DOCUMENT[0], "The minimum Bid Lot is 75 Equity Shares."]
    file = saved(do, put([other, *DOCUMENT[1:]]), symbol="APUMP", **OF)
    run = do("research.read_offer", {"filing": file["payload"]["data"]["document"]})
    assert "Shares in one lot" not in {r[0] for r in rows(run, FOUND)}
    assert [r[1] for r in rows(run, "Two places differ, so none is saved")] == ["70", "75"]


def test_a_table_that_does_not_add_up_is_not_used():
    head = "(₹ in million)\nParticulars | Amount\n"
    wrong = offer.read(
        [piece(f"{head}Debt | 100\nPlant | 50\nTotal | 180", "Objects of the Issue")]
    )
    assert not wrong.found and "does not add up" in wrong.notes[0]
    right = offer.read(
        [piece(f"{head}Debt | 100\nPlant | 50\nTotal | 150", "Objects of the Issue")]
    )
    assert [s.value for s in right.found] == ["100000000", "50000000"]


def test_the_calendar_says_where_each_stands_and_what_is_not_known(do):
    do("research.save_issue", {**TYPED, "opens": "2025-12-15", "closes": "2025-12-17",
                               "read_on": "2025-12-01"})  # fmt: skip
    do("research.save_issue", {**TYPED, "times": 2.5, "read_on": "2025-12-16"})
    do("research.save_issue", {**TYPED, "times": 40.1, "read_on": "2025-12-17"})
    then = {"known_on": "2025-12-16", "show": "all"}
    run = do("research.issues", then)
    [row] = rows(run, "Public issues")
    assert row[1] == "open now" and row[8] == "2.50 on 16 Dec"
    assert "Price band from" in row[10] and "Size of the issue" in row[10]
    assert "For 1 some figures are missing" in said(run)["headline"]
    before = rows(do("research.issues", {**then, "known_on": "2025-12-10"}), "Public issues")
    assert before[0][1] == "coming" and before[0][8] is None


def test_a_changed_day_or_a_strange_lot_is_asked_about(do):
    do("research.save_issue", {**TYPED, "opens": "2025-12-15"})
    asked = do("research.save_issue", {**TYPED, "opens": "2025-12-16"})
    assert asked["status"] == "paused"
    strange = do("research.save_issue", {**TYPED, "price_high": 200, "lot": 750}, yes=False)
    assert "you said no" in strange["reason"]
    fine = do("research.save_issue", {**TYPED, "price_high": 200, "lot": 70})
    assert "2 figures saved" in said(fine)["headline"]


@pytest.mark.parametrize(("more", "why"), [
    ({"opens": "2025-12-17", "closes": "2025-12-15"}, "before it opens"),
    ({"price_low": 200, "price_high": 190}, "above the upper end"),
    ({"closes": "2025-12-15", "lists_on": "2025-12-15"}, "before it has closed"),
    ({"price_high": 200, "price": 210}, "outside the price band"),
    ({}, "nothing to save"),
])  # fmt: skip
def test_what_cannot_be_is_refused(do, more, why):
    run = do("research.save_issue", {**TYPED, **more})
    assert run["result"]["payload"] is None and why in run["reason"]


def test_nobody_can_subscribe_before_the_issue_opens(do):
    days = {**TYPED, "opens": "2025-12-15", "closes": "2025-12-17", "read_on": "2025-12-01"}
    do("research.save_issue", days)
    run = do("research.save_issue", {**TYPED, "times": 2, "read_on": "2025-12-14"})
    assert run["result"]["payload"] is None and "opens on 15 Dec 2025" in run["reason"]
    assert do("research.save_issue", {**TYPED, "times": 2, "read_on": "2025-12-15"})["result"]


def test_demand_saved_before_the_days_were_known_is_not_used(do):
    do("research.save_issue", {**TYPED, "times": 2, "read_on": "2025-12-10", "eps": 10,
                               "price_high": 200})  # fmt: skip
    do("research.save_issue", {**TYPED, "opens": "2025-12-15", "closes": "2025-12-17",
                               "read_on": "2025-12-11"})  # fmt: skip
    run = do("research.issue_score", {"issue": TYPED["company"], "known_on": "2025-12-16"})
    payload = run["result"]["payload"]
    assert "still open" not in payload["headline"] and "opens on 15 Dec 2025" in payload["headline"]


# How past issues did


def past(world: FakeData, n: int, first: float, later: float, listed: date) -> str:
    """Issued at 100, closed at `first` on its first day and at `later` ever after."""
    symbol = f"OLD{n}"
    world.share(symbol, start=listed, closes=[first] + [later] * 260)
    return f"Old {n} Limited | {symbol} | {listed} | 100 | 500 | {n}"


@pytest.fixture
def lines(world) -> str:
    world.share("NIFTY50", start=date(2023, 1, 2), days=900, price=100, kind="index")
    days = weekdays(date(2024, 1, 1), 6)
    return "\n".join(past(world, n, 110 + 10 * n, 80 + 10 * n, d) for n, d in enumerate(days, 1))


PAST = {"where": "a made-up list", "whole": True, "board": "main board"}


def keep(do, lines: str, **more) -> dict:
    given = typed("research.save_past_issues", "issues", lines)
    return do("research.save_past_issues", {**PAST, "issues": given, **more})


def test_how_past_issues_did_by_hand(do, world, lines):
    keep(do, lines)
    given = {"opens": "2025-12-15", "fresh_crore": 400, "sale_crore": 200, "times": 3.5}
    do("research.save_issue", {**TYPED, **given, "read_on": "2025-12-15"})
    run = do("research.issue_score", {"issue": "Alpha Pumps Limited"})
    [first, *_, year] = rows(run, "Past issues of about its size, against their issue price")
    # Closes of the first day: 120 to 170. After a year: 90 to 140.
    assert first[:4] == ["After the first day", 6, 45, 32.5] and first[5] == 0
    assert year[:3] == ["After a year", 6, 15] and year[5] == round(100 / 6, 1)
    held = said(run)
    assert "15% above their issue price after a year" in held["headline"]
    assert "33.30% of the money goes to owners who sell" in held["headline"]
    assert "its price on profit" in held["headline"]  # Not known, and said so.
    facts = {f["label"]: f["value"] for f in held["facts"]}
    assert facts["Past issues with less demand"] == 50


def test_a_part_of_a_list_and_a_dead_share_are_said(do, world, lines):
    keep(do, f"{lines}\nGone Limited | GONE | 2024-01-02 | 100 | 500 | 2", whole=False)
    do("research.save_issue", {**TYPED, "opens": "2025-12-15", "fresh_crore": 400, "sale_crore": 0})
    run = do("research.issue_score", {"issue": "Alpha Pumps Limited"})
    assert "may look too good" in said(run)["headline"]
    lost = dict(rows(run, "Past issues with missing prices"))
    assert "Gone Limited" in lost and "end on" not in lost["Gone Limited"]
    assert "its prices end on" in lost["Old 1 Limited"]


def test_a_bonus_after_the_listing_changes_no_result(do, world, lines):
    keep(do, lines)
    world.share("OLD1", start=date(2024, 1, 1), closes=[120.0] + [90.0] * 100 + [45.0] * 160)
    world.bonus("OLD1", weekdays(date(2024, 1, 1), 102)[-1], 2)
    do("research.save_issue", {**TYPED, "opens": "2025-12-15"})
    run = do("research.issue_score", {"issue": "Alpha Pumps Limited"})
    *_, year = rows(run, "Past issues of any size, against their issue price")
    assert year[:3] == ["After a year", 6, 15]


def test_no_later_issue_and_no_later_price_is_compared(do, world, lines):
    """The new issue opened when the sixth old one had been listed for a week."""
    keep(do, lines)
    do("research.save_issue", {**TYPED, "opens": "2024-01-16", "read_on": "2024-01-10"})
    run = do("research.issue_score", {"issue": "Alpha Pumps Limited", "known_on": "2024-01-16"})
    [first, month, *_] = rows(run, "Past issues of any size, against their issue price")
    assert first[1] == 6 and month[1:3] == [0, None]


def test_price_on_profit_against_the_companies_of_the_document(do, document, world):
    do("research.read_offer", {"filing": document})
    run = do("research.issue_score", {"issue": "APUMP", "peers": ["ALPHA"]})
    facts = {f["label"]: f["value"] for f in said(run)["facts"]}
    assert facts["Price on profit"] == 25  # 200 by 8
    similar = rows(run, "Similar companies")
    assert ["Beta Pumps Limited", 28.4] in [r[:2] for r in similar]
    assert "fewer than three" in said(run)["headline"]
    assert rows(run, "Not compared")[0][0].startswith("ALPHA")
    uses = rows(run, "What the company does with its part")
    assert uses[0][:3] == ["Repayment of borrowings", 220, round(2200 / 38, 1)]
    assert run["result"]["output_class"] == "security_opinion"


def test_deleting_the_document_takes_its_figures_along(do, document):
    do("research.read_offer", {"filing": document})
    do("memory.delete", {"note": document, "what": "copied text or filing"})
    assert "No such issue" in said(do("research.issues", {}))["headline"]


def test_the_same_list_twice_is_one_list(do, lines, db, founder):
    keep(do, lines)
    keep(do, lines)
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM issues").fetchone()["n"] == 6
    asked = keep(do, lines.replace("| 100 |", "| 105 |"))
    assert asked["status"] == "paused"


def test_a_listing_in_the_future_is_no_past_issue(do):
    day = (date.today() + timedelta(9)).isoformat()
    run = keep(do, f"New Limited | NEW | {day} | 100 | 500 | 3")
    assert run["result"]["payload"] is None and "not listed yet" in run["reason"]


def test_a_document_without_text_gives_no_figure(do, put, world):
    world.share("APUMP", name="Alpha Pumps Limited")
    file = saved(do, put([[("head", "Alpha Pumps Limited"), FILL]]), symbol="APUMP", **OF)
    run = do("research.read_offer", {"filing": file["payload"]["data"]["document"]})
    assert run["result"]["payload"] is None and "none of the figures" in run["reason"]


def test_the_number_of_new_shares_is_known_before_the_price():
    read = offer.read([piece(
        "TYPE | FRESH ISSUE SIZE | OFFER FOR SALE SIZE | TOTAL\nFresh Issue | Fresh Issue of up to "
        "1,06,00,000* Equity Shares of face value ₹10 each aggregating up to ₹ [●] lakh | Not "
        "Applicable | ₹ [●] lakh"
    )])  # fmt: skip
    held = {s.what: s.value for s in read.found}
    assert held == {"fresh_shares": "10600000", "sale": "0", "face": "10"}
    assert read.left_open == ["fresh"]


def test_uses_of_the_money_whose_total_is_open():
    read = offer.read([piece(
        "(₹ in lakh)\nParticular | Total | Amount which | Estimated Utilisation of | \n"
        " | Estimated Cost | will be financed from Net Proceeds (2) | Net Proceeds Fiscal 2026 | "
        "Fiscal 2027\nWind power plant | 3,900 (3) | 3,900 | 3,900 | -\nWorking capital | "
        "4,400.00 | 4,400.00 | 2,945.00 | 1,455.00\nGeneral corporate purposes (3)(4) | - | "
        "[●] | [●] | [●]\n"
        "Total | [●] | [●] | [●] | [●]", "Objects of the Issue",
    )])  # fmt: skip
    held = {s.what: s.value for s in read.found}
    assert held == {"use:Wind power plant": "390000000", "use:Working capital": "440000000",
                    "uses_open": "1"}  # fmt: skip
    assert "leaves open" in read.notes[0] and "General corporate purposes." in read.notes[0]


def test_half_a_year_is_no_year_of_profit_for_one_share():
    read = offer.read([piece(
        "Fiscals | Weights | Basic and Diluted EPS (in ₹)\n2024 | 2 | 2.23\n2025 | 3 | 2.72\n"
        "Weighted Average EPS | 6 | 2.22\nFor the six-month period ended September 30, 2025# |  | "
        "4.76", "Basis for the Issue Price",
    )])  # fmt: skip
    assert [(s.what, s.value) for s in read.found] == [("eps", "2.72")]
    stuck = offer.read([piece(
        "F.Y./ Period | Basic & Diluted (₹) | Weights\nFinancial Year ending March 31, 2024 9.74 "
        "|  | 3\nFinancial period from April 01, 2024 to June 30, 2024 | 2.18 | ",
        "Basis for Issue Price",
    )])  # fmt: skip
    assert [(s.what, s.value) for s in stuck.found] == [("eps", "9.74")]

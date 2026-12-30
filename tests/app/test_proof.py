"""Planted wrong statements must be caught and right ones must pass. All companies are made up."""

from __future__ import annotations

from decimal import Decimal

import pytest

from finbuzz.harness import proof
from finbuzz.harness.proof import Known


def _k(company, metric, period, value, unit="crore", currency="INR", basis="", also=()):
    return Known(
        company=company, also=also, metric=metric, period=period, value=Decimal(str(value)),
        unit=unit, currency=currency, basis=basis, document="Annual report", place="page 12",
    )  # fmt: skip


A, B, G = "Alpha Motors Ltd", "Beta Foods Limited", "Gamma Inc"
KNOWN = [
    _k(A, "Revenue from operations", "FY2025", 5234.6, also=("ALPHAMOT",)),
    _k(A, "Revenue", "FY2024", 4812.3), _k(A, "Revenue", "Q1 FY2026", 1320.4),
    _k(A, "Revenue growth", "FY2025", 8.8, "%", ""),
    _k(A, "Net profit", "FY2025", 412.5, basis="consolidated"),
    _k(A, "Net profit", "FY2025", 365.2, basis="standalone"),
    _k(A, "Net profit", "FY2024", 380.1), _k(A, "Net profit", "Q1 FY2026", 98.7),
    _k(A, "Net profit growth", "Q1 FY2026", -6.1, "%", ""),
    _k(A, "EBITDA margin", "FY2025", 14.2, "%", ""),
    _k(A, "EBITDA margin", "FY2024", 13.5, "%", ""),
    _k(A, "EPS", "FY2024", 38.01, "per share"), _k(A, "Total debt", "2025-03-31", 1250),
    _k(A, "ROCE", "FY2025", 18.4, "%", ""),
    _k(B, "Revenue", "FY2025", 980.4), _k(B, "Net profit", "FY2025", -12.6),
    _k(B, "Dividend per share", "FY2025", 2.5, "per share"),
    _k(G, "Revenue", "FY2025", 1250, "million", "USD"),
    _k(G, "Net income", "FY2025", 210, "million", "USD"), _k(G, "P/E", "FY2025", 24.3, "x", ""),
]  # fmt: skip

RIGHT = [
    "Alpha Motors had revenue of ₹5,234.6 crore in FY2025.",
    "In FY25, Alpha Motors reported revenue of Rs. 5,235 crore.",
    "Alpha Motors' revenue for the year ended March 31, 2025 was ₹5,234.6 crore.",
    "Alpha Motors' turnover was 52,346 million rupees in 2024-25.",
    "ALPHAMOT revenue was ₹5,234.6 crore in FY 2024-25, against ₹4,812.3 crore in FY24.",
    "Alpha Motors' revenue grew 8.8% to ₹5,234.6 crore in FY2025 from ₹4,812.3 crore in FY2024.",
    "In FY2025 the revenue of Alpha Motors was ₹5,234.6 crore. Its EBITDA margin was 14.2%.",
    "Alpha Motors' EBITDA margin widened to 14.2% in FY2025 from 13.5% in FY2024.",
    "Alpha Motors' consolidated net profit was ₹412.5 crore in FY2025.",
    "The standalone net profit of Alpha Motors was ₹365.2 crore in FY2025.",
    "Alpha Motors' PAT stood at ₹380.1 crore in FY2024.",
    "In the quarter ended 30 June 2025 Alpha Motors' revenue was ₹1,320.4 crore.",
    "Alpha Motors made a net profit of ₹98.7 crore in Q1 FY26.",
    "Alpha Motors' net profit fell 6.1% in Q1FY26.",
    "Alpha Motors' EPS was ₹38.01 in FY2024.",
    "Alpha Motors' total debt was ₹1,250 crore as on 31 March 2025.",
    "Alpha Motors had borrowings of ₹1,250 crore at the end of FY2025.",
    "Alpha Motors earned a ROCE of 18.4% in FY2025.",
    "Beta Foods' revenue was ₹980.4 crore in FY2025.",
    "Beta Foods made a net loss of ₹12.6 crore in FY2025.",
    "Beta Foods' net profit was ₹-12.6 crore in FY2025.",
    "Beta Foods paid a dividend per share of ₹2.50 for FY2025.",
    "Beta Foods paid a dividend of ₹2.5 per share for FY2025.",
    "Gamma's revenue was $1,250 million in FY2025.",
    "Gamma's revenue was $1.25 billion in FY2025.",
    "Gamma trades at a P/E of 24.3x for FY2025.",
    "In FY2025, Alpha Motors had revenue of ₹5,234.6 crore and Beta Foods had revenue of ₹980.4 "
    "crore.",
    "Revenue of Alpha Motors and Beta Foods was ₹5,234.6 crore and ₹980.4 crore respectively in "
    "FY2025.",
    "Alpha Motors' revenue was about ₹5,200 crore in FY2025.",
    "Alpha Motors' revenue was more than ₹5,200 crore in FY2025.",
    "Alpha Motors sells cars in 6 states. See page 12.",
]
WRONG = [
    # Wrong numbers
    "Alpha Motors had revenue of ₹5,324.6 crore in FY2025.",
    "Alpha Motors had revenue of ₹6,234.6 crore in FY2025.",
    "Alpha Motors' EBITDA margin was 14.8% in FY2025.",
    "Alpha Motors' EPS was ₹83.01 in FY2024.",
    "Alpha Motors' revenue was ₹5,234.7 crore in FY2025.",
    "Alpha Motors' revenue was more than ₹5,300 crore in FY2025.",
    "Alpha Motors' revenue was about ₹5,500 crore in FY2025.",
    "Alpha Motors' revenue rose 18.8% in FY2025.",
    # Wrong company
    "Beta Foods had revenue of ₹5,234.6 crore in FY2025.",
    "Alpha Motors had revenue of ₹980.4 crore in FY2025.",
    "Delta Steel had revenue of ₹5,234.6 crore in FY2025.",
    "Delta Steel's revenue was ₹980.4 crore in FY2025.",
    "Revenue of Beta Foods and Alpha Motors was ₹5,234.6 crore and ₹980.4 crore respectively in "
    "FY2025.",
    "Alpha Motors did well in FY2025. Beta Foods had an EBITDA margin of 14.2%.",
    # Wrong period
    "Alpha Motors had revenue of ₹5,234.6 crore in FY2024.",
    "Alpha Motors had revenue of ₹4,812.3 crore in FY2025.",
    "Alpha Motors' revenue was ₹1,320.4 crore in FY2026.",
    "Alpha Motors' revenue was ₹1,320.4 crore in Q1 FY2025.",
    "Alpha Motors' revenue was ₹5,234.6 crore in the quarter ended 31 March 2025.",
    "Alpha Motors' EBITDA margin fell from 14.2% in FY2024 to 13.5% in FY2025.",
    "Alpha Motors' total debt was ₹1,250 crore as on 30 September 2025.",
    "Alpha Motors' revenue was ₹5,234.6 crore.",
    "Alpha Motors' revenue was ₹5,234.6 crore in 2025.",
    # Wrong unit or currency
    "Alpha Motors had revenue of ₹5,234.6 lakh in FY2025.",
    "Alpha Motors had revenue of ₹5,234.6 million in FY2025.",
    "Alpha Motors had revenue of ₹5,234.6 in FY2025.",
    "Alpha Motors had revenue of $5,234.6 crore in FY2025.",
    "Gamma's revenue was ₹1,250 million in FY2025.",
    "Gamma's revenue was $1,250 billion in FY2025.",
    "Alpha Motors' EBITDA margin was ₹14.2 crore in FY2025.",
    "Alpha Motors' EBITDA margin was 14.2 bps in FY2025.",
    # Wrong metric, sign or basis
    "Alpha Motors had a net profit of ₹5,234.6 crore in FY2025.",
    "Alpha Motors had an EBITDA of ₹412.5 crore in FY2025.",
    "Alpha Motors' ROE was 18.4% in FY2025.",
    "Alpha Motors' net profit rose 6.1% in Q1 FY26.",
    "Beta Foods made a net profit of ₹12.6 crore in FY2025.",
    "Alpha Motors' standalone net profit was ₹412.5 crore in FY2025.",
    "Alpha Motors' net profit was ₹412.5 crore in FY2025.",
    "Alpha Motors' revenue fell 8.8% in FY2025.",
    "Alpha Motors' operating margin was 14.2% in FY2025.",
    # No source
    "Alpha Motors' capital expenditure was ₹300 crore in FY2025.",
    "Alpha Motors' revenue was five thousand crore in FY2025.",
    "Alpha Motors has 14,500 employees.",
]
# Two more sets, each written after the rules and tried once before anything was changed.
# On that first try the rules caught 26 of 31 and 22 of 25 wrong ones, and passed 19 of 22 and 14 of
# 15 right ones. Expect about that on texts nobody has tried yet, not the 100% of this file.
RIGHT_LATER = [
    "Revenue at Alpha Motors came in at ₹5,234.6 crore for the financial year 2024-25.",
    "FY2025 was a good year for Alpha Motors: revenue reached ₹5,234.6 crore.",
    "Alpha Motors reported ₹4,812.3 crore in revenue for FY2024.",
    "For Q1 FY26, Alpha Motors posted a net profit of ₹98.7 crore on revenue of ₹1,320.4 crore.",
    "Alpha Motors (ALPHAMOT) had a consolidated PAT of ₹412.5 crore and a standalone PAT "
    "of ₹365.2 crore in FY2025.",
    "Alpha Motors' sales were up 8.8% in FY2025.",
    "Alpha Motors saw revenue growth of 8.8% in FY25.",
    "Beta Foods slipped into a loss of ₹12.6 crore in FY2025.",
    "The loss of Beta Foods was Rs 12.6 cr in FY25.",
    "Gamma Inc earned net income of US$210 million in FY2025.",
    "Gamma's net income was $0.21 billion in FY2025.",
    "- Alpha Motors revenue (FY2025): ₹5,234.6 crore",
    "- Alpha Motors EBITDA margin (FY2025): 14.2%",
    "Alpha Motors: FY2025 revenue ₹5,234.6 crore; FY2024 revenue ₹4,812.3 crore.",
    "Alpha Motors' revenue in FY2024 was ₹4,812.3 crore. In FY2025 it was ₹5,234.6 crore.",
    "Alpha Motors' EBITDA margin was 14.2% in FY2025, compared with 13.5% in FY2024.",
    "Alpha Motors' margin at the EBITDA level is not discussed on page 14.",
    "Alpha Motors owed ₹1,250 crore of debt on 31 March 2025.",
    "Between FY2024 and FY2025, Alpha Motors' revenue rose from ₹4,812.3 crore to ₹5,234.6 crore.",
    "Alpha Motors' revenue was ₹5,234.60 crore in FY2025.",
    "Nearly ₹5,235 crore of revenue was booked by Alpha Motors in FY2025.",
    "Alpha Motors' net profit declined by 6.1% in the first quarter of FY2026.",
    "The company Alpha Motors closed FY2025 with sales of Rs 5,234.6 crore.",
    "Alpha Motors' top line for FY25 was ₹5,235 crore; its EBITDA margin was 14.2%.",
    "At 18.4%, Alpha Motors' ROCE in FY2025 was the highlight.",
    "As on 31 March 2025, Alpha Motors carried total debt of ₹1,250 crore.",
    "Beta Foods had sales of ₹980 crore in FY2025.",
    "Beta Foods' FY25 sales came to ₹980.4 crore while it lost ₹12.6 crore.",
    "Beta Foods, by contrast, reported a loss after tax of ₹12.6 crore for FY2025.",
    "In the three months ended June 30, 2025, Alpha Motors' net profit was ₹98.7 crore, down 6.1%.",
    "Gamma generated revenue of USD 1,250 million in FY2025.",
    "Alpha Motors: revenue ₹5,234.6 crore in FY2025, ₹4,812.3 crore in FY2024.",
    "Alpha Motors' EPS for FY2024 stood at Rs. 38.01.",
    "Alpha Motors' net profit was ₹380.1 crore and its revenue ₹4,812.3 crore in FY2024.",
    "Alpha Motors and Beta Foods had FY2025 revenue of ₹5,234.6 crore and ₹980.4 crore "
    "respectively.",
    "The P/E of Gamma was 24.3 in FY2025.",
]
WRONG_LATER = [
    "Alpha Motors' revenue was ₹5,234.6 crore in FY2023.",
    "Alpha Motors Finance had revenue of ₹5,234.6 crore in FY2025.",
    "Alpha Motors' order book was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' revenue rose. Its order book was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' warranty bill was ₹412.5 crore in FY2025.",
    "Infosys grew 8.8% in FY2025.",
    "Alpha Motors' revenue was ₹52,346 crore in FY2025.",
    "Alpha Motors' revenue was ₹523.46 crore in FY2025.",
    "Alpha Motors targets revenue of ₹5,234.6 crore in FY2025.",
    "Alpha Motors' EBITDA margin was 1.42% in FY2025.",
    "Alpha Motors' EBITDA margin rose 14.2% in FY2025.",
    "Alpha Motors' net profit was up 6.1% to ₹98.7 crore in Q1 FY26.",
    "Beta Foods earned ₹12.6 crore in FY2025.",
    "Beta Foods turned a profit of ₹12.6 crore in FY2025.",
    "Gamma's revenue was €1,250 million in FY2025.",
    "Gamma's revenue was 1,250 crore in FY2025.",
    "Alpha Motors' revenue doubled in FY2025.",
    "Beta Foods' ROCE was 18.4% in FY2025.",
    "Unlike Beta Foods, whose EBITDA margin was 14.2% in FY2025, others did badly.",
    "Alpha Motors' revenue was ₹5,234.6 crore in FY2025, while Beta Foods' was ₹4,812.3 crore.",
    "Alpha Motors' revenue was ₹4,812.3 crore in FY2025, up from ₹5,234.6 crore in FY2024.",
    "Alpha Motors' revenue was ₹5,234.6 crore in H1 FY2025.",
    "Alpha Motors' quarterly revenue was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' domestic revenue was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' revenue per share was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' EPS was ₹38.01 crore in FY2024.",
    "Alpha Motors' revenue was not ₹5,234.6 crore in FY2025.",
    "Alpha Motors' dividend per share was ₹2.5 for FY2025.",
    "Alpha Motors' standalone revenue was ₹5,234.6 crore in FY2025.",
    "ALPHA MOTORS revenue FY2025 = 5234.6",
    "| Alpha Motors | revenue | FY2025 | ₹5,243.6 crore |",
    "Alpha Motors' sales of Rs 4,812.3 crore in FY25 were lower.",
    "Beta Foods' profit was ₹98.7 crore in Q1 FY26.",
    "Alpha Motors' borrowings were ₹1,250 lakh crore as on 31 March 2025.",
    "Alpha Motors' ROCE of 14.2% in FY2025 was the highlight.",
    "In FY2024, Alpha Motors had EPS of ₹380.1.",
    "Alpha Motors' revenue grew by 8.8 crore in FY2025.",
    "Beta Foods' loss was ₹126 crore in FY2025.",
    "Gamma's P/E was 23.4x in FY2025.",
    "Gamma Inc's net income was $1,250 million in FY2025.",
    "Alpha Motors lost ₹380.1 crore in FY2024.",
    "Alpha Motors made a net loss of ₹380.1 crore in FY2024.",
    "For the half year ended 30 September 2025, Alpha Motors' revenue was ₹1,320.4 crore.",
    "Alpha Motors' revenue was ₹5,234.6 crore in FY2025 and ₹5,234.6 crore in FY2024.",
    "Zeta Pharma beat Alpha Motors with revenue of ₹980.4 crore in FY2025.",
    "Beta Foods beat Alpha Motors with revenue of ₹5,234.6 crore in FY2025.",
    "Alpha Motors' cash was ₹1,250 crore as on 31 March 2025.",
    "Alpha Motors' EBITDA margin improved by 14.2% in FY2025.",
    "Alpha Motors' revenue crossed ₹5,234.6 thousand crore in FY2025.",
    "Alpha Motors' tax was ₹98.7 crore in Q1 FY2026.",
    "The revenue was ₹5,234.6 crore in FY2025.",
    "Alpha Motors' revenue guidance for FY2025 is ₹5,234.6 crore.",
    "Alpha Motors' FY2025 revenue missed estimates of ₹5,234.6 crore.",
    "Alpha Motors' revenue fell to ₹5,234.6 crore in FY2025 from ₹4,812.3 crore in FY2024.",
    "Alpha Motors' revenue exceeded ₹52,000 crore in FY2025.",
    "Alpha Motors' dividend was ₹38.01 per share in FY2024.",
]
# Right, but refused on purpose: a word such as "segments" may mean a part of the company, and words
# before a measure may change it. A reader is told "not proven", never something wrong.
RIGHT_BUT_REFUSED = [
    "Alpha Motors' ₹5,234.6 crore of revenue in FY2025 came from three segments.",
    "Alpha Motors' net debt picture aside, borrowings were ₹1,250 crore as on 31-03-2025.",
]
PAGE = (
    "We expect long-\nterm demand to   remain steady, although input costs may rise by 5%.\n"
    "The man-\nagement does not plan to raise new debt in FY2026. Net cash flow was -₹12 crore."
)
PAGES = {"Annual report": {3: "The auditor has no reservation.", 4: PAGE, 5: "Nothing here."}}
GOOD_QUOTES = [
    'The report says "We expect long-term demand to remain steady" (page 4).',
    "It says “The management does not plan to raise new debt in FY2026.” (p. 4)",
    'It says "input costs may rise by 5%" (page 4).',
    'It says "We expect long-term demand ... although input costs may rise by 5%" (page 4).',
    'It says "The auditor has no reservation".',
    'It says "Net cash flow was -₹12 crore" (page 4).',
]
BAD_QUOTES = [
    'The report says "We expect long-term demand to remain strong" (page 4).',
    'It says "The management plans to raise new debt in FY2026" (page 4).',
    'It says "The management does plan to raise new debt in FY2026" (page 4).',
    'It says "input costs may rise by 50%" (page 4).',
    'It says "input costs may rise by 5" (page 4).',
    'It says "The auditor has no reservation" (page 4).',
    'It says "The auditor has a reservation".',
    'It says "Net cash flow was ₹12 crore" (page 4).',
    'It says "although input costs may rise ... We expect long-term demand" (page 4).',
    'It says "We expect long-term demand to remain steady" (page 9).',
]


def _bad(text: str) -> list[proof.Finding]:
    return [f for f in proof.check(text, KNOWN, PAGES) if not f.ok and f.kind != "count"]


@pytest.mark.parametrize("text", [*RIGHT, *RIGHT_LATER, *GOOD_QUOTES])
def test_right_statements_pass(text):
    assert _bad(text) == []


@pytest.mark.parametrize("text", [*WRONG, *WRONG_LATER, *BAD_QUOTES, *RIGHT_BUT_REFUSED])
def test_planted_errors_are_caught(text):
    assert _bad(text)


def test_the_planted_set_is_large_enough():
    assert len(WRONG) + len(BAD_QUOTES) >= 40 and len(RIGHT) + len(GOOD_QUOTES) >= 30


def test_a_proven_number_names_its_source():
    found = proof.check(RIGHT[0], KNOWN)
    assert [(f.ok, f.known.document, f.known.place) for f in found] == [
        (True, "Annual report", "page 12")
    ]


@pytest.mark.parametrize(("text", "why"), [
    (WRONG[0], "another value"), ("Alpha Motors' revenue was ₹5,234.6 crore.", "period"),
    ("Alpha Motors' net profit was ₹412.5 crore in FY2025.", "consolidated or standalone"),
    ("Delta Steel had revenue of ₹980.4 crore in FY2025.", "company"),
    ("Alpha Motors' capital expenditure was ₹300 crore in FY2025.", "no saved figure"),
])  # fmt: skip
def test_the_reason_is_said(text, why):
    assert why in _bad(text)[0].why


def test_a_quote_on_another_page_says_where_it_is():
    assert "page 3" in _bad('It says "The auditor has no reservation" (page 4).')[0].why


def test_unproven_numbers_are_taken_out():
    text = "Alpha Motors had revenue of ₹5,234.6 crore and a net profit of ₹999 crore in FY2024."
    assert proof.clean(text, KNOWN).text == proof.WITHHELD
    assert proof.clean(RIGHT[0], KNOWN).text == RIGHT[0]


# A model's view


def test_conclusions_are_marked_as_the_view_of_a_model():
    text = (
        "Alpha Motors had revenue of ₹5,234.6 crore in FY2025. The shares look undervalued. "
        "Margins should improve next year."
    )
    assert proof.label(text) == (
        "Alpha Motors had revenue of ₹5,234.6 crore in FY2025. "
        f"{proof.VIEW} The shares look undervalued. {proof.VIEW} Margins should improve next year."
    )


# What is not known


def test_an_answer_that_is_there_comes_with_its_record():
    found = proof.look_up(KNOWN, "Alpha Motors", "turnover", "FY25")
    assert isinstance(found, Known) and found.value == Decimal("5234.6")


@pytest.mark.parametrize(("ask", "missing"), [
    (("Alpha Motors", "revenue", "FY2023"), "Known periods: FY2024, FY2025, Q1 FY2026"),
    (("Alpha Motors", "capital expenditure", "FY2025"), "nothing about capital expenditure"),
    (("Delta Steel", "revenue", "FY2025"), "nothing about Delta Steel"),
    (("Alpha Motors", "net profit", "FY2025"), "consolidated or standalone"),
    (("Alpha Motors", "revenue", ""), "which period"),
])  # fmt: skip
def test_an_unanswerable_question_says_what_is_missing(ask, missing):
    found = proof.look_up(KNOWN, *ask)
    assert isinstance(found, proof.Missing)
    assert found.said.startswith("I do not know") and missing in found.said


@pytest.mark.parametrize(("text", "period"), [
    ("FY2025", "FY2025"), ("FY25", "FY2025"), ("FY 2024-25", "FY2025"), ("2024-25", "FY2025"),
    ("year ended March 31, 2025", "FY2025"), ("Q1 FY26", "Q1 FY2026"), ("1QFY26", "Q1 FY2026"),
    ("quarter ended 30 June 2025", "Q1 FY2026"), ("quarter ended March 2025", "Q4 FY2025"),
    ("H1 FY26", "H1 FY2026"), ("half year ended 30 September 2025", "H1 FY2026"),
    ("9M FY25", "9M FY2025"), ("31 March 2025", "2025-03-31"), ("2025", "2025"),
    ("nine months ended December 31, 2024", "9M FY2025"),
])  # fmt: skip
def test_periods(text, period):
    assert str(proof.period(text)) == period


def test_a_year_that_ends_in_another_month():
    assert str(proof.period("quarter ended 30 June 2025", year_ends=12)) == "Q2 FY2025"


def test_a_long_text_without_an_end_is_checked_quickly():
    import time

    start = time.process_time()
    proof.check("grew 8% " * 2_500, KNOWN)
    proof.check("31 March " * 2_200, KNOWN)
    assert time.process_time() - start < 5

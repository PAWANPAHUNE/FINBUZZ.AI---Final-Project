"""Statements with a quote: which ones may stay. Rules only, made-up reports."""

from __future__ import annotations

import pytest

from finbuzz.harness import claims
from finbuzz.harness.claims import Claim, Passage

ALPHA = Passage(
    ref="p1", title="Annual report", section="Risk factors", period="FY2025", page=41,
    names=("Alpha Motors Limited", "ALPHA"),
    text="Our largest customer accounted for 38% of revenue in FY2025, up from 31% a year ago. "
    "We compete with Orion Vehicles in the truck market. Borrowings fell to ₹1,250 crore. "
    "The auditor has not modified its opinion.",
)  # fmt: skip
BETA = Passage(
    ref="p2", title="Annual report", section="Outlook", period="FY2024", page=7,
    names=("Beta Foods Limited", "BETA"), text="Demand for packaged food stayed steady all year.",
)  # fmt: skip


def why(says: str, quote: str, ref: str = "p1") -> tuple[str, ...]:
    [found] = claims.check([Claim(says=says, ref=ref, quote=quote)], [ALPHA, BETA])
    return found.why


CUSTOMER = "Our largest customer accounted for 38% of revenue in FY2025"


@pytest.mark.parametrize(
    ("says", "quote"),
    [
        ("Alpha Motors leans on one customer.", CUSTOMER),
        ("In FY2025 much of the revenue came from a single buyer.", CUSTOMER),
        ("Debt declined.", "Borrowings fell to ₹1,250 crore"),
        ("It competes with Orion Vehicles.", "We compete with Orion Vehicles in the truck market"),
        ("The auditor did not qualify the report.", "The auditor has not modified its opinion."),
    ],
)
def test_a_statement_with_a_true_quote_stays(says, quote):
    assert why(says, quote) == ()


@pytest.mark.parametrize(
    ("says", "quote", "ref", "reason"),
    [
        ("It leans on one customer.", CUSTOMER, "p9", claims.REF),
        ("It leans on one customer.", CUSTOMER.replace("38", "83"), "p1", claims.QUOTE),
        ("It leans on one customer.", CUSTOMER, "p2", claims.QUOTE),
        ("It leans on one customer.", "of revenue", "p1", claims.SHORT),
        ("The largest customer brings 38% of revenue.", CUSTOMER, "p1", claims.FIGURE),
        ("One buyer brings forty percent.", CUSTOMER, "p1", claims.FIGURE),
        ("Beta Foods leans on one customer.", CUSTOMER, "p1", claims.COMPANY),
        ("Gamma Steel has a large customer.", CUSTOMER, "p1", claims.COMPANY),
        ("In FY2023 it leaned on one customer.", CUSTOMER, "p1", claims.PERIOD),
        ("In Q1 FY2025 it leaned on one customer.", CUSTOMER, "p1", claims.PERIOD),
        ("Debt increased.", "Borrowings fell to ₹1,250 crore", "p1", claims.WAY),
        ("The auditor changed its opinion.", "The auditor has not modified its opinion.", "p1",
         claims.DENIED),
        (" ", CUSTOMER, "p1", claims.EMPTY),
    ],
)  # fmt: skip
def test_everything_else_is_struck_out_with_its_reason(says, quote, ref, reason):
    assert reason in why(says, quote, ref)


def test_the_place_names_the_page_or_says_that_it_is_not_known():
    assert ALPHA.place == "Annual report, Risk factors, page 41"
    assert Passage(ref="x", text="t").place == "page not known"


RISKS = Passage(
    ref="p1", title="Offer document", section="Risk factors", period="FY2025", page=9,
    names=("Alpha Motors Limited", "ALPHA"),
    text="We depend on a few buyers. We cannot assure you that the company will be able to repay "
    "its loans when they fall due. The auditor denied that the accounts give a true and fair view. "
    "There is no assurance that the new plant at Pune will start in FY2026. If the merger is "
    "approved, the company will pay a special dividend to its owners. Rs. 500 crore was not spent. "
    "The plant at Nashik runs at full load. Mr. Rao leads the company since its first year. "
    "Two dealers bring most sales, and their loss could hurt us. The licence runs for ten years, "
    "unless the state ends it.",
)  # fmt: skip


@pytest.mark.parametrize(("says", "quote"), [
    ("The company will be able to repay its loans.",
     "the company will be able to repay its loans when they fall due"),
    ("The accounts give a true and fair view.", "the accounts give a true and fair view"),
    ("The new plant at Pune will start in FY2026.",
     "the new plant at Pune will start in FY2026"),
    ("The company will pay a special dividend.", "the company will pay a special dividend"),
    ("The licence runs for long.", "The licence runs for ten years"),
    ("Plenty was spent.", "Rs. 500 crore was ... spent"),
    ("It has few buyers and pays its owners.",
     "We depend on a few buyers ... the company will pay a special dividend"),
])  # fmt: skip
def test_a_quote_cut_out_of_a_denial_proves_nothing(says, quote):
    [found] = claims.check([Claim(says=says, ref="p1", quote=quote)], [RISKS])
    assert claims.CUT in found.why


@pytest.mark.parametrize(("says", "quote"), [
    ("The plant at Nashik works at its limit.", "The plant at Nashik runs at full load."),
    ("Rao leads it from the start.", "Rao leads the company since its first year"),
    ("It leans on a handful of buyers.", "We depend on a few buyers"),
    ("A pair of dealers matters a lot.", "Two dealers bring most sales"),
])  # fmt: skip
def test_a_denial_in_the_next_sentence_does_no_harm(says, quote):
    [found] = claims.check([Claim(says=says, ref="p1", quote=quote)], [RISKS])
    assert found.why == ()


@pytest.mark.parametrize(("says", "quote"), [
    ("A quarter of revenue comes from one customer.", CUSTOMER),
    ("Nearly half of revenue comes from one customer.", CUSTOMER),
    ("Most of the revenue comes from one customer.", CUSTOMER),
    ("The company is debt free.", "Borrowings fell to ₹1,250 crore"),
    ("Debt plunged.", "Borrowings fell to ₹1,250 crore"),
])  # fmt: skip
def test_a_size_in_words_that_the_quote_does_not_have_is_struck_out(says, quote):
    assert claims.FIGURE in why(says, quote)


def test_a_part_of_a_year_is_no_size():
    assert why("In the second half of FY2025 one customer was large.", CUSTOMER) in (
        (), (claims.PERIOD,))  # fmt: skip

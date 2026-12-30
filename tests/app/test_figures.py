"""Figures by reference: a text holds places only, and code fills them in. Made-up companies."""

from __future__ import annotations

from decimal import Decimal

import pytest

from finbuzz.harness.figures import Figures, Refused
from finbuzz.harness.proof import Known

A, B = "Alpha Motors Limited", "Beta Foods Limited"


def _k(company, metric, period, value, unit="crore", currency="INR", **more):
    return Known(
        company=company, metric=metric, period=period, value=Decimal(str(value)), unit=unit,
        currency=currency, document="your file", place=more.pop("place", "page 2, row 3"), **more,
    )  # fmt: skip


REVENUE = _k(A, "revenue", "FY2025", "5234.60", called="Revenue from operations",
             basis="consolidated")  # fmt: skip
KNOWN = [
    REVENUE,  # f1
    _k(A, "revenue", "FY2024", "4812.30", called="Revenue from operations", basis="consolidated"),
    _k(A, "net profit", "FY2025", "-35", basis="consolidated"),  # f3
    _k(A, "net profit", "FY2024", "380.1", basis="consolidated"),
    _k(A, "ebitda margin", "FY2025", "14.2", "%", ""),  # f5
    _k(A, "ebitda margin", "FY2024", "13.5", "%", ""),
    _k(A, "eps", "FY2024", "38.01", "per share"),  # f7
    _k(B, "revenue", "FY2025", "98040", "lakh"),  # f8
    _k(B, "net income", "FY2025", "1234567.5", "million", "USD"),  # f9
    _k(A, "expenses", "FY2025", "261730", "lakh", basis="consolidated"),  # f10
    _k(A, "revenue", "Q1 FY2026", "1320.4", basis="consolidated"),  # f11
]
FIGURES = Figures(KNOWN)


def _why(text: str) -> str:
    with pytest.raises(Refused) as error:
        FIGURES.fill(text)
    return " ".join(error.value.problems)


# Filling in


def test_a_place_becomes_the_saved_value_with_a_numbered_source():
    filled = FIGURES.fill("Alpha Motors had revenue of {{f1}} in FY2025, after {{f2}} in FY2024.")
    assert filled.text == (
        "Alpha Motors had revenue of ₹5,234.60 crore [1] in FY2025, after ₹4,812.30 crore [2] in "
        "FY2024."
    )
    assert filled.sources[0].line == (
        "[1] Alpha Motors Limited, Revenue from operations, consolidated, FY2025, INR crore, "
        "your file, page 2, row 3"
    )
    assert not filled.marks


@pytest.mark.parametrize(("ref", "shown"), [
    ("f3", "-₹35 crore"), ("f5", "14.2%"), ("f7", "₹38.01 per share"), ("f8", "₹98,040 lakh"),
    ("f9", "$1,234,567.5 million"), ("f10", "₹2,61,730 lakh"),
])  # fmt: skip
def test_each_kind_of_figure_is_shown_as_saved(ref, shown):
    assert FIGURES.fill(f"See {{{{{ref}}}}}.").text == f"See {shown} [1]."


def test_the_same_figure_keeps_its_number():
    filled = FIGURES.fill("First {{f1}}, then {{f2}}, and again {{ f1 }}.")
    assert filled.text.endswith("again ₹5,234.60 crore [1].") and len(filled.sources) == 2


def test_hindi_and_english_give_the_same_figures():
    english = FIGURES.fill("Revenue was {{f1}} in FY2025. The change was {{growth f1 f2}}.")
    hindi = FIGURES.fill("FY2025 में राजस्व {{f1}} रहा। बदलाव {{growth f1 f2}} रहा।")
    assert [s.shown for s in hindi.sources] == [s.shown for s in english.sources]
    assert "राजस्व ₹5,234.60 crore [1] रहा।" in hindi.text and not hindi.marks


def test_a_source_that_says_no_basis_says_so_and_a_formula_is_named():
    made = _k("Your holdings", "value", "2026-03-31", 100, "", formula="quantity × price, v1")
    line = Figures([made]).fill("It is {{f1}}.").sources[0].line
    assert "basis not stated" in line and "quantity × price, v1" in line


# Calculated by code


@pytest.mark.parametrize(("place", "shown", "formula"), [
    ("growth f1 f2", "+8.8%", "([2] − [3]) ÷ [3]"),
    ("difference f5 f6", "+0.7 percentage points", "[2] − [3]"),
    ("difference f3 f4", "-₹415.1 crore", "[2] − [3]"),
    ("share f10 f1", "50.0%", "[2] ÷ [3]"),
    ("difference f1 f10", "+₹2,617.30 crore", "[2] − [3]"),
])  # fmt: skip
def test_a_calculated_figure_comes_from_code_with_its_formula(place, shown, formula):
    filled = FIGURES.fill(f"See {{{{{place}}}}}.")
    assert filled.text == f"See {shown} [1]."
    assert formula in filled.sources[0].line and len(filled.sources) == 3


@pytest.mark.parametrize("place", [
    "growth f3 f4", "growth f4 f3", "growth f2 f1", "growth f1 f8", "growth f1 f4",
    "growth f5 f6", "growth f11 f1", "difference f1 f5", "difference f1 f8", "difference f1 f4",
    "share f1 f2", "share f3 f1", "share f8 f1", "growth f1", "f1 f2", "sum f1 f2", "growth f1 f1",
])  # fmt: skip
def test_a_sum_that_makes_no_sense_is_refused(place):
    assert _why(f"See {{{{{place}}}}}.")


# What a text may not hold


@pytest.mark.parametrize("text", [
    "Revenue was {{f99}}.", "Revenue was {{f0}}.", "Revenue was {{x}}.", "Revenue was {f1}}.",
    "Revenue was ₹5,234.60 crore.", "Revenue was 5234.", "The margin was 14.2%.", "EPS was 9.",
    "EPS was 9 in FY2025.", "Revenue was 2025.", "Revenue of 2025 was reached.",
    "Revenue was five hundred crore.", "The margin was twelve per cent.", "Revenue doubled.",
    "Revenue was {{f1}} crore.", "Revenue was ₹{{f1}}.", "Revenue was -{{f1}}.",
    "Revenue was 1{{f1}}.", "Revenue was {{f1}}5.", "Revenue was {{f1}}k.",
    "Revenue was {{f1}} per employee.", "See {{f1}} {{f2}}.", "Revenue was Rs5234cr.",
    "राजस्व ५,२३४ करोड़ रहा।", "राजस्व पांच करोड़ रहा।", "राजस्व 5 करोड़ रहा।", "मार्जिन १४ प्रतिशत रहा।",
    "मुनाफा दोगुना हुआ।", "Revenue was ５２３４.", "It has 15 plants.", "It has fifteen plants.",
    "Revenue was three times that.", "Costs were ½ of it.", "As source [1] says, it did well.",
    "EPS was nine.", "Revenue5234 it was.", "It was 99 in FY2025.",
])  # fmt: skip
def test_a_figure_that_is_not_a_place_is_refused(text):
    assert _why(text)


@pytest.mark.parametrize("text", [
    "1. Revenue was {{f1}}.\n2. The margin was {{f5}}.", "The file has 3 tables.",
    "In the year ended 31 March 2025 revenue was {{f1}}.", "By 31 March the year is over.",
    "Q1 FY2026 revenue was {{f11}}.", "In 2025 the company wrote this.", "It names two years.",
    "Earnings per share are profit for each share.", "FY2024-25 is the year the file calls FY2025.",
])  # fmt: skip
def test_counts_lists_dates_and_years_pass(text):
    assert not FIGURES.fill(text).marks


def test_a_name_with_a_digit_is_no_figure():
    made = Figures([_k("3M India Limited", "revenue", "FY2025", 10)])
    assert made.fill("3M India had revenue of {{f1}}.").text.startswith("3M India had")


# Sentences that do not fit their figure


@pytest.mark.parametrize(("text", "why"), [
    ("Zenith Plastics had revenue of {{f1}}.", "company"),
    ("Beta Foods had revenue of {{f1}}.", "company"),
    ("Beta Foods makes biscuits. Revenue was {{f1}}.", "company"),
    ("Revenue was {{f1}} in FY2024.", "period"),
    ("Net profit was {{f1}}.", "measure"),
    ("Standalone revenue was {{f1}}.", "consolidated or standalone"),
    ("Revenue fell by {{growth f1 f2}}.", "which way"),
    ("Revenue fell to {{f1}} from {{f2}}.", "which way"),
    ("Revenue rose to {{f1}}.", "which way"),
    ("Profits grew sharply.", "which way"),
    ("राजस्व घटकर {{f1}} रहा।", "which way"),
    ("Revenue was not {{f1}}.", "change what"),
    ("The revenue target was {{f1}}.", "change what"),
])  # fmt: skip
def test_a_sentence_that_does_not_fit_its_figure_is_marked(text, why):
    filled = FIGURES.fill(text)
    assert why in " ".join(filled.marks) and "[Check:" in filled.text


@pytest.mark.parametrize("text", [
    "Alpha Motors had revenue of {{f1}}, and Beta Foods had {{f8}}.",
    "Revenue rose by {{growth f1 f2}} to {{f1}}.", "Revenue rose from {{f2}} to {{f1}}.",
    "Net profit fell by {{difference f3 f4}}.", "Expenses were {{share f10 f1}} of revenue.",
])  # fmt: skip
def test_a_sentence_that_fits_is_not_marked(text):
    assert not FIGURES.fill(text).marks


def test_the_mark_stands_before_its_own_sentence():
    filled = FIGURES.fill("Revenue was {{f1}}. Zenith Plastics had {{f2}}.")
    assert filled.text.startswith("Revenue was ₹5,234.60 crore [1]. [Check:")


# References


def test_a_figure_that_the_file_leaves_open_or_says_twice_gets_no_reference():
    known = [
        _k(A, "revenue", "FY2025", 5), _k(A, "revenue", "FY2025", 6),
        _k(A, "tax", "FY2025", 1, open="no unit"), _k(A, "eps", "FY2025", 2, "per share"),
        _k(A, "eps", "FY2025", 2, "per share"),
    ]  # fmt: skip
    figures = Figures(known)
    assert [k.metric for k in figures.refs.values()] == ["eps"] and figures.left_out == 2


def test_a_template_asks_for_the_place_of_its_figure():
    assert FIGURES.place(REVENUE) == "{{f1}}"
    with pytest.raises(KeyError):
        FIGURES.place(_k(B, "tax", "FY2025", 1))


def test_the_list_for_a_model_holds_labels_and_no_values():
    listed = FIGURES.listing()
    assert "{{f1}} Alpha Motors Limited | Revenue from operations | consolidated | FY2025" in listed
    assert "5234" not in listed and "5,234" not in listed


def test_a_long_list_keeps_what_the_question_names():
    many = [_k(A, f"item {i}", "FY2025", i) for i in range(500)]
    figures = Figures([*many, REVENUE])
    asked = figures.near("What was the revenue in FY2025?")
    assert "f501" in asked and len(asked) < 100


# Asking a model


def test_a_model_that_writes_a_figure_is_asked_once_more():
    replies = ["Revenue was ₹5,234.60 crore.", "Revenue was {{f1}}."]
    seen = []
    filled = FIGURES.write(lambda t: seen.append(t) or replies[len(seen) - 1], "Revenue?")
    assert filled.text == "Revenue was ₹5,234.60 crore [1]."
    assert "₹5,234.60" in seen[1] and len(seen) == 2


def test_a_model_that_goes_on_writing_figures_is_refused():
    with pytest.raises(Refused):
        FIGURES.write(lambda _: "Revenue was 5234 crore.", "Revenue?")


def test_a_reference_that_was_not_offered_is_refused():
    many = Figures([_k(A, f"item {i}", "FY2025", i) for i in range(500)])
    with pytest.raises(Refused):
        many.write(lambda _: "It was {{f499}}.", "What is this?")


def test_a_long_text_is_checked_quickly():
    import time

    start = time.process_time()
    FIGURES.fill("Revenue was {{f1}} in FY2025. " * 700)
    for text in ("{{" * 9_000, "1," * 9_000, "A " * 9_000, "- " * 9_000):
        with pytest.raises(Refused):
            FIGURES.fill(text + " 77")
    assert time.process_time() - start < 5

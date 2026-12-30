"""The three results of the checker, the company typed into the form, and what is taken out."""

from __future__ import annotations

from decimal import Decimal
from functools import cache

import pytest

from finbuzz import sandbox
from finbuzz.files import reader
from finbuzz.harness import proof, proof_figures
from finbuzz.harness.proof import Known

from . import proof_attacks as attacks
from . import test_proof as older
from . import test_proof_reports as reports
from .test_proof import KNOWN, PAGES, A

needs_box = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


@cache
def _known(name: str) -> tuple[Known, ...]:
    company, content = attacks.DOCS[name]
    return tuple(proof_figures.read(reader.read(content()), "f", company))


def _numbers(name: str, text: str, typed: bool = True) -> list[proof.Finding]:
    company = attacks.DOCS[name][0] if typed else ""
    return [f for f in proof.check(text, _known(name), company=company) if f.kind == "number"]


@needs_box
@pytest.mark.parametrize("typed", [True, False])
@pytest.mark.parametrize(("name", "text"), attacks.WRONG)
def test_no_attack_is_proven(name, text, typed):
    found = _numbers(name, text, typed)
    assert found and not all(f.ok for f in found), found


@needs_box
@pytest.mark.parametrize(("name", "text"), attacks.RIGHT)
def test_the_typed_company_counts_as_the_company_of_the_text(name, text):
    found = _numbers(name, text)
    assert found and all(f.ok for f in found), found


# Three results


def _one(text: str, **more) -> proof.Finding:
    return next(f for f in proof.check(text, KNOWN, **more) if f.kind == "number")


def test_another_value_differs_from_the_file_and_shows_it():
    found = _one("Alpha Motors had revenue of ₹5,324.6 crore in FY2025.")
    assert (found.result, found.known.value, found.ok) == ("differs", Decimal("5234.6"), False)


@pytest.mark.parametrize("text", [
    "Alpha Motors had revenue of ₹5,324.6 crore.",
    "Alpha Motors' domestic revenue was ₹900 crore in FY2025.",
    "Alpha Motors' net profit was ₹500 crore in FY2025.",
    "Alpha Motors' capital expenditure was ₹300 crore in FY2025.",
    "Alpha Motors' revenue was $5,000 crore in FY2025.",
    "Zenith Plastics' revenue was ₹5,000 crore in FY2025.",
])  # fmt: skip
def test_what_is_not_clear_could_not_be_checked(text):
    found = _one(text)
    assert found.result == "unchecked" and found.why


def test_a_figure_with_a_basis_is_not_said_to_differ_from_a_text_without_one():
    known = [KNOWN[0].model_copy(update={"basis": "consolidated"})]
    text = "Alpha Motors had revenue of ₹5,000 crore in FY2025."
    found = proof.check(text, known)[0]
    assert found.result == "unchecked" and "consolidated or standalone" in found.why
    assert found.nowhere, "but it is said that no accounts have this value"


def test_a_value_of_one_of_the_two_accounts_is_not_called_wrong():
    both = [KNOWN[0].model_copy(update={"basis": b, "value": Decimal(v)})
            for b, v in (("consolidated", "5234.6"), ("standalone", "4000"))]  # fmt: skip
    for value, nowhere in (("5,234.6", False), ("4,000", False), ("4,500", True)):
        text = f"Alpha Motors had revenue of ₹{value} crore in FY2025."
        [found] = proof.check(text, both)
        assert (found.result, found.nowhere) == ("unchecked", nowhere), value


def test_a_typed_company_that_the_file_does_not_know_proves_nothing():
    found = _one("Revenue was ₹5,234.6 crore in FY2025.", company="Zenith Plastics")
    assert found.result == "unchecked"
    assert _one("Revenue was ₹5,234.6 crore in FY2025.", company=A).ok


# The closest figures


def test_the_closest_figures_are_listed_for_a_number_without_proof():
    found = _one("Alpha Motors' EBITDA margin was 13.5% in FY2025.")
    first, second = found.closest[:2]
    assert (first.metric, first.period, second.period) == ("EBITDA margin", "FY2025", "FY2024")
    assert len(found.closest) <= 3


def test_the_same_value_elsewhere_is_among_the_closest():
    found = _one("Alpha Motors' tax was ₹98.7 crore in Q1 FY2026.")
    assert found.closest[0].metric == "Net profit" and found.closest[0].value == Decimal("98.7")


def test_a_proven_number_needs_no_closest_figures():
    assert _one("Alpha Motors had revenue of ₹5,234.6 crore in FY2025.").closest == ()


def test_many_numbers_and_many_figures_are_compared_quickly():
    import time

    known = [
        KNOWN[0].model_copy(update={"metric": f"item {i % 50}", "value": Decimal(i)})
        for i in range(20_000)
    ]
    start = time.process_time()
    found = proof.check("It was ₹77 crore. " * 1_000, known)
    assert len(found) == 1_000 and time.process_time() - start < 10


@needs_box
@pytest.mark.parametrize("beside", [
    "Zenith Plastics reported revenue of ₹900 crore in Q2 FY27.", "The rival made ₹900 crore.",
])  # fmt: skip
def test_a_stranger_on_either_side_stops_a_figure_without_a_name(beside):
    own = "Consolidated revenue from operations was ₹1,615 crore in Q2 FY27."
    for text in (f"{own} {beside}", f"{beside} {own}"):
        found = next(f for f in _numbers("QR", text) if "1,615" in f.text)
        assert found.result == "unchecked" and found.why
    named = f"Narmada Polyfab Limited's c{own[1:]} {beside}"
    assert _numbers("QR", named)[0].ok


def _every_wrong_sentence():
    for text in (*older.WRONG, *older.WRONG_LATER):
        yield older.KNOWN, text, older.PAGES
    for kind in reports.KINDS:
        for name, text in reports.made.WRONG:
            yield reports.known(kind, name), text, None
        for right, name, text in reports.BLIND:
            if not right:
                yield reports.blind(kind, name), text, None
    for name, right, text in reports.proof_probes.SENTENCES:
        if not right:
            yield reports.probed(name), text, None


@needs_box
def test_the_typed_company_lets_no_older_wrong_sentence_through():
    proven = set()
    for known, text, pages in _every_wrong_sentence():
        for company in {k.company for k in known}:
            found = [
                f for f in proof.check(text, known, pages, company=company) if f.kind != "count"
            ]
            if found and all(f.ok for f in found):
                proven.add(text)
    # It was wrong only because nobody had said whose revenue this is.
    assert proven == {"The revenue was ₹5,234.6 crore in FY2025."}


def _every_right_sentence():
    for text in (*older.RIGHT, *older.RIGHT_LATER, *older.RIGHT_BUT_REFUSED):
        yield older.KNOWN, text
    for kind in reports.KINDS:
        for name, text in reports.made.RIGHT:
            yield reports.known(kind, name), text
        for right, name, text in reports.BLIND:
            if right:
                yield reports.blind(kind, name), text
    for name, text in attacks.RIGHT:
        yield _known(name), text


@needs_box
def test_no_right_sentence_is_said_to_differ_from_the_file():
    for known, text in _every_right_sentence():
        for company in ("", *{k.company for k in known}):
            found = proof.check(text, known, company=company)
            assert not [f for f in found if f.result == "differs"], text


def test_a_word_with_a_capital_at_the_beginning_is_no_company():
    text = "Revenue was ₹5,234.6 crore in FY2025. Demand was steady."
    found = proof.check(text, KNOWN[:1], company=A)
    assert [f.result for f in found] == ["proven"]


# Taking sentences out


def test_a_sentence_without_proof_is_withheld_whole_with_its_reason():
    text = (
        "Alpha Motors had revenue of ₹5,234.6 crore in FY2025. Its revenue rose to ₹9,999 crore in "
        "FY2025. It sells cars in 6 states."
    )
    made = proof.clean(text, KNOWN)
    assert made.text == (
        "Alpha Motors had revenue of ₹5,234.6 crore in FY2025. [sentence withheld] It sells cars "
        "in 6 states."
    )
    assert [w.sentence for w in made.withheld] == ["Its revenue rose to ₹9,999 crore in FY2025."]
    assert made.withheld[0].why


def test_a_sentence_with_a_wrong_quote_is_withheld():
    text = 'It says "The auditor has no reservation" (page 4). Alpha Motors sells cars.'
    made = proof.clean(text, KNOWN, PAGES)
    assert made.text == "[sentence withheld] Alpha Motors sells cars."


def test_a_long_sentence_is_withheld_with_all_its_parts():
    text = "Alpha Motors " + "very " * 400 + "had revenue of ₹1 crore in FY2025. All is well."
    made = proof.clean(text, KNOWN)
    assert made.text == "[sentence withheld] All is well." and len(made.withheld) == 1


def test_hindi_sentences_are_withheld_one_by_one():
    text = "Alpha Motors का राजस्व FY2025 में ₹9,999 करोड़ रहा। साल अच्छा रहा।"
    assert proof.clean(text, KNOWN).text == "[sentence withheld] साल अच्छा रहा।"

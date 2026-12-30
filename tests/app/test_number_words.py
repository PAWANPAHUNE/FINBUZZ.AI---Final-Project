"""Every way to write a figure is found: glued to a unit, in brackets, in English or Hindi words."""

from __future__ import annotations

import time

import pytest

from finbuzz.harness import numbers
from finbuzz.harness.number_words import SPOKEN


def bad(answer: str, *sources: str) -> list[str]:
    return [n.text for n in numbers.unproven(answer, sources)]


@pytest.mark.parametrize(
    "answer",
    ["876543INR", "765432rupees", "₹9,87,654(approx)", "987654(9)", "12345abc", "_987654_",
     "Ends.987654", "9lakhrupees", "Rupees987654", "250000m", "nine lakh", "Nine-Lakh",
     "two crore fifty lakh", "nine hundred", "a thousand", "one and a half crore",
     "nine point five lakh", "half a million", "9 hundred", "ninelakh", "seven percent",
     "9 लाख", "9 करोड़", "नौ लाख", "ढाई लाख", "डेढ़ करोड़", "दो हजार पाँच सौ", "९८७६५४",
     "सात प्रतिशत", "nau lakh", "do crore", "paanch hazaar"],
)  # fmt: skip
def test_a_figure_without_proof_is_found_and_removed_whole(answer) -> None:
    assert bad(f"It is {answer} now."), answer
    left = numbers.remove(f"It is {answer} now.", [])
    rest = left.replace(numbers.REMOVED, "")
    assert not any(c.isdigit() for c in rest.replace("(9)", "")), left
    assert "lakh" not in rest.lower().replace("lakhrupees", "") and "लाख" not in rest, left


@pytest.mark.parametrize(
    ("answer", "source"),
    [("nine lakh", "900000"), ("₹9,00,000", "I earn nine lakh"), ("₹9,00,000", "मेरी आय नौ लाख है"),
     ("two crore fifty lakh", "25000000"), ("one and a half crore", "₹1.5 crore"),
     ("डेढ़ करोड़", "15000000"), ("साढ़े तीन लाख", "3,50,000"), ("सवा दो लाख", "225000"),
     ("दो हजार पाँच सौ", "2500"), ("nine hundred", "900"), ("9 hundred", "900"),
     ("9 लाख", "9 lakh"), ("one lakh crore", "1000000000000"), ("₹9,87,654(approx)", "987654"),
     ("876543INR", "876543"), ("seven percent", "7%"), ("nine point five lakh", "950000"),
     ("twenty-five thousand", "25000"), ("उनचास हज़ार", "49000"), ("half a million", "500000"),
     ("five hundred and twelve", "512"), ("०.५%", "0.5%"), (".5%", "0.5 %")],
)  # fmt: skip
def test_a_figure_in_words_is_worth_what_it_says(answer, source) -> None:
    assert bad(f"It is {answer}.", source) == []


@pytest.mark.parametrize(
    "answer",
    ["See section 80C, 80CCD(1B), 115BAC and 10(10D).", "The 10th of the 1990s.", "FY2026, H1FY26",
     "Lakhs of people save crores.", "A few thousand, per lakh, in hundreds.", "The 200DMA fell.",
     "One of three reasons.", "Do it once. The hundred best.", "NIFTY50, sma_200 and INE009A01021",
     "दो कारण हैं।", "लाखों लोग", "Read v1.2 and step_3."],
)  # fmt: skip
def test_names_and_loose_words_are_no_figures(answer) -> None:
    assert bad(answer) == []


def test_all_hindi_numbers_up_to_99_are_known() -> None:
    assert set(range(1, 100)) <= {int(v) for v in SPOKEN.values() if v == int(v)}


@pytest.mark.parametrize(
    "text", ["nine " * 20_000, "9," * 40_000, "a" * 50_000 + "9", "9(" * 30_000]
)
def test_a_long_text_takes_no_long_time(text) -> None:
    began = time.monotonic()
    numbers.find(text)
    assert time.monotonic() - began < 3


def test_a_tax_year_is_one_name_and_needs_one_proof() -> None:
    known = ["the rules of 2027"]
    assert not numbers.unproven("Rules for 2027-28, FY 2027–28, and 2027/28.", known)
    assert [n.text for n in numbers.unproven("From 2027-31", known)] == ["31"]


def test_a_day_nobody_named_is_told_as_a_day() -> None:
    known = ["bought on 29 December 2026"]
    days, rest = numbers.unproven_days("2026-12-29; 2026-06-30; 40", known)
    assert days == ["30 June 2026"] and rest.split() == [";", ";", "40"]

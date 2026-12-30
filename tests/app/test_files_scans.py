"""A figure from a scanned page counts only when nothing speaks against it."""

from __future__ import annotations

import pytest

from finbuzz.files.scans import GAP, sure


def test_what_two_readings_agree_on_stays() -> None:
    page = "Revenue 87,915.50 crore\nLoss (5,72,611.20)\nMargin 16.3% in 2025, page 65"
    assert sure(page, page) == (page, 0)


def test_a_figure_that_the_second_reading_does_not_have_is_a_gap() -> None:
    assert sure("Tax 4,120 and 4,120", "Tax 4,120 and 4,128") == (f"Tax 4,120 and {GAP}", 1)


@pytest.mark.parametrize("line", [
    "Revenue was 152,611 crore", "Revenue was [52,611 crore", "a dividend of (120.31 for each",
    "a dividend of 0114.82 lakh", "Tax 1,73,851,82", "Tax 3,94.309", "Tax 5.12.3", "of L20.31 for",
    "Tax 94,1", "Costs 12,3456",
])  # fmt: skip
def test_what_no_indian_figure_looks_like_is_a_gap(line) -> None:
    text = f"All in Rs crore. {line}"
    assert sure(text, text)[1] == 1, sure(text, text)


def test_a_page_in_dollars_may_group_by_thousands() -> None:
    page = "Net sales were 391,035 million and 152,611 of them abroad"
    assert sure(page, page) == (page, 0)


def test_a_minus_in_brackets_and_a_year_in_brackets_stay() -> None:
    page = "Loss (1,250.00) crore [2024] and (12)"
    assert sure(page, page) == (page, 0)


def test_the_sign_goes_with_its_figure_and_a_minus_stays_a_minus() -> None:
    text = "All in lakh. It was [152,611 and ([99,186 and (1,2,3)"
    assert sure(text, text)[0] == f"All in lakh. It was {GAP} and {GAP} and ({GAP})"

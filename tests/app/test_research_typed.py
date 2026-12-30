"""Typed figures and forms: a line that is not clear is refused, an example is never saved."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from finbuzz.services.registry import get
from finbuzz.services.research import typed
from finbuzz.web import forms


def test_lines_as_a_person_writes_them():
    text = """Retained earnings, FY2025, 1,200.5 crore

shares; 2024-03-31; 41500000
cash: FY24: -₹3 lakh"""
    assert typed.read(text) == [
        ("retained_earnings", date(2025, 3, 31), Decimal("12005000000")),
        ("shares", date(2024, 3, 31), Decimal(41500000)),
        ("cash", date(2024, 3, 31), Decimal(-300000)),
    ]


@pytest.mark.parametrize("line", ["cash 300", "luck, FY2025, 3", "cash, Q1 FY2025, 3",
                                  "cash, FY2025, about 3", "cash, FY2025, 1,20 crore",
                                  "cash, FY2025, 100,1450"])  # fmt: skip
def test_an_unclear_line_is_refused_with_the_right_form(line):
    with pytest.raises(ValueError, match="FY2025"):
        typed.read(line)


def test_a_form_shows_its_example_but_does_not_fill_it_in():
    held = {f["name"]: f for f in forms.fields(get("research.judge_promise"))}
    assert held["promise"]["start"] is None and "new plant at Pune" in held["promise"]["example"]
    assert held["verdict"]["start"] is None
    symbol = forms.fields(get("research.promises"))[0]
    assert symbol["start"] is None and symbol["example"] == "INFY"

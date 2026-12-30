"""What every result page says of itself: partial, old, what was entered, and no empty table."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.income import compare, plan

from .fake_data import FakeData
from .form_help import Form, open_form
from .service_help import go_on
from .test_pages_work import me, user_of  # noqa: F401

TODAY = D(2026, 12, 24)


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    for module in (plan, compare):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


@pytest.fixture
def page(asha, me, db):
    data = FakeData(today=TODAY)
    data.share("ABC", start=D(2025, 1, 1), days=516, price=100)
    data.dividend("ABC", D(2026, 6, 4), 5)

    def run(name: str, **typed: str) -> str:
        reply = open_form(asha, name).send(asha, typed)
        assert reply.status_code == 303, Form(reply.text).text
        where = reply.headers["location"]
        go_on(db, me, where.rsplit("/", 1)[1], data=data)
        return asha.get(where).text

    return run


def test_a_partial_result_says_so_before_its_figures(page) -> None:
    text = page("income.plan", holdings="ABC, 200")
    assert "<strong>Partial.</strong>" in text
    assert text.index("Partial.") < text.index("Your shares paid")
    whole = page("income.plan", holdings="ABC, 200", top_rate="30", resident="true")
    assert "Partial." not in whole


def test_a_table_without_rows_says_so_and_has_no_columns(page) -> None:
    text = page("income.plan", holdings="ABC, 200", top_rate="30", resident="true")
    assert "By share" in text
    after = text.split("Announced for the next months")[1]
    assert after.index("This list is empty.") < after.index("<h2>")
    assert "<table" not in after.split("<h2>")[0]


def test_words_for_large_numbers_are_read_and_shown_back(page) -> None:
    typed = {"until": "2029-12-24", "deposit_rate": "7", "fund_return": "7", "top_rate": "30",
             "resident": "true"}  # fmt: skip
    for text in ("25 lakhs", "25L", "0.25 cr", "2500k", "₹25,00,000"):
        shown = page("income.compare", amount=text, **typed)
        assert "as it was read" in shown and "<dd>25,00,000</dd>" in shown, text


def test_lines_are_shown_back_as_they_were_read(page) -> None:
    text = page("income.plan", holdings="ABC, 2k, 1450.50", top_rate="30", resident="true")
    assert "symbol ABC, quantity 2,000, average cost 1,450.5" in text
    assert "<dt>Market</dt>" not in text, "a usual value that nobody changed is not repeated"

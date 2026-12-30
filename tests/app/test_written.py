"""Numbers and lines as people write them, in every service that reads them.

A missing space must never make another number: a line is read as it was meant, or it is refused
with both ways of reading it."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from finbuzz.services import written
from finbuzz.services.registry import all_capabilities
from finbuzz.services.risk import tradebook
from finbuzz.web import forms, typed

NUMBERS = {
    "5,00,000": 500000, "500,000": 500000, "25 lakhs": 2500000, "25L": 2500000, "2.5 Cr": 25000000,
    "1.5 crore": 15000000, "50k": 50000, "₹5 lakh": 500000, "Rs. 1,234.50": Decimal("1234.5"),
    "-₹1,00,000": -100000, "25,000/-": 25000, ".5": Decimal("0.5"), "7": 7, "10 thousand": 10000,
}  # fmt: skip
NO_NUMBERS = ("100,1450", "10,1450.50", "1,00,00", "0,500", "5 apples", "five", "", "7%", "1,2,3")


def test_numbers_as_people_write_them():
    assert {t: written.number(t) for t in NUMBERS} == NUMBERS
    assert [t for t in NO_NUMBERS if written.number(t) is not None] == []
    assert (typed.number("1.5 cr"), typed.number("-₹1,234.50")) == ("15000000", "-1234.50")
    assert typed.number("0,500") == "0,500" and typed.number("cheap") == "cheap"


@pytest.mark.parametrize(
    ("line", "ways"),
    [
        ("INFY, 100,1450", [["INFY", "100", "1450"]]),
        ("INFY, 10,1450.50", [["INFY", "10", "1450.50"]]),
        ("TCS,5,3,00,000", [["TCS", "5", "3,00,000"]]),
        ("INFY, 10,500", [["INFY", "10,500"], ["INFY", "10", "500"]]),
        ("A, new: 1,held: 2", [["A", "new: 1", "held: 2"]]),
        ("House,25L,7", [["House", "25L", "7"]]),
    ],
)
def test_the_ways_to_read_a_line(line, ways):
    assert written.readings(line) == ways


def test_a_line_full_of_commas_ends_soon():
    line = "A" + ",123" * 300
    assert len(written.readings(line)) > written.MOST_WAYS


# Every service with a box of lines


def boxes() -> list[tuple]:
    """Each service, the name of its box and the lines of its example or of its description."""
    found = []
    for held in all_capabilities().values():
        for f in forms.fields(held):
            text = held.example.get(f["name"])
            if f["widget"] == "long" and isinstance(text, str) and ", " in text:
                try:
                    ready = held.takes.model_validate(held.example)
                except ValidationError:
                    continue  # Its example needs a file or an idea of the person.
                if isinstance(getattr(ready, f["name"]), list):
                    found.append(pytest.param(held, f["name"], text, id=f"{held.id}.{f['name']}"))
    return found


def as_read(held, name: str, text: str) -> object:
    try:
        return getattr(held.takes.model_validate({**held.example, name: text}), name)
    except ValidationError as error:
        return error


def test_there_are_many_such_boxes():
    assert len(boxes()) >= 15


@pytest.mark.parametrize(("held", "name", "text"), boxes())
def test_a_missing_space_never_changes_a_value(held, name, text):
    right = as_read(held, name, text)
    assert not isinstance(right, ValidationError), right
    at = -1
    while (at := text.find(", ", at + 1)) >= 0:
        slip = text[: at + 1] + text[at + 2 :]
        got = as_read(held, name, slip)
        assert isinstance(got, ValidationError) or got == right, (slip, got)


@pytest.mark.parametrize(("held", "name", "text"), boxes())
def test_bars_between_the_columns_always_work(held, name, text):
    assert as_read(held, name, text.replace(", ", " | ")) == as_read(held, name, text)


def columns(held_id: str, name: str) -> list[dict]:
    held = all_capabilities()[held_id]
    return next(f["columns"] for f in forms.fields(held) if f["name"] == name)


def test_every_box_with_columns_reads_a_missing_space_as_two_values():
    seen = 0
    for held in all_capabilities().values():
        for f in forms.fields(held):
            if f["widget"] != "rows":
                continue
            seen += 1
            sample = {"number": "1450", "date": "2026-01-31", "choice": None}
            cells = [sample.get(c["widget"], "INFY") or str(c["options"][0]) for c in f["columns"]]
            right = typed.rows(" | ".join(cells), f["columns"])
            for gap in range(1, len(cells)):
                line = ", ".join(cells[:gap]) + "," + ", ".join(cells[gap:])
                if any(c["widget"] == "long" for c in f["columns"]) and "," not in line:
                    continue
                assert typed.rows(line, f["columns"]) == right, (held.id, line)
    assert seen >= 5


def test_both_readings_are_shown_and_neither_is_taken():
    columns_ = columns("risk.exposure", "holdings")
    with pytest.raises(typed.Unclear) as stop:
        typed.rows("INFY, 10,500", columns_)
    assert "“INFY | 10,500” or “INFY | 10 | 500”" in str(stop.value)
    [plan] = [h for h in all_capabilities().values() if h.id == "income.plan"]
    with pytest.raises(ValidationError, match=r"“INFY \| 10,500” or “INFY \| 10 \| 500”"):
        plan.takes(holdings="INFY, 10,500")


# Trades


def test_a_price_with_a_comma_does_not_lose_its_end():
    head = "symbol,date,side,quantity,price\n"
    with pytest.raises(tradebook.Unreadable, match="more values"):
        tradebook.read(head + "ITC,2023-06-01,buy,200,1,400")
    fills, _ = tradebook.read(head + 'ITC,2023-06-01,buy,200,"1,400"\nABC, 2023-06-01, buy, 5, 10,')
    assert [(f.quantity, f.price, f.day) for f in fills] == [
        (200, 1400, date(2023, 6, 1)), (5, 10, date(2023, 6, 1)),
    ]  # fmt: skip
    with pytest.raises(tradebook.Unreadable, match="cannot be read"):
        tradebook.read(head + 'ITC,2023-06-01,buy,"100,1450",400')

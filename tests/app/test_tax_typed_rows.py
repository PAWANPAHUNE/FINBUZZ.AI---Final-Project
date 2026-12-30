"""Records typed on lines: what is clear is read, what is not clear is asked for."""

from datetime import date
from decimal import Decimal
from typing import Literal

import pytest
from pydantic import ValidationError

from finbuzz.services.kit import Given
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.tax.trades import Happened


class Deal(Given):
    symbol: str
    quantity: Decimal
    price: Decimal | None = None
    day: date | None = None
    side: Literal["buy", "sell"] = "buy"
    at_issue: bool = True


DEALS = rows_of(Deal, "symbol", "quantity", "price")
HAPPENED = rows_of(Happened, "kind", "symbol", "day")


class Input(Given):
    deals: DEALS = lines("One on each line, as: INFY, 10, 1500")


def read(text):
    return Input(deals=text).deals


def test_reads_lines_with_named_extras_and_indian_numbers():
    first, second = read("INFY, 1,00,000, ₹1,500.50\n\nTCS; 5 lakh; day: 31-01-2026; side: sell")
    assert (first.symbol, first.quantity, first.price) == ("INFY", 100000, Decimal("1500.50"))
    assert (second.quantity, second.price, second.day) == (500000, None, date(2026, 1, 31))
    assert second.side == "sell"


def test_a_first_line_with_names_gives_the_order():
    (one,) = read("price\tsymbol\tquantity\tat issue\n12.5\tABC\t3\tno")
    assert (one.symbol, one.quantity, one.price, one.at_issue) == ("ABC", 3, Decimal("12.5"), False)


def test_plain_commas_work_and_a_number_that_could_be_two_is_asked_for():
    assert read("ABC,10,1500")[0].price == 1500
    with pytest.raises(ValidationError, match="“ABC | 100,150” or “ABC | 100 | 150”"):
        read("ABC,100,150")


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("ABC, ten", "line 1: quantity is no number"),
        ("ABC, 1, 2, 3", "more entries than"),
        ("A, 1\nB, 1, day: soon", "line 2: day is no day"),
        ("A, 1, at issue: perhaps", "yes or no"),
    ],
)
def test_what_cannot_be_read_names_its_line(text, says):
    with pytest.raises(ValidationError, match=says):
        read(text)


def test_records_and_json_text_still_work():
    assert Input(deals=[{"symbol": "A", "quantity": 1}]).deals == read(
        '[{"symbol":"A","quantity":1}]'
    )
    assert Input().deals == read("") == []


def test_real_events_of_the_tax_page_fit_on_a_line():
    class Events(Given):
        happened: HAPPENED = lines("x")

    (bonus,) = Events(happened="bonus, ABC, 3 Jun 2024, new: 1, held: 2").happened
    assert (bonus.kind, bonus.day, bonus.new, bonus.held) == ("bonus", date(2024, 6, 3), 1, 2)

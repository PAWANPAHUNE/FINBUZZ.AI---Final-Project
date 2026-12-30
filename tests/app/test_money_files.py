"""Statements that once gave a wrong amount: the money review of 30 December 2026."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.files import holdings, private, reader
from finbuzz.services.files import NORMAL

from . import file_samples as make

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
HEAD = ["Symbol", "Quantity", "Current Value"]


def _read(rows: list[list]) -> holdings.Import:
    return holdings.read(reader.read(make.csv(rows)))


# The scale of one table is not the scale of the next


def test_a_table_in_rupees_below_one_in_lakhs_stays_in_rupees():
    found = _read([
        ["Amount in Rs lakhs"], HEAD, ["ALPHA", 10, 2],
        ["Symbol", "Quantity", "Current Value (INR)"], ["BETA", 5, 5000],
    ])  # fmt: skip
    assert [h.value for h in found.holdings] == [200_000, 5000]


def test_a_header_that_is_printed_again_keeps_the_scale():
    found = _read([["Amount in Rs lakhs"], HEAD, ["ALPHA", 10, 2], HEAD, ["BETA", 5, 3]])
    assert [h.value for h in found.holdings] == [200_000, 300_000]


def test_another_table_that_names_no_unit_is_not_guessed():
    found = _read([
        ["Amount in Rs lakhs"], HEAD, ["ALPHA", 10, 2],
        ["Scheme Name", "Units", "Value"], ["Made Up Fund", 5, 5000],
    ])  # fmt: skip
    assert [h.value for h in found.holdings] == [200_000, None]
    assert [x.text for x in found.unread] == ["5000"]


# A holding is no total


def test_a_holding_that_equals_the_sum_of_those_above_it_stays_a_holding():
    found = _read([HEAD, ["ALPHA", 1, 100], ["BETA", 2, 200], ["GAMMA", 3, 300]])
    assert [(h.symbol, h.value) for h in found.holdings] == [
        ("ALPHA", 100), ("BETA", 200), ("GAMMA", 300),
    ]  # fmt: skip
    assert not found.totals


def test_a_named_holding_with_its_price_stays_a_holding():
    head = ["Stock Name", "Quantity", "LTP", "Current Value"]
    rows = [["Alpha Works", 1, 100, 100], ["Beta Mills", 2, 100, 200], ["Gamma Oil", 3, 100, 300]]
    assert len(_read([head, *rows]).holdings) == 3


# Shares that are pledged


def test_pledged_shares_are_part_of_a_total_quantity():
    found = _read([
        ["Symbol", "Total Quantity", "Quantity Pledged (Margin)", "LTP", "Current Value"],
        ["ALPHA", 10, 4, 100, 1000],
    ])  # fmt: skip
    assert [(h.quantity, h.value) for h in found.holdings] == [(10, 1000)]


def test_pledged_shares_of_a_total_quantity_without_a_value():
    found = _read([
        ["Symbol", "Total Quantity", "Quantity Pledged (Margin)", "LTP"], ["ALPHA", 10, 4, 100],
    ])  # fmt: skip
    assert [(h.quantity, h.value) for h in found.holdings] == [(10, 1000)]


# The day of a trade


@pytest.mark.parametrize("first", ["Date", "Settlement Date"])
def test_the_day_of_a_trade_is_not_the_day_it_was_settled(first):
    found = _read([
        ["Symbol", first, "Transaction Date", "Side", "Quantity", "Price"],
        ["ALPHA", "2026-04-01", "2026-03-31", "sell", 1, 100],
    ])  # fmt: skip
    assert [t.at.date() for t in found.trades] == [date(2026, 3, 31)]


# Two accounts with the same end


def test_two_accounts_that_end_alike_stay_two():
    known = {"AA1234", "BB1234", "CC9999", ""}
    shown = private.shortened(known)
    assert len({shown[a] for a in known}) == 4
    assert "AA1234" not in str(shown.values()) and shown["CC9999"] == "...9999"
    hidden = private.hide({"rows": [["AA1234", "BB1234"], ["CC9999", "x AA1234"]]}, known)
    assert hidden["rows"] == [
        [shown["AA1234"], shown["BB1234"]], ["...9999", f"x {shown['AA1234']}"],
    ]  # fmt: skip


def test_the_marks_of_accounts_do_not_hang_on_their_order():
    assert private.shortened(["BB1234", "AA1234"]) == private.shortened(["AA1234", "BB1234"])


# A sum that is carried to another page is no holding


@pytest.mark.parametrize("label", [
    "Carried Forward", "Brought Forward", "Balance C/F", "B/F", "Total carried forward",
    "Carried Over", "Balance carried forward to next page", "Running Total", "Sub-total c/f",
    "Carried to next page", "Brought from previous page", "Carried Forward (INR)",
    "Carried Forward - Rs.", "[Carried-Forward]", "C/F (₹ in lakhs)", "CARRIED FWD", "C.F.",
    "Total C/Fwd", "CarriedForward", "Brought forward from page 2", "Bal. b/f", "Page 1 total c/f",
    "Total of previous page", "\uff23arried Forward*",
])  # fmt: skip
def test_a_sum_carried_to_another_page_is_not_counted_again(label):
    found = _read([HEAD, ["ALPHA", 1, 100], ["BETA", 2, 200], [label, 3, 300]])
    assert sum(h.value for h in found.holdings) == 300
    assert [x.why for x in found.left_out] == [
        "a sum carried from or to another page, not a holding"
    ]  # fmt: skip
    # Nothing is missing by it, so the import is not called a part.
    assert found.left_out[0].why in NORMAL


def test_a_company_whose_name_has_such_a_word_stays_a_holding():
    found = _read([HEAD, ["Forward Mills", 1, 100], ["Carried Goods", 2, 200]])
    assert sum(h.value for h in found.holdings) == 300


# A cell that names its money, under a line that names a scale


@pytest.mark.parametrize("cell", ["INR 5000", "Rs 5000", "₹5,000", "5000 INR", "$5000"])
@pytest.mark.parametrize("again", [True, False])
def test_an_amount_with_its_money_under_a_line_of_lakhs_is_left_empty(cell, again):
    head = [HEAD] if again else []
    found = _read([["Amount in Rs lakhs"], HEAD, ["ALPHA", 10, 2], *head, ["BETA", 5, cell]])
    assert [h.value for h in found.holdings] == [200_000, None]
    assert [(x.text, "scale" in x.why) for x in found.unread] == [(cell, True)]


def test_an_amount_that_names_its_own_scale_is_read():
    found = _read([["Amount in Rs lakhs"], HEAD, ["ALPHA", 10, "Rs 2 lakh"]])
    assert [h.value for h in found.holdings] == [200_000]


def test_money_in_a_cell_under_a_column_of_lakhs_is_left_empty_too():
    found = _read([["Symbol", "Quantity", "Current Value (Rs lakhs)"], ["ALPHA", 10, "INR 5000"]])
    assert [h.value for h in found.holdings] == [None]


# A row number names nothing


def test_a_row_number_before_a_holding_makes_it_no_total():
    head = ["Sr No", "Symbol", "Quantity", "Current Value"]
    rows = [[1, "ALPHA", 1, 100], [2, "BETA", 2, 200], [3, "GAMMA", 3, 300]]
    found = _read([head, *rows])
    assert sum(h.value for h in found.holdings) == 600 and not found.totals


@pytest.mark.parametrize("label", ["Total", "Grand Total"])
def test_a_total_after_a_row_number_is_still_a_total(label):
    head = ["Sr No", "Symbol", "Quantity", "Current Value"]
    rows = [[1, "ALPHA", 1, 100], [2, "BETA", 2, 200], [3, label, 3, 300], ["", "", 3, 300]]
    found = _read([head, *rows])
    assert sum(h.value for h in found.holdings) == 300


def test_a_word_of_a_total_in_another_column_makes_no_total():
    head = ["Segment", "Symbol", "Quantity", "Current Value"]
    rows = [["Equity", "ALPHA", 1, 100], ["Equity", "BETA", 2, 200], ["Equity", "GAMMA", 3, 300]]
    assert sum(h.value for h in _read([head, *rows]).holdings) == 600


# A total that names itself in one column and says more in another


WIDE = ["Symbol", "Name", "Quantity", "Current Value"]
TWO = [["ALPHA", "Alpha Works", 1, 100], ["BETA", "Beta Mills", 2, 200]]


@pytest.mark.parametrize("symbol, name", [
    ("Total", "All Securities"), ("TOTAL:", "All scrips (INR)"), ("Grand Total", "Whole portfolio"),
    ("", "Total (Rs.)"), ("Total", "3 holdings"), ("All Securities", "Total"), ("**Total**", ""),
    ("Total", "Everything you own"),
])  # fmt: skip
def test_a_total_is_known_by_all_the_words_of_its_row(symbol, name):
    found = _read([WIDE, *TWO, [symbol, name, 3, 300]])
    assert sum(h.value for h in found.holdings) == 300
    assert found.totals and found.reconciled


@pytest.mark.parametrize("label", [
    ("Carried", "Forward"), ("C/F", "All Securities"), ("", "Carried Forward (INR)"),
])  # fmt: skip
def test_a_carried_sum_may_stand_in_two_columns(label):
    assert sum(h.value for h in _read([WIDE, *TWO, [*label, 3, 300]]).holdings) == 300


@pytest.mark.parametrize("symbol, name", [
    ("TOTAL", "Total Transport Systems Ltd"), ("CF", "Carried Goods"),
    ("SUMMIT", "Summit Securities"),
])  # fmt: skip
def test_a_company_with_such_a_name_stays_a_holding(symbol, name):
    assert sum(h.value for h in _read([WIDE, *TWO, [symbol, name, 5, 700]]).holdings) == 1000


# A column that names the money of each row


@pytest.mark.parametrize("column", ["Currency", "Price Currency", "CCY", "Currency of value"])
@pytest.mark.parametrize("again", [True, False])
def test_money_named_in_its_own_column_under_a_line_of_lakhs(column, again):
    head = [*HEAD, column]
    rows = [["Amount in Rs lakhs"], head, ["ALPHA", 10, "Rs 2 lakh", "INR"]]
    found = _read([*rows, *([head] if again else []), ["BETA", 5, 5000, "INR"]])
    assert [h.value for h in found.holdings] == [200_000, None]
    assert [(x.text, "scale" in x.why) for x in found.unread] == [("5000", True)]


def test_a_column_that_names_its_own_scale_is_read_beside_a_column_of_money():
    head = ["Symbol", "Quantity", "Current Value (Rs lakhs)", "Currency"]
    assert [h.value for h in _read([head, ["ALPHA", 10, 2, "INR"]]).holdings] == [200_000]


def test_an_amount_in_dollars_by_any_column_is_not_in_rupees():
    head = [*HEAD, "Price Currency", "Curr. Price", "Cur. Rate"]
    found = _read([head, ["ALPHA", 1, 100, "USD", "", ""], ["BETA", 1, 100, "INR", "", ""]])
    assert [h.currency for h in found.holdings] == ["USD", "INR"]


def test_two_columns_of_money_that_differ_give_no_holding():
    head = [*HEAD, "Price Currency", "Settlement Currency"]
    found = _read([head, ["ALPHA", 1, 100, "USD", "INR"], ["BETA", 1, 100, "INR", "INR"]])
    assert [h.symbol for h in found.holdings] == ["BETA"] and "currency" in found.left_out[0].why


# Numbers of accounts in the text and the tables of a file


@pytest.mark.parametrize("number", [
    "AB12 - CD34", "AB12 / CD34", "AB१२३४५६", "1234 - 5678", "AB12 \u2013 CD34", "१२३४५६७८",
])  # fmt: skip
def test_a_number_of_an_account_in_a_text_or_a_table_is_cut_short(number):
    text = private.hide(f"Your account no. {number} was opened.")
    assert number[:4] not in text and "was opened" in text
    table = private.hide_table([["Name", "Account No", "City"], ["Asha", number, "Pune"]])
    assert number[:4] not in str(table) and "Pune" in str(table)


@pytest.mark.parametrize("text", [
    "१२३४ शेयर", "Account 2 - 3 of 5", "account for 2024 - 2025 is closed",
    "Revenue 1200 - 1300 crore", "Account 2024 - 2025",
])  # fmt: skip
def test_other_figures_in_a_text_stay_as_they_are_written(text):
    assert private.hide(text) == text


def test_a_remark_of_an_old_bonus_makes_no_event_of_a_holding():
    found = _read([[*HEAD, "Remarks"], ["ALPHA", 1, 100, "Bonus 1:1"], ["BETA", 1, 100, "Sold 10"]])
    assert len(found.holdings) == 2


@pytest.mark.parametrize("column", ["Amount Currency", "Rate Currency", "Gain Currency"])
def test_a_column_of_money_is_known_by_what_it_holds(column):
    found = _read([[*HEAD, column, "Currency Rate"], ["ALPHA", 1, 100, "USD", "83.2"]])
    assert [h.currency for h in found.holdings] == ["USD"]


@pytest.mark.parametrize("number", [
    "AB12-CD34", "AB12 CD34", "AB12, CD34", "AB12 (CD34)", "AB12.CD34", "AB12_CD34", "AB12 | CD34",
    "2ABC3456",
])  # fmt: skip
def test_the_pieces_of_a_number_in_a_running_text_are_cut_short(number):
    assert number[:4] not in private.hide(f"Your account no. {number} was opened.")

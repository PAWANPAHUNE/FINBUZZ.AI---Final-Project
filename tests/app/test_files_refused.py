"""Statements that used to be read wrongly. What a file does not settle is left out and said."""

from __future__ import annotations

import io
from decimal import Decimal

import openpyxl
import pytest

from finbuzz import sandbox
from finbuzz.files import holdings, reader
from finbuzz.services.files import _state

from . import file_samples as make
from .statements import A, B

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
D = Decimal


def _read(rows: list[list]) -> holdings.Import:
    return holdings.read(reader.read(make.csv(rows)))


def _state_of(found: holdings.Import) -> str:
    return _state(found, 0)[0]


def _held(found: holdings.Import) -> list[tuple]:
    return [(h.name or h.symbol, h.quantity) for h in found.holdings]


# Cells that cover more than one row or column


ROWSPAN = """<html><table>
<tr><th>Name</th><th>Account</th><th>Quantity</th><th>Value</th></tr>
<tr><td rowspan=2>Aaa</td><td>X</td><td>5</td><td>50</td></tr>
<tr><td>Y</td><td>7</td><td>70</td></tr>
<tr><td>Bbb</td><td>X</td><td rowspan="2">9</td><td>90</td></tr>
<tr><td>Ccc</td><td>X</td><td>30</td></tr></table></html>"""


def test_a_cell_over_two_rows_of_a_web_page_keeps_the_columns_in_place():
    found = holdings.read(reader.read(ROWSPAN.encode()))
    assert [(h.name, h.quantity, h.value) for h in found.holdings] == [
        ("Aaa", 5, 50), ("Aaa", 7, 70), ("Bbb", 9, 90),
    ]  # fmt: skip
    # Nine shares for two rows: nobody may say that both rows have nine.
    assert [x.why for x in found.left_out] == ["the row has no quantity"]


def _book(rows: list[list], change) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    change(book.active)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_merged_cells_of_a_workbook():
    rows = [["Name", "Account", "Quantity", "Value"], ["Aaa", "X", 5, 50], [None, "Y", 7, 70]]
    found = holdings.read(reader.read(_book(rows, lambda s: s.merge_cells("A2:A3"))))
    assert [(h.name, h.quantity, h.value) for h in found.holdings] == [
        ("Aaa", 5, 50), ("Aaa", 7, 70),
    ]  # fmt: skip


def test_a_merged_quantity_is_not_given_to_two_rows():
    rows = [["Name", "Quantity"], ["Aaa", 5], ["Bbb", None]]
    found = holdings.read(reader.read(_book(rows, lambda s: s.merge_cells("B2:B3"))))
    assert _held(found) == [("Aaa", 5)] and _state_of(found) == "partial"


def _hide_row(sheet):
    sheet.row_dimensions[3].hidden = True


def _hide_column(sheet):
    sheet.column_dimensions["C"].hidden = True


@pytest.mark.parametrize("hide", [_hide_row, _hide_column])
def test_hidden_rows_and_columns_are_said(hide):
    rows = [["Symbol", "Quantity", "Average Price"], ["AAA", 10, 100], ["SOLD", 500, 100]]
    found = holdings.read(reader.read(_book(rows, hide)))
    assert any("hidden" in n for n in found.notes)
    assert _state(found, 0) == ("partial", "hidden_cells")


# Currency and scale


def test_dollar_columns_are_dollars():
    found = _read([["Name", "Quantity", "Avg Price ($)", "Value ($)"], ["Acme", 10, 150, 1700]])
    held = found.holdings[0]
    assert (held.average_cost, held.value, held.currency) == (150, 1700, "USD")


def test_dollar_cells_are_dollars():
    found = _read([["Name", "Quantity", "Average Price", "Value"], ["Acme", 10, "$150", "$1,700"]])
    assert (found.holdings[0].average_cost, found.holdings[0].currency) == (150, "USD")


def test_two_currencies_in_one_row_are_refused():
    found = _read([["Name", "Quantity", "Avg Price ($)", "Value (Rs)"], ["Acme", 10, 150, 1700]])
    assert not found.holdings and "more than one currency" in found.left_out[0].why


@pytest.mark.parametrize("rows", [
    [["Name", "Quantity", "Value (Rs in lakh)"], ["Zed", 100, "2.50"]],
    [["Name", "Quantity", "Value"], ["Zed", 100, "2.5 lakh"]],
    [["Holdings (Rs in lakh)"], ["Name", "Quantity", "Value"], ["Zed", 100, "2.50"]],
    [["Name", "Quantity", "Value (₹ Lacs)"], ["Zed", 100, "2.50"]],
    [["Name", "Quantity", "Value in Rs. '000"], ["Zed", 100, "250"]],
])  # fmt: skip
def test_lakhs_become_rupees(rows):
    held = _read(rows).holdings[0]
    assert (held.value, held.currency) == (D(250_000), "INR")


def test_a_scale_above_the_table_reaches_a_price_only_when_the_figures_agree():
    names = ["Name", "Quantity", "Average Price", "Invested Value"]
    head = [["As on 31-03-2026 (Rs in lakh)"], names]
    scaled = _read([*head, ["Zed", 10000, "0.002", "20.00"]]).holdings[0]
    plain = _read([*head, ["Zed", 10000, "200", "20.00"]]).holdings[0]
    assert (scaled.average_cost, scaled.invested) == (200, 2_000_000)
    assert (plain.average_cost, plain.invested) == (200, 2_000_000)
    alone = _read([["(Rs in lakh)"], ["Name", "Quantity", "Average Price"], ["Zed", 100, "2.00"]])
    assert alone.holdings[0].average_cost is None and _state_of(alone) == "partial"


@pytest.mark.parametrize("cost", ["1.234,50", "100*", "abc", "9" * 40])
def test_a_cell_that_cannot_be_read_is_listed(cost):
    found = _read([["Symbol", "Quantity", "Average Price"], ["AAA", 10, cost], ["BBB", 5, "-"]])
    assert [h.average_cost for h in found.holdings] == [None, None]
    assert [(x.why, x.where) for x in found.unread] == [
        ("this cell could not be read, so its figure is empty", "page 1, row 2, column 3")
    ]
    assert _state(found, 0) == ("partial", "cells_not_read")


def test_a_file_that_names_no_currency_and_no_indian_security_says_so():
    found = _read([["Symbol", "Quantity", "Average Price"], ["AAPL", 10, 150]])
    assert found.holdings[0].currency == "" and _state(found, 0) == ("partial", "currency_unknown")
    head = [["Holdings as on 31-03-2026"], ["Symbol", "ISIN", "Quantity", "Average Price"]]
    indian = _read([*head, ["TESTA", A, 10, 150]])
    assert indian.holdings[0].currency == "INR" and _state_of(indian) == "ok"


def test_two_columns_with_one_name_are_not_used():
    found = _read([["Name", "Quantity", "Value (Rs)", "Value (Rs)"], ["AAA", 2, 100, 999]])
    assert found.holdings[0].value is None and any("same name" in n for n in found.notes)
    assert _state_of(found) == "partial"


# Totals


@pytest.mark.parametrize("label", [
    "Total", "Grand Total", "Portfolio Total", "Net Total", "Overall Total", "Sub-Total",
    "Total Value", "TOTAL:", "Total (Rs)", "Summary", "Totals", "Equity Total", "Total Holdings",
])  # fmt: skip
def test_a_total_row_is_no_holding(label):
    found = _read([
        ["Name", "ISIN", "Quantity", "Value"], ["Aaa", A, 10, 100], ["Bbb", B, 20, 200],
        [label, "", 30, 300],
    ])  # fmt: skip
    assert _held(found) == [("Aaa", 10), ("Bbb", 20)]
    assert found.reconciled and {t.of for t in found.totals} == {"value", "quantity"}


@pytest.mark.parametrize("isin", ["", A])
@pytest.mark.parametrize("first", [True, False])
def test_a_company_whose_name_starts_with_total_stays(isin, first):
    rows = [["Total Transport Systems", isin, 10, 500], ["Aaa", B, 1, 5]]
    found = _read([["Name", "ISIN", "Quantity", "Value (Rs)"], *(rows if first else rows[::-1])])
    assert ("Total Transport Systems", 10) in _held(found) and len(found.holdings) == 2


def test_a_wrong_total_of_the_quantities_is_seen():
    found = _read([["Name", "Quantity"], ["Aaa", 10], ["Bbb", 20], ["Total", 999]])
    assert [(t.of, t.stated, t.counted) for t in found.totals] == [("quantity", 999, 30)]
    assert _state(found, 0) == ("partial", "total_differs")


# Rows that are no holdings


def test_corporate_actions_are_no_holdings():
    found = _read([
        ["Symbol", "Action", "Quantity", "Ex Date"], ["AAA", "Split", 90, "03-04-2025"],
        ["AAA", "Bonus", 100, "03-04-2025"],
    ])  # fmt: skip
    assert not found.holdings and not found.trades and found.left_out


@pytest.mark.parametrize("event", ["Split", "BONUS", "Rights issue", "Demerger", "Sold", "Buyback"])
def test_an_event_row_between_holdings_is_left_out(event):
    found = _read([
        ["Symbol", "Quantity", "Average Price", "Remarks"], ["AAA", 10, 1000, "Holding"],
        ["AAA", 90, 0, event],
    ])  # fmt: skip
    assert _held(found) == [("AAA", 10)] and "event" in found.left_out[0].why


def test_realised_gains_are_no_holdings():
    found = _read([
        ["Symbol", "Quantity", "Buy Value", "Sell Value", "Realized P&L"],
        ["AAA", 10, 1000, 1200, 200],
    ])  # fmt: skip
    assert not found.holdings and found.left_out


# Shares on their way, pledged or lent


def _t1(*rows: list) -> holdings.Import:
    return _read([["Symbol", "ISIN", "Quantity", "T1 Quantity", "Average Price", "Invested Value"],
                  *rows])  # fmt: skip


def test_shares_on_their_way_are_not_dropped():
    found = _t1(["AAA", A, 0, 50, 100, 5000], ["BBB", B, 3, 0, 10, 30])
    assert _held(found) == [("AAA", 50), ("BBB", 3)] and any("T1" in n for n in found.notes)


def test_the_invested_value_says_whether_t1_is_part_of_the_quantity():
    assert _held(_t1(["AAA", A, 10, 5, 100, 1500])) == [("AAA", 15)]
    assert _held(_t1(["AAA", A, 10, 5, 100, 1000])) == [("AAA", 10)]
    unclear = _t1(["AAA", A, 10, 5, 100, ""])
    assert not unclear.holdings and "T1" in unclear.left_out[0].why


@pytest.mark.parametrize("column", ["Pledged Quantity", "Quantity Lent", "Locked Units"])
def test_a_quantity_of_zero_with_shares_elsewhere_is_never_dropped_in_silence(column):
    found = _read([["Symbol", "Quantity", column, "Average Price (Rs)"], ["AAA", 0, 500, 100],
                   ["BBB", 3, 0, 10]])  # fmt: skip
    assert ("AAA", 500) in _held(found) or _state_of(found) == "partial"
    assert ("AAA", 500) in _held(found) or "zero" in found.left_out[0].why


# Trades


TRADE = ["Trade Date", "Symbol", "Side", "Quantity", "Price (Rs)"]


def _days(*days: str) -> holdings.Import:
    return _read([TRADE, *([d, "AAA", "BUY", 1, 100] for d in days)])


def test_the_order_of_day_and_month_is_found_for_the_whole_column():
    found = _days("03/04/2025", "12/25/2025")
    assert [str(t.at.date()) for t in found.trades] == ["2025-03-04", "2025-12-25"]
    assert any("month first" in n for n in found.notes)


def test_a_column_that_does_not_settle_the_order_says_which_was_used():
    found = _days("03/04/2025", "05/06/2025")
    assert [str(t.at.date()) for t in found.trades] == ["2025-04-03", "2025-06-05"]
    assert any("day first" in n for n in found.notes)
    assert _state(found, 0) == ("partial", "date_order")
    settled = _days("03/04/2025", "25/12/2025")
    assert _state_of(settled) == "ok" and str(settled.trades[0].at.date()) == "2025-04-03"


def test_a_column_with_both_orders_is_refused():
    found = _days("25/12/2025", "12/25/2025")
    assert not found.trades and len(found.left_out) == 2


def test_quantity_times_price_must_be_the_amount():
    def row(name: str, amount: str) -> list:
        return ["03-Apr-2025", name, "BUY", 10, 100, amount]

    found = _read([[*TRADE, "Amount (Rs)"], row("AAA", "10,000"), row("BBB", "1,001")])
    assert [t.symbol for t in found.trades] == ["BBB"]
    assert "quantity times price" in found.left_out[0].why


def test_a_day_of_the_holdings_in_the_american_order_is_read_when_it_has_one_reading():
    found = _read([["Holdings as on 03/31/2026"], ["Symbol", "Quantity"], ["AAA", 1]])
    assert str(found.holdings[0].as_of) == "2026-03-31"


# Other hostile or unusual files


def test_long_lines_of_a_text_statement_are_read_at_once():
    text = f"Holding Statement\nas on{' ' * 20_000}\n{A} TEST A {'1' * 200} x\n{A} TEST A 10 5 50\n"
    found = holdings.read(reader.read(text.encode()))
    assert _held(found) == [("TEST A", 10)]


def test_a_text_statement_in_lakhs_is_refused():
    text = f"Holding Statement (Rs in lakh)\n{A} TEST A 10 5 50\n"
    found = holdings.read(reader.read(text.encode()))
    assert not found.holdings and "currency or scale" in found.left_out[0].why

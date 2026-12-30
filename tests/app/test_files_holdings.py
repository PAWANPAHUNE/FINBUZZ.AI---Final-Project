"""Made-up statements in the public shapes of Indian brokers, read cell by cell.

No layout has been tried on a real person's statement.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from finbuzz import sandbox
from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data.asking import Reply, as_gap
from finbuzz.data.contracts import DataGap, Instrument
from finbuzz.files import holdings, layouts, match, reader

from . import file_samples as make
from .statements import PASSWORDS, SAMPLES, A, B, F, G, Sample

WRONG = B[:-1] + str((int(B[-1]) + 1) % 10)
pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


def _read(content: bytes, password: str = "") -> holdings.Import:
    return holdings.read(reader.read(content, password))


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s.layout)
def test_every_layout_gives_exactly_its_rows(sample: Sample):
    found = _read(sample.content, PASSWORDS.get(sample.layout, ""))
    assert sample.layout in found.layouts
    got = [(h.isin, h.symbol, h.name, h.quantity, h.average_cost) for h in found.holdings]
    assert got == sample.holdings
    trades = [
        (t.side, t.isin or t.symbol or t.name, t.quantity, t.price, t.at.isoformat())
        for t in found.trades
    ]
    assert trades == sample.trades
    assert len(found.left_out) == sample.left_out, found.left_out
    assert len(found.totals) == sample.totals and found.reconciled
    if sample.as_of:
        assert {h.as_of for h in found.holdings} == {date.fromisoformat(sample.as_of)}
    if sample.account:
        assert {h.account for h in found.holdings} == {sample.account}


def test_every_named_layout_has_a_sample():
    names = {s.layout for s in SAMPLES}
    # The statements below hold two tables of different layouts.
    names |= {"CDSL mutual fund units", "NSDL mutual fund folios"}
    assert {x.name for x in layouts.LAYOUTS} - names == set()


def test_each_demat_row_keeps_its_own_account():
    found = _read(next(s for s in SAMPLES if s.layout == "CDSL demat statement").content)
    assert [h.account for h in found.holdings] == ["1200990000001234"] * 2 + ["91012345"]


def test_the_cell_of_every_quantity_can_be_looked_up():
    found = _read(next(s for s in SAMPLES if s.layout == "Angel One holdings").content)
    assert found.holdings[1].source.where == "page 2, Equity, row 6, column 5"
    assert found.holdings[1].source.text == "7"


def test_a_wrong_total_is_shown_with_both_figures():
    content = make.csv([
        ["Stock Name", "ISIN", "Quantity", "Invested Value", "Current Value"],
        ["TEST A", A, 10, 1000, 1200], ["TEST B", B, 3, 150, 120], ["Total", "", "", 1150, 1420],
    ])  # fmt: skip
    found = _read(content)
    assert not found.reconciled
    assert [(t.of, t.stated, t.counted, t.agrees) for t in found.totals] == [
        ("value", 1420, 1320, False), ("invested", 1150, 1150, True),
    ]  # fmt: skip


def test_rows_that_do_not_fit_are_listed_with_the_reason():
    content = make.csv([
        ["Stock Name", "ISIN", "Quantity", "Average Price", "Invested Value"],
        ["TEST A", A, "ten", 100, 1000], ["TEST B", WRONG, 3, 50, 150],
        ["TEST C", "", 5, 10, 90], ["TEST D", "", 0, 10, 0], ["", "", 5, 10, 50],
        ["Prices are of the last day.", "", "", "", ""],
    ])  # fmt: skip
    found = _read(content)
    assert found.holdings == []
    assert [x.why for x in found.left_out] == [
        "the quantity could not be read", "the ISIN has a wrong check digit",
        "quantity times average price is not the invested value in the file",
        "the quantity is zero", "the row names no security", "the row has no quantity",
    ]  # fmt: skip
    assert found.left_out[0].where == "page 1, row 2, column 1"


def test_a_file_without_known_columns_says_so():
    found = _read(make.csv([["City", "Rain"], ["Pune", 12], ["Mumbai", 40]]))
    assert not found.holdings and "no known columns" in found.left_out[0].why


def test_a_table_goes_on_on_the_next_page():
    header = ["ISIN", "Security", "Current Bal", "Free Bal", "Market Price", "Value"]
    found = _read(make.pdf([
        [[header, [A, "TEST A", 10, 10, 120, 1200]]], [[[B, "TEST B", 3, 3, 40, 120]]],
    ]))  # fmt: skip
    assert [(h.isin, h.source.page) for h in found.holdings] == [(A, 1), (B, 2)]


def test_an_opening_balance_that_does_not_lead_to_the_closing_one_is_seen():
    sample = next(s for s in SAMPLES if s.layout.endswith("with transactions"))
    text = reader.read(sample.content, "Made-up-9").page_text(1)
    good = _read(text.encode())
    assert good.reconciled and len(good.trades) == 2
    assert not _read(text.replace("999.95 20.000", "999.95 21.000").encode()).reconciled


@pytest.mark.parametrize(("isin", "name", "kind"), [
    (A, "TEST A LTD", "equity"), ("INE900A07012", "TEST 9% NCD", "bond"),
    ("INF204KB14I2", "MADE UP NIFTY BEES", "etf"), ("INF900F01AA1", "X", "mutual_fund"),
    ("IN0020230101", "2.50% GOLD BOND 2031", "gold_bond"),
    ("IN0020230101", "GOI", "government_bond"),
    ("INE900R25011", "MADE UP REIT", "trust"), ("", "TESTA", "other"),
])  # fmt: skip
def test_asset_class(isin, name, kind):
    assert holdings.asset_class(isin, name) == kind


# Finding the security


def _known(symbol: str, name: str, isin: str) -> Instrument:
    source = SourceRef(
        provider="synthetic", dataset="made up", retrieved_at=datetime(2026, 4, 1, tzinfo=UTC),
        licence_id="none", rights=Rights(),
    )  # fmt: skip
    return Instrument(symbol=symbol, market="IN", kind="share", name=name, isin=isin, source=source)


KNOWN = [
    _known("TESTA", "Test Alpha Industries Limited", A),
    _known("TESTB", "Test Beta Limited", B),
    _known("FUND1", "Made Up Fund Series 1", "X1"),
    _known("FUND2", "Made Up Fund Series 2", "X2"),
    _known("MUBANK", "Made Up Bank Limited", "X3"),
    _known("MUFIN", "Made Up Finance Limited", "X4"),
]  # fmt: skip


@pytest.mark.parametrize(("isin", "symbol", "name", "by", "found"), [
    (A, "", "", "isin", "TESTA"), ("", "testb", "", "symbol", "TESTB"),
    ("", "", "TEST ALPHA INDS LTD", "name", "TESTA"),
    ("", "", "Test Alpa Industries", "name", "TESTA"),
    ("", "", "Made Up Fund Series 2", "name", "FUND2"), ("", "", "Made Up Bank", "name", "MUBANK"),
    ("", "", "Made Up Fund Series 3", "none", ""), ("", "", "Made Up Insurance", "none", ""),
    (B, "TESTA", "", "isin", "TESTB"), ("INE900Z01019", "TESTA", "", "none", ""),
    ("INE900Z01019", "", "Test Beta Ltd", "none", ""), ("", "", "Gamma", "none", ""),
])  # fmt: skip
def test_match_by_isin_then_symbol_then_name(isin, symbol, name, by, found):
    got = match.match(lambda _: KNOWN, isin, symbol, name)
    assert (got.by, got.symbol) == (by, found)
    assert bool(got.why) == (by == "none")


def test_without_a_list_of_securities_the_reason_is_said():
    def none(_):
        raise DataGap("no_source", "nothing yet")

    assert "no list of securities" in match.match(none, A).why


@pytest.mark.parametrize(
    ("said", "why"),
    [("nothing found", "no security with this ISIN"),
     (Reply(False, "timeout", "it did not answer"), "could not be asked just now"),
     (Reply(False, "not_found", "nothing"), "no security with this ISIN")],
)  # fmt: skip
def test_what_the_search_could_not_say_has_its_own_reason(said, why):
    """The data part raises for all of them. "There is no list" sent a person to a wrong place."""

    def none(_):
        raise as_gap("nothing is called XYZ", {"yahoo": said})

    assert why in match.match(none, A, "XYZ", "XYZ Ltd").why


def test_groww_value_is_the_price_of_the_whole_trade():
    trade = _read(next(s for s in SAMPLES if s.layout == "Groww order history").content).trades[0]
    assert (trade.price, trade.amount) == (Decimal(1500), Decimal(15000))


def test_two_tables_of_different_widths_in_one_file_are_both_read():
    found = _read(make.csv([
        ["Equity"], ["Symbol", "Qty", "Avg Price"], ["TESTA", 5, 10], [], ["Mutual funds"],
        ["Scheme Name", "Units", "NAV", "Current Value"], ["Made Up Fund", "10.5", 20, 210],
    ]))  # fmt: skip
    assert [(h.symbol or h.name, h.quantity) for h in found.holdings] == [
        ("TESTA", 5), ("Made Up Fund", Decimal("10.5")),
    ]  # fmt: skip


def test_a_web_page_that_a_broker_calls_xls_is_read():
    row = f"<tr><td>M&amp;M LTD</td><td>{A}</td><td>1,000</td><td>12,000.00</td></tr>"
    head = "<tr><th>Scrip Name</th><th>ISIN</th><th>Qty</th><th>Market Value</th></tr>"
    total = "<tr><td>Total</td><td></td><td></td><td>12,000.00</td></tr>"
    found = _read(f"<html><table>{head}{row}{total}</table></html>".encode())
    assert [(h.name, h.quantity) for h in found.holdings] == [("M&M LTD", 1000)]
    assert len(found.totals) == 1 and found.reconciled


FUNDS = f"""CAMS Consolidated Account Statement
Folio No: 1 / 2
X1-First Fund - Growth - ISIN: {F} Registrar : CAMS
Opening Unit Balance: 5.000
Closing Unit Balance: 5.000 NAV on 31-Mar-2026: INR 12.0 Total Cost Value: 50.00
"""


@pytest.mark.parametrize("header", [
    f"X2-Second Made Up\nFund - Growth - ISIN:\n{G} Registrar : CAMS",
    f"X2-Second Made Up Fund - Growth -\nISIN: {G} Registrar : CAMS",
])  # fmt: skip
def test_a_fund_name_over_several_lines_is_whole(header):
    text = f"{FUNDS}{header}\nOpening Unit Balance: 9.000\nClosing Unit Balance: 9.000"
    found = _read(text.encode())
    assert [(h.isin, h.name, h.quantity) for h in found.holdings] == [
        (F, "First Fund - Growth", 5), (G, "Second Made Up Fund - Growth", 9),
    ]  # fmt: skip


def test_units_never_go_to_the_fund_before():
    text = (
        f"{FUNDS}Another fund whose header is not understood\nOpening Unit Balance: 9.000\n"
        "05-Apr-2025 Purchase 100.00 10.000 10.00 19.000\nClosing Unit Balance: 19.000"
    )
    found = _read(text.encode())
    assert [(h.isin, h.quantity) for h in found.holdings] == [(F, 5)] and not found.trades
    assert [x.why for x in found.left_out] == ["the fund of this line is not known"] * 2


@pytest.mark.parametrize("same_page", [True, False])
def test_an_unknown_table_is_not_read_with_the_columns_before(same_page):
    held = [["ISIN", "Security", "Current Bal", "Value"], [A, "TEST A", 10, 1200]]
    other = [["Bond", "Coupon", 9, 500], ["Second bond", "Coupon", 8, 600]]
    pages = [[held, "Something else", other]] if same_page else [[held], [other]]
    found = _read(make.pdf(pages))
    assert [h.isin for h in found.holdings] == [A]
    assert "no known columns" in found.left_out[0].why


def test_a_holding_on_a_second_sheet_is_not_counted_twice():
    head = ["Symbol", "ISIN", "Quantity", "Average Price", "Current Value"]
    first, second = ["TESTA", A, 10, 100, 1200], ["TESTB", B, 3, 50, 120]
    found = _read(make.xlsx({
        "Equity": [head, first, ["Total", "", "", "", 1200]],
        "Combined": [head, first, second, ["Total", "", "", "", 1320]],
    }))  # fmt: skip
    assert [h.isin for h in found.holdings] == [A, B]
    assert [x.why for x in found.left_out] == ["the same holding is on another sheet"]
    assert found.reconciled and len(found.totals) == 2

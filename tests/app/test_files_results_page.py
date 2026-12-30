"""The results page of the exchange, in the shape of the real one, with made-up figures."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from finbuzz import sandbox
from finbuzz.files import issuer, reader, sections

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")


def _rows(rows: list[list[str]]) -> str:
    return "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)


def page(basis: str = "Consolidated", quarter: str = "Third quarter", audited: str = "Unaudited",
         start: str = "01-04-2025", end: str = "31-03-2026", first: str = "01-10-2025",
         last: str = "31-12-2025", unit: str = "Lakhs") -> bytes:  # fmt: skip
    about = [
        ["Scrip Code", "599999"], ["NSE Symbol", "MADEUP"], ["ISIN", "INE900A01013"],
        ["Name of company", "MADE UP TOYS LIMITED"],
        ["Date of start of financial year", start], ["Date of end of financial year", end],
        ["Date of board meeting when results were approved", "28-01-2026"],
        ["Level of rounding used in financial results", unit], ["Reporting Type", "Quarterly"],
        ["Reporting Quarter", quarter],
        ["Nature of report standalone or consolidated", basis],
        ["Whether results are audited or unaudited for the quarter ended", audited],
    ]  # fmt: skip
    results = [
        ["Particulars", "", "3 months ended (dd-mm-yyyy)", "Year to date (dd-mm-yyyy)"],
        ["A", "Date of start of reporting period", first, start],
        ["B", "Date of end of reporting period", last, last],
        ["C", "Whether results are audited or unaudited", audited, audited],
        ["1", "Income", "", ""],
        ["", "Revenue from operations", "12,34,500.00", "36,00,000.00"],
        ["", "Total income", "12,40,000.00", "36,20,000.00"],
        ["7", "Total profit (loss) for period", "(1,500.00)", "90,000.00"],
        ["23", "Basic earnings (loss) per share", "-0.15", "9.00"],
    ]
    segments = [
        ["Particulars", "", "3 months ended (dd-mm-yyyy)", "Year to date (dd-mm-yyyy)"],
        ["Date of start of reporting period", "", first, start],
        ["Date of end of reporting period", "", last, last],
        ["1", "Segment Revenue (Income)", "", ""],
        ["", "(net sale from each segment)", "", ""],
        ["1", "Puzzles", "9,00,000.00", "26,00,000.00"],
        ["2", "Segment Result", "", ""],
        ["1", "Puzzles", "40,000.00", "1,10,000.00"],
    ]
    return (
        "<html><body><h3>Integrated Filing</h3><h4>General information about company</h4>"
        f"<table>{_rows(about)}</table><h4>Financial Results Ind-AS</h4><p>Amount in ({unit})</p>"
        f"<table>{_rows(results)}</table><h4>Format for Reporting Segment wise Revenue</h4>"
        f"<p>Amount in ({unit})</p><table>{_rows(segments)}</table></body></html>"
    ).encode()


def _figure(document, label: str, period: str) -> Decimal:
    return next(f.value for f in document.filed.figures if (f.label, f.period) == (label, period))


def test_the_page_says_company_period_basis_and_unit():
    filed = reader.read(page()).filed
    assert (filed.company, filed.symbol) == ("Made Up Toys Limited", "MADEUP")
    assert (filed.period, filed.basis, filed.audited) == ("Q3 FY2026", "consolidated", False)
    assert (filed.unit, filed.approved_on) == ("lakh", date(2026, 1, 28))


def test_each_figure_has_its_label_its_period_and_whole_rupees():
    document = reader.read(page())
    # 12,34,500 lakh are 1,23,45,00,00,000 rupees: 12,34,500 x 1,00,000.
    assert _figure(document, "Revenue from operations", "Q3 FY2026") == 123_450_000_000
    assert _figure(document, "Total profit (loss) for period", "Q3 FY2026") == -150_000_000
    assert _figure(document, "Total income", "9M FY2026") == 362_000_000_000
    assert _figure(document, "Basic earnings (loss) per share", "9M FY2026") == Decimal("9.00")


def test_a_segment_carries_the_name_of_its_group():
    document = reader.read(page(unit="Crores"))
    assert _figure(document, "Segment Revenue (Income): Puzzles", "Q3 FY2026") == 9 * 10**12
    assert _figure(document, "Segment Result: Puzzles", "9M FY2026") == 110_000 * 10**7


def test_a_year_that_ends_in_december():
    given = page(start="01-01-2025", end="31-12-2025", first="01-10-2025", last="31-12-2025",
                 quarter="Fourth quarter", audited="Audited", basis="Standalone")  # fmt: skip
    document = reader.read(given)
    assert (document.filed.period, document.filed.audited) == ("Q4 FY2025", True)
    assert {f.period for f in document.filed.figures} == {"Q4 FY2025", "FY2025"}


def test_the_pieces_name_statement_unit_and_periods():
    document = reader.read(page())
    pieces = sections.split(document, document.filed.company, document.filed.period)
    found = next(p for p in pieces if "Revenue from operations" in p.text)
    assert found.section == "Financial results, consolidated, not audited"
    assert found.period == "Q3 FY2026, 9M FY2026"
    assert found.text.splitlines()[:3] == [
        "(Rs in lakh)", "Particulars | Q3 FY2026 | 9M FY2026", "Income |  | ",
    ]  # fmt: skip
    assert issuer.find(document) == "Made Up Toys Limited"


def test_another_page_of_the_web_stays_as_it_is():
    document = reader.read(
        b"<html><body><table><tr><td>a</td><td>1</td></tr></table></body></html>"
    )
    assert document.filed is None and document.tables[0].rows == [(1, ["a", "1"])]

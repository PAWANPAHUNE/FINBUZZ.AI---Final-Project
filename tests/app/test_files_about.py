"""Whose document it is, what kind and period, rows of a scan and the rupee letter. All made up."""

from __future__ import annotations

import pytest

from finbuzz.files import covers, issuer, letters_inside, scan_rows
from finbuzz.files.document import Document, Page

COVER = """RED HERRING PROSPECTUS
Dated: February 12, 2026
MADE UP SPINNERS LIMITED
CIN: U17111GJ2013PLC077111
The Equity Shares are proposed to be listed on BSE Limited and
National Stock Exchange of India Limited.
REGISTRAR TO THE ISSUE
Bigshare Services Private Limited"""


def _document(*pages: str) -> Document:
    return Document(kind="pdf", pages=[Page(number=n, text=t) for n, t in enumerate(pages, 1)])


@pytest.mark.parametrize("front", [
    COVER,
    # Without its number, and with the exchange named first.
    "Listed with BSE Limited\nMade Up Spinners Limited\nBook Running Lead Manager: Other Capital "
    "Limited",
])  # fmt: skip
def test_the_company_of_an_offer_document_is_the_issuer(front):
    assert issuer.find(_document(front)) == "Made Up Spinners Limited"


@pytest.mark.parametrize(("front", "kind", "period"), [
    (COVER, "offer document", "2026-02-12"),
    ("Made Up Toys Limited\nAnnual Report 2024-25", "annual report", "FY2025"),
    ("Statement of unaudited financial results for the quarter ended 31 December 2025",
     "results", "Q3 FY2026"),
    ("Transcript of the earnings conference call\nfor the quarter ended December 31, 2025",
     "call transcript", "Q3 FY2026"),
    ("A letter about nothing", "", ""),
])  # fmt: skip
def test_the_first_pages_say_the_kind_and_the_period(front, kind, period):
    document = _document(front)
    assert (covers.kind(document), covers.period(document)) == (kind, period)


def test_the_rows_of_a_scan_keep_their_amounts_under_their_periods():
    text = """NOTE 5 INVENTORIES
Particulars 31 March 2024 31 March 2023
Raw material 1,20,500 98,400
Finished goods 2,10,000 1,75,300
Stores 14,200 -
Total 3,44,700 2,73,700"""
    table = scan_rows.read(text, 7)["tables"][0]
    rows = [row for _, row in table["rows"]]
    assert rows[0] == ["", "31 Mar 2024", "31 Mar 2023"]
    assert rows[1:3] == [["Raw material", "1,20,500", "98,400"],
                         ["Finished goods", "2,10,000", "1,75,300"]]  # fmt: skip


def test_an_amount_missing_in_a_scan_is_not_moved_to_another_period():
    text = """Particulars 31 March 2024 31 March 2023
Raw material 1,20,500 98,400
Stores 14,200
Finished goods 2,10,000 1,75,300
Total 3,44,700 2,73,700"""
    rows = [row for _, row in scan_rows.read(text, 1)["tables"][0]["rows"]]
    assert ["Stores 14,200", "", ""] in rows


def _letters(text: str, font: str, x: float = 0.0) -> list[dict]:
    return [
        {"text": c, "x0": x + 5 * n, "x1": x + 5 * n + 5, "top": 0, "bottom": 10, "size": 10,
         "fontname": font, "non_stroking_color": 0}
        for n, c in enumerate(text)
    ]  # fmt: skip


@pytest.mark.parametrize("sign", ["`", "C", "H"])
def test_the_letter_of_a_rupee_font_is_the_rupee_sign(sign):
    chars = _letters(sign, "ABCDEF+RupeeForadian") + _letters("1,250", "Arial", 5)
    assert [w.text for w in letters_inside.words(chars)] == ["₹1,250"]


def test_the_same_letter_of_an_ordinary_font_stays():
    chars = _letters("C", "Arial") + _letters("1,250", "Arial", 5)
    assert [w.text for w in letters_inside.words(chars)] == ["C1,250"]


def test_a_digit_of_a_rupee_font_stays_a_digit():
    assert [w.text for w in letters_inside.words(_letters("7", "Rupee"))] == ["7"]

"""A figure stands on one line of the PDF: broken in two it would read as another figure."""

from __future__ import annotations

from datetime import UTC, datetime

import pypdfium2
import pytest

from finbuzz.services.reports import content, page, pdf
from finbuzz.services.reports.found import Found, Part
from finbuzz.services.reports.hindi import English, Hindi
from finbuzz.services.reports.words import About
from finbuzz.web.render import _templates

from .test_report_make import needs_font

PLANS = {
    "title": "Side by side",
    "columns": ["Plan", "Goal", "Orders", "Bought and sold", "Charges", "Volatility in a year",
                "Loss on a bad day", "Loss in a fall as in 2020", "Nothing better exists"],
    "units": ["", "", "", "INR", "INR", "%", "INR", "INR", ""],
    "rows": [
        ["Plan", "change as little as possible", 2, "12345.67", "23.33", 14.87, 1534.52,
         41234.56, True],
        ["Alternative 1", "come nearest to your wished shares", 5, "1234567.89", "1234.56", 13.1,
         1498.07, 39876.54, True],
    ],
}  # fmt: skip
"""The table that was found broken: ₹23.3 on one line and 3 on the next."""
MANY = {
    "title": "Cost", "units": ["", *["INR"] * 12, ""],
    "columns": ["Symbol", *(f"Money {n}" for n in range(12)), "Why"],
    "rows": [["HDFCBANK", *(f"{1234567 + n}.89" for n in range(12)), "words " * 30]],
}  # fmt: skip
WORDY = {
    "title": "Your limits", "units": ["", "", "%", "%", ""],
    "columns": ["Limit", "State", "Known part", "Largest possible part", "Why"],
    "rows": [["every single holding: at most 15%", "not verified", 12.34, 45.67,
              "not known for " + "INFY, HDFCBANK, SUNPHARMA and a word" * 6]],
}  # fmt: skip


EMPTY = {"title": "Same business group", "units": ["", "%"], "columns": ["Group", "Share"],
         "rows": []}  # fmt: skip


def _made(*tables: dict) -> tuple[content.Report, About]:
    payload = {"headline": "Made-up figures.", "facts": [], "notes": [], "charts": [],
               "tables": list(tables)}  # fmt: skip
    result = {"payload": payload, "sources": [{"provider": "synthetic"}], "as_of": "2026-12-25"}
    made = content.build(Found(
        {"kind": "service", "title": "Made up", "input": {"given": {}}}, [], result,
        (Part("Made up", payload, ("payload",), (0,)),),
    ))  # fmt: skip
    none = {"en": [], "hi": []}
    return made, About(none, none, none, none, [("synthetic", "made up", "now", "own")])


def _printed(tongue, *tables: dict) -> tuple[list[str], str]:
    """Every figure of the tables as it is written, and the lines of the PDF."""
    made, about = _made(*tables)
    data, lost = pdf.render(made, about, tongue, datetime(2026, 12, 25, tzinfo=UTC))
    assert not lost
    figures = [tongue.figure(cell) for s in made.sections for g in s.grids for r in g.rows
               for cell in r if isinstance(cell, content.Figure)]  # fmt: skip
    text = "\n".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(data))
    return figures, text.replace("\r", "")


@needs_font
@pytest.mark.parametrize("tongue", [English(), Hindi()], ids=["en", "hi"])
@pytest.mark.parametrize("table", [PLANS, MANY, WORDY], ids=lambda t: t["title"])
def test_no_figure_is_broken_in_a_narrow_column(tongue, table) -> None:
    figures, text = _printed(tongue, table)
    assert len(figures) >= 2
    assert [f for f in figures if f not in text] == []


@needs_font
def test_a_very_long_word_and_many_columns_still_make_a_page() -> None:
    long = {"title": "Long", "columns": [f"Column {n}" for n in range(14)],
            "units": ["", *["INR"] * 13],
            "rows": [["x" * 200, *(f"{1234567 + n}.55" for n in range(13))]]}  # fmt: skip
    _, text = _printed(English(), long)
    assert text.count("x") >= 200


@needs_font
def test_a_list_with_nothing_in_it_says_so() -> None:
    """A heading with no rows could also mean that something was left out."""
    _, text = _printed(English(), EMPTY)
    assert "This list is empty." in text and "Group" not in text.splitlines()
    made, about = _made(EMPTY, PLANS)
    for tongue, says in ((English(), "This list is empty."), (Hindi(), "यह सूची ख़ाली है।")):
        shown = page.render(made, about, tongue)
        assert shown.count(says) == 1 and "<tbody></tbody>" not in shown


def test_an_empty_list_on_the_page_of_a_result_says_so() -> None:
    payload = {"headline": "Made up.", "tables": [EMPTY, PLANS]}
    result = {"payload": payload, "sources": [], "market": "IN", "provenance_kind": "synthetic"}
    shown = _templates.env.get_template("view.html").render(run={"result": result})
    assert shown.count("This list is empty.") == 1 and shown.count("<tbody>") == 1

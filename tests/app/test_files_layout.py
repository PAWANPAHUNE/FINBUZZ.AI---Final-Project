"""The shapes that broke on real reports, each as a small page that is made up."""

from __future__ import annotations

import pytest

from finbuzz import sandbox
from finbuzz.files import reader, sections, tidy

from .page_shapes import Book, Said, cells, column

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")

LEFT = [
    "The jewellery business opened many new stores in",
    "small towns during the year. Buyers came back",
    "after the price of gold had settled again, and the",
    "exchange of old gold brought many of them. The",
    "team trained new staff in every region it serves.",
]
RIGHT = [
    "Watches grew more slowly than in the year before.",
    "The company closed a factory in the north and",
    "moved its machines to the south. Eyewear made its",
    "first profit, because the lenses now come from",
    "its own plant and no longer from abroad.",
]


def _texts(found) -> list[str]:
    return [" ".join(p.text.split()) for p in found.paragraphs]


# Columns


def test_two_columns_are_read_one_after_the_other():
    page = [Said(40, 90, "Management discussion", 16, True), *column(40, 130, LEFT),
            *column(310, 130, RIGHT)]  # fmt: skip
    text = " ".join(_texts(reader.read(Book().page(*page).bytes())))
    assert " ".join(LEFT) in text and " ".join(RIGHT) in text
    assert text.index(LEFT[-1]) < text.index(RIGHT[0])


def test_a_heading_across_ends_the_columns_above_it():
    page = [
        *column(40, 100, LEFT), *column(310, 100, RIGHT),
        Said(40, 200, "How the company looks after its people and the towns around it", 16, True),
        *column(40, 240, RIGHT), *column(310, 240, LEFT),
    ]  # fmt: skip
    texts = _texts(reader.read(Book().page(*page).bytes()))
    at = next(n for n, t in enumerate(texts) if t.startswith("How the company looks"))
    before, after = " ".join(texts[:at]), " ".join(texts[at + 1 :])
    assert before.index(LEFT[0]) < before.index(RIGHT[0])
    assert after.index(RIGHT[0]) < after.index(LEFT[0])


# Tables


ROWS = [
    ["Particulars", "31 March 2026", "31 March 2025"], ["Inventories", "1,250.40", "1,101.20"],
    ["Trade receivables", "310.75", "298.10"], ["Total current assets", "1,561.15", "1,399.30"],
]  # fmt: skip


def test_a_table_with_lines_across_only_keeps_its_rows():
    page = [Said(40, 90, "Balance sheet", 14, True), *cells(130, ROWS, (40, 360, 500))]
    across = [(40.0, 118 + 14 * n, 520.0, 118 + 14 * n) for n in range(5)]
    found = reader.read(Book().page(*page, lines=across).bytes())
    assert [row for _, row in found.tables[0].rows] == ROWS


def test_a_table_without_any_line_keeps_its_rows():
    page = [Said(40, 90, "Balance sheet", 14, True), *cells(130, ROWS, (40, 360, 500))]
    found = reader.read(Book().page(*page).bytes())
    assert [row for _, row in found.tables[0].rows] == ROWS


def test_a_heading_that_stands_over_each_column_is_given_to_each():
    head = [Said(294 + 62 * n, 124, "For the year ended", 7.08) for n in range(4)]
    days = [Said(355 + 62 * n, 134, d, 7, right=True) for n, d in enumerate(
        ("31 March 2026", "31 March 2025") * 2)]  # fmt: skip
    body = [Said(40, 100, "Segments", 14, True)]
    for n, name in enumerate(("Watches", "Jewellery", "Eyewear")):
        body.append(Said(40, 150 + 14 * n, name))
        body += [Said(355 + 62 * c, 150 + 14 * n, f"{n + 5},{c}67", right=True) for c in range(4)]
    across = [
        (40.0, 116.0, 545.0, 116.0),
        *((40.0, 139 + 14.0 * n, 545.0, 139 + 14.0 * n) for n in range(4)),
    ]
    found = reader.read(Book().page(*head, *days, *body, lines=across).bytes())
    top = " | ".join(" ".join(row) for _, row in found.tables[0].rows[:2])
    assert top.count("For the year ended") == 4
    first = found.tables[0].rows[0][1]
    assert first[1].startswith("For the year ended") and first[1].count("For") == 1


def test_a_table_beside_text_is_not_mixed_with_it():
    page = [*column(40, 130, LEFT), *cells(130, [r[:2] for r in ROWS], (320, 540))]
    across = [(320.0, 118 + 14 * n, 550.0, 118 + 14 * n) for n in range(5)]
    found = reader.read(Book().page(*page, lines=across).bytes())
    assert " ".join(LEFT) in " ".join(_texts(found))
    assert [row for _, row in found.tables[0].rows] == [r[:2] for r in ROWS]


def test_a_frame_around_the_page_does_not_make_its_text_a_table():
    """A page with a border, two paragraphs, and a table with walls between them."""
    wide = [a + " " + b for a, b in zip(LEFT, RIGHT, strict=True)]
    rows = [
        ["Month", "High", "Low"],
        ["April 2025", "61.10", "58.05"],
        ["May 2025", "71.50", "63.45"],
    ]
    page = [*column(60, 100, wide), *column(60, 300, list(reversed(wide)))]
    page += cells(210, rows, (64, 300, 420))
    lines = []
    for at in (40.0, 44.0):  # A double border around the whole page.
        far, low = 595.0 - at, 842.0 - at
        lines += [(at, at, far, at), (at, low, far, low), (at, at, at, low), (far, at, far, low)]
    lines += [(50.0, 199 + 14.0 * n, 545.0, 199 + 14.0 * n) for n in range(4)]
    lines += [(x, 199.0, x, 241.0) for x in (50.0, 200.0, 340.0, 545.0)]
    found = reader.read(Book().page(*page, lines=lines).bytes())
    assert [[row for _, row in t.rows] for t in found.tables] == [rows]
    assert " ".join(wide) in " ".join(_texts(found))


def test_a_large_figure_goes_with_the_name_below_it():
    page = [
        Said(40, 80, "The year in figures", 14, True),
        Said(40, 130, "214", 26, True), Said(40, 146, "New stores opened"),
        Said(230, 130, "13%", 26, True), Said(230, 146, "Growth of sales"),
        Said(420, 130, "9,210", 26, True), Said(420, 146, "People at work"),
    ]  # fmt: skip
    text = "\n".join(p.text for p in reader.read(Book().page(*page).bytes()).pages)
    for figure, name in (("214", "New stores"), ("13%", "Growth of"), ("9,210", "People at")):
        assert any(figure in line and name in line for line in text.splitlines()), text


def test_a_chart_becomes_a_table_only_when_each_year_has_one_figure():
    years = [Said(60 + 80 * n, 300, f"FY{22 + n}") for n in range(4)]
    bars = [Said(60 + 80 * n, 250 - 15 * n, f) for n, f in enumerate(("410", "455", "512", "590"))]
    title = Said(40, 180, "Exports (in crore)", 11, True)
    found = reader.read(Book().page(title, *bars, *years).bytes())
    assert [r for _, r in found.tables[0].rows][1][1:] == ["410", "455", "512", "590"]
    second = [Said(60 + 80 * n, 280, f) for n, f in enumerate(("11", "12", "13", "14"))]
    found = reader.read(Book().page(title, *bars, *second, *years).bytes())
    assert not any(
        row[1:] == ["410", "455", "512", "590"] for t in found.tables for _, row in t.rows
    )


# Letters


def test_letters_set_a_little_apart_stay_one_word():
    book = Book().page(*column(40, 200, LEFT))
    found = reader.read(book.letters(40, 150, "Inventories", 0.9).bytes())
    assert "Inventories" in found.pages[0].text


def test_a_title_with_room_between_its_letters_is_one_word():
    book = Book().page(*column(40, 200, LEFT))
    found = reader.read(book.letters(40, 100, "HIGHLIGHTS", 7, 14).bytes())
    assert "HIGHLIGHTS" in found.pages[0].text


def test_a_small_raised_digit_is_never_part_of_the_figure():
    page = [*column(40, 200, LEFT), Said(40, 150, "Stores"), Said(100, 150, "3,312"),
            Said(123.6, 146, "2", 5)]  # fmt: skip
    text = reader.read(Book().page(*page).bytes()).pages[0].text
    assert "3,312²" in text and "3,3122" not in text


# What a long document says about itself


def _long(mark: bool = False, contents: bool = False) -> bytes:
    """Six pages with running lines. The first page that shows a number is page 3 of the file."""
    names = ["Letter of the chairman", "Report of the board", "Balance sheet", "Notes to accounts"]
    book = Book().page(
        Said(40, 300, "Made Up Jewels Limited", 24, True),
        Said(40, 340, "Annual Report 2025-26", 16),
        mark="Cover" if mark else "",
    )
    listed = [Said(40, 120, "Contents", 16, True)]
    if contents:
        names.append("Notice of the meeting")
        listed += [
            Said(40, 160 + 14 * n, f"{t} {'.' * 60} {min(n + 1, 4)}") for n, t in enumerate(names)
        ]
    book.page(*listed, *column(40, 400, LEFT))
    for n in range(4):
        book.page(
            Said(40, 25, "Made Up Jewels Limited"), Said(40, 100, "Limited", 16, True),
            *column(40, 130, LEFT), *column(40, 260, RIGHT),
            Said(40, 820, f"Annual Report 2025-26   {n + 1}"),
            mark=names[n] if mark else "",
        )  # fmt: skip
    return book.bytes()


def test_the_printed_number_stands_beside_the_page_of_the_file():
    found = reader.read(_long())
    assert [found.printed[n] for n in (3, 6)] == ["1", "4"]


def test_running_lines_are_no_text_and_limited_is_no_section():
    found = reader.read(_long())
    pieces = sections.split(found)
    inside = [p for p in pieces if p.page > 2]
    assert inside and not any("Annual Report 2025-26" in p.text for p in inside)
    assert not any(p.section.endswith("Limited") and p.page > 2 for p in pieces)


@pytest.mark.parametrize("how", ["mark", "contents"])
def test_sections_are_named_by_the_bookmarks_or_the_contents(how):
    pieces = sections.split(reader.read(_long(**{how: True})))
    assert {p.section for p in pieces if p.page == 5} == {"Balance sheet"}
    assert {p.section for p in pieces if p.page == 3} == {"Letter of the chairman"}


@pytest.mark.parametrize(
    "text",
    ["Limited", "₹ in crore", "crore crore lakh+", "(Amount in lakhs)", "and of the year before",
     "For and on behalf of the Board"],
)  # fmt: skip
def test_what_is_no_heading(text):
    assert not tidy.is_heading(text)


@pytest.mark.parametrize("text", ["Balance sheet", "12. Contingent liabilities", "Risk factors",
                                  "Report of the Board 2025-26"])  # fmt: skip
def test_what_is_a_heading(text):
    assert tidy.is_heading(text)


def test_two_printed_pages_on_one_sheet():
    lines = [(n, f"{2 * n - 2} Made Up Limited {2 * n - 1}") for n in range(2, 9)]
    assert tidy.printed(8, [], lines)[5] == "8-9"


# Only some of the pages


def test_a_part_of_the_pages_keeps_the_numbers_of_the_file():
    said: list[str] = []
    found = reader.read(_long(), pages="4-5", said=said.append)
    assert found.numbers == [4, 5] and said == ["Read 2 of 2 pages"]


@pytest.mark.parametrize("pages", ["5-2", "all", "0-3"])
def test_pages_that_are_not_clear_are_refused(pages):
    with pytest.raises(reader.Unreadable, match="Write them like 1-400"):
        reader.read(_long(), pages=pages)

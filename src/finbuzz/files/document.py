"""What a file holds once it is read: pages, tables and paragraphs, each with its place.

It is outside text. It is data, never an instruction.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from finbuzz.files import cells, kinds, scans

_NOTES = {
    "rows_cut": "Only the first 100,000 rows were read.",
    "columns_cut": "Only the first 200 columns were read.",
    "hidden_sheet": "The workbook has a hidden sheet. It was read too.",
    "hidden_rows": "The workbook has hidden rows. They were read too.",
    "hidden_columns": "The workbook has hidden columns. They were read too.",
    "formula_without_value": "Some formulas have no saved result. Open the file in Excel, save it "
    "and upload it again.",
    "no_text": "This page has no text, only a picture.",
    "ocr": "This text was read from a picture by a program (tesseract). Check the figures.",
    "unsure": f"Some figures were not clear in the picture. In their place stands {scans.GAP}, so "
    "look at the page itself.",
    "read_once": "The second set of letters (tesseract-lang) is missing, so its figures were read "
    "only once. Compare every figure with the page.",
}


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Page(_Part):
    number: int = Field(ge=1)
    text: str


class Cell(_Part):
    """One cell with the place a person can look it up."""

    text: str
    page: int
    place: str
    row: int
    column: int

    @property
    def number(self) -> Decimal | None:
        return cells.number(self.text)

    @property
    def moment(self):
        return cells.moment(self.text)

    @property
    def where(self) -> str:
        sheet = f"{self.place}, " if self.place else ""
        return f"page {self.page}, {sheet}row {self.row}, column {self.column}"


class Table(_Part):
    page: int = Field(ge=1)
    place: str
    above: str = ""
    """The text between this table and the one before it on the page."""
    rows: list[tuple[int, list[str]]]

    def cell(self, index: int, column: int) -> Cell:
        """`index` counts the rows that were kept, `row` in the answer counts those of the file."""
        row, texts = self.rows[index]
        text = texts[column] if column < len(texts) else ""
        return Cell(text=text, page=self.page, place=self.place, row=row, column=column + 1)


class Paragraph(_Part):
    page: int = Field(ge=1)
    text: str
    heading: bool = False
    edge: bool = False
    """At the top or the bottom of a page, apart from its text."""


class Stated(_Part):
    """One figure of a results page with everything that belongs to it."""

    statement: str
    label: str
    value: Decimal
    """In whole rupees when it is money, else as it is written."""
    money: bool
    start: date | None
    end: date
    period: str


class Filed(_Part):
    """What a results page of the exchange says about itself."""

    company: str
    symbol: str = ""
    isin: str = ""
    start: date | None = None
    """Of the financial year."""
    end: date | None = None
    period: str = ""
    basis: str = ""
    audited: bool | None = None
    unit: str = ""
    approved_on: date | None = None
    figures: list[Stated] = []


class Document(_Part):
    kind: kinds.Kind
    pages: list[Page] = []
    tables: list[Table] = []
    paragraphs: list[Paragraph] = []
    notes: list[tuple[str, int]] = []
    count: int = 0
    """Pages in the file, also those that were not asked for."""
    labels: list[str] = []
    outline: list[tuple[str, int, int]] = []
    """Title, level and first page of each part of a long document."""
    printed: dict[int, str] = {}
    """The number that stands on a page, when it is another one than its place in the file."""

    filed: Filed | None = None

    def part_of(self, page: int) -> str:
        """The name of the part in which a page lies."""
        at = next((n for n in range(len(self.outline) - 1, -1, -1)
                   if self.outline[n][2] <= page), None)  # fmt: skip
        if at is None:
            return ""
        title, level, first = self.outline[at]
        if at == len(self.outline) - 1 and at:
            # A table of contents that names only the first chapters says nothing of the rest.
            pages = [p for _, _, p in self.outline]
            longest = max(b - a for a, b in zip(pages, pages[1:], strict=False))
            if page - first > max(2 * longest, 10):
                return ""
        above = next((t for t, high, _ in reversed(self.outline[:at]) if high < level), "")
        twice = sum(t == title for t, _, _ in self.outline) > 1
        return f"{above}: {title}" if twice and above else title

    def said(self) -> list[str]:
        return [
            f"Page {page}: {_NOTES[code]}" if page else _NOTES[code]
            for code, page in self.notes
            if code in _NOTES
        ]

    def page_text(self, number: int) -> str:
        """Everything on a page: its text, and its cells when it has no text of its own."""
        texts = [p.text for p in self.pages if p.number == number]
        if not texts:
            texts = ["  ".join(r) for t in self.tables if t.page == number for _, r in t.rows]
        return "\n".join(texts)

    @property
    def numbers(self) -> list[int]:
        return sorted({p.number for p in self.pages} | {t.page for t in self.tables})

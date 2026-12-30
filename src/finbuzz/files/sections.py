"""Cuts a document where its author cut it: at headings and tables, not after so many letters.

Every piece keeps the company, the period, the section and the page, so it can be found and proven.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal

from pydantic import BaseModel, ConfigDict

from finbuzz.files import covers, finance_words, headers, issuer, units
from finbuzz.files.reader import Document, Table

MOST = 1_500
_SENTENCE = re.compile(r"(?<=[.!?])\s{1,9}(?=[A-Z\"“(])")


class Piece(BaseModel):
    model_config = ConfigDict(frozen=True)

    company: str
    period: str
    section: str
    kind: Literal["text", "table"]
    page: int
    text: str

    @property
    def full(self) -> str:
        """With its place in words, for a search."""
        about = " | ".join(x for x in (self.company, self.period, self.section) if x)
        return f"{about}\n{self.text}" if about else self.text


def split(document: Document, company: str = "", period: str = "", most: int = MOST) -> list[Piece]:
    """In reading order for each page: its text by section, then its tables."""
    company = company or find_company(document)
    period = period or covers.period(document)
    found, section = [], ""
    part = ""
    for page in document.numbers:
        if (now := document.part_of(page)) != part:
            part, section = now, ""  # A heading does not reach into the next part.
        first = section
        block: list[str] = []

        def add(
            kind: str, text: str, where: str, when: str, page: int = page, part: str = part
        ) -> None:
            found.append(Piece(
                company=company, period=when, section=_within(part, where), kind=kind, page=page,
                text=text,
            ))  # fmt: skip

        headings = []
        for paragraph in (p for p in document.paragraphs if p.page == page):
            if not paragraph.heading:
                block.append(paragraph.text)
                continue
            if not block and section != first and re.search(r"\d", section):
                block, section = [section], headings[-2] if len(headings) > 1 else first
            for text in _fit(block, most):
                add("text", text, section, _dated(section) or period)
            block, section = [], paragraph.text
            headings.append(section)
        for text in _fit(block, most):
            add("text", text, section, _dated(section) or period)
        for table in (t for t in document.tables if t.page == page):
            where = _section_of(table, headings, first)
            when = _columns(table)
            when = (_dated(where) or period) if when is None else when
            for text in _rows(table, most):
                add("table", text, where, when)
    return found


def _within(part: str, heading: str) -> str:
    """The heading with the name of the part before it, once."""
    if not part or not heading or heading.casefold() in part.casefold():
        return part or heading
    return heading if part.casefold() in heading.casefold() else f"{part} › {heading}"


def split_by_length(document: Document, size: int = MOST, overlap: int = 150) -> list[Piece]:
    """The usual way, kept only to compare with."""
    found = []
    for page in document.numbers:
        text = " ".join(document.page_text(page).split())
        for start in range(0, max(1, len(text)), size - overlap):
            if piece := text[start : start + size]:
                found.append(Piece(
                    company="", period="", section="", kind="text", page=page, text=piece,
                ))  # fmt: skip
    return found


def _section_of(table: Table, headings: list[str], before: str) -> str:
    """The last heading that stands above the table, on this page or an earlier one."""
    if table.place and not table.place.startswith("table "):
        return table.place  # The name of a sheet.
    lines = [" ".join(x.split()) for x in table.above.splitlines()]
    above = next((x for x in reversed(lines) if x in headings), "")
    return above or (headings[0] if headings and not table.above else before) or before


def _fit(paragraphs: list[str], most: int) -> Iterator[str]:
    """Whole paragraphs, or whole sentences when one paragraph is too long."""
    parts: list[str] = []
    for text in paragraphs:
        parts += [text] if len(text) <= most else _SENTENCE.split(text)
    held = ""
    for part in parts:
        if held and len(held) + len(part) + 1 > most:
            yield held
            held = ""
        held = f"{held}\n{part}" if held else part
        while len(held) > most * 2:  # One sentence without an end, such as a list of names.
            yield held[:most]
            held = held[most:]
    if held:
        yield held


def _rows(table: Table, most: int) -> Iterator[str]:
    """Every piece of a long table starts with the line of its unit and with its whole header."""
    lines = [" | ".join(row) for _, row in table.rows]
    top = headers.count([row for _, row in table.rows])
    if table.rows and headers.is_title(table.rows[0][1]):
        top = 0  # It speaks of the rows below it, and not of those after the next title.
    unit = next((x.strip() for x in reversed(table.above.splitlines()) if units.declared(x)), "")
    head = [*([unit] if unit and len(unit) <= most // 2 else []), *lines[:top]]
    held = [*head]
    for line in lines[top:]:
        if len(held) > len(head) and sum(map(len, held)) + len(line) > most:
            yield "\n".join(held)
            held = [*head]
        held.append(line)
    yield "\n".join(held)


def _dated(heading: str) -> str:
    """The period a heading names. A year alone, as in a title, is left out."""
    found = {str(p) for _, _, p in finance_words.periods(heading) if p.kind != "calendar"}
    return found.pop() if len(found) == 1 else ""


def _columns(table: Table) -> str | None:
    """The periods over the columns, nothing when they cannot be told, None when there are none."""
    rows = [row for _, row in table.rows]
    header = rows[: headers.count(rows)]
    if not any(finance_words.period(c) for row in header for c in row[1:]):
        return None
    texts = headers.join(header) or []
    found = [str(p) for text in texts[1:] for _, _, p in finance_words.periods(text)]
    return ", ".join(dict.fromkeys(found))


def find_company(document: Document) -> str:
    """The company whose document it is, as its front page names it."""
    return issuer.find(document)


def another_company(document: Document, typed: str) -> str:
    """The company of the front page, when that page does not have the typed one. Else empty.

    A name further in does not count: a report also names rivals and customers.
    """
    found = find_company(document)
    name = " ".join(finance_words.short_name(" ".join(typed.split())).split())
    if not found or not name:
        return ""
    page = " ".join(document.page_text(document.numbers[0]).split())
    there = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", page, re.I)
    return "" if there else found

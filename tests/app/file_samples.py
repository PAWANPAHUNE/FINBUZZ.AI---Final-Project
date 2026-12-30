"""Makes made-up files. No line in them comes from a real person's statement."""

from __future__ import annotations

import io
import zipfile

import openpyxl
from fpdf import FPDF


def csv(rows: list[list], mark: str = ",") -> bytes:
    def cell(value) -> str:
        text = str(value)
        return f'"{text}"' if mark in text else text

    return "\n".join(mark.join(cell(c) for c in row) for row in rows).encode()


def xlsx(sheets: dict[str, list[list]]) -> bytes:
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def changed(workbook: bytes, part: str, old: bytes, new: bytes) -> bytes:
    """The workbook with something else in one of its parts."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(workbook)) as given, zipfile.ZipFile(out, "w") as made:
        for info in given.infolist():
            content = given.read(info)
            if info.filename == part:
                assert old in content
                content = content.replace(old, new)
            made.writestr(info.filename, content, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def pdf(pages: list[list], password: str = "", size: int = 9) -> bytes:
    """A page is a list of parts: text, ("head", text), or a list of rows for a table with lines."""
    made = FPDF(orientation="landscape")
    made.set_auto_page_break(False)
    if password:
        made.set_encryption(owner_password=password + "-owner", user_password=password)
    for page in pages:
        made.add_page()
        for part in page:
            _add(made, part, size)
    return bytes(made.output())


def _add(made: FPDF, part, size: int) -> None:
    if isinstance(part, str):
        made.set_font("helvetica", size=size)
        for line in part.split("\n"):
            made.cell(0, size * 0.45, line, new_x="LMARGIN", new_y="NEXT")
        made.ln(4)
    elif isinstance(part, tuple):
        made.set_font("helvetica", style="B", size=size + 4)
        made.cell(0, 8, part[1], new_x="LMARGIN", new_y="NEXT")
        made.ln(1)
    else:
        made.set_font("helvetica", size=size - 1)
        with made.table(first_row_as_headings=False) as table:
            for row in part:
                table.row([str(c) for c in row])
        made.ln(4)


def bomb(name: str = "xl/worksheets/sheet1.xml", mb: int = 400) -> bytes:
    """A small workbook that unpacks to hundreds of megabytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as made:
        made.writestr("xl/workbook.xml", "<workbook/>")
        with made.open(name, "w", force_zip64=True) as part:
            for _ in range(mb):
                part.write(b"0" * 2**20)
    return out.getvalue()

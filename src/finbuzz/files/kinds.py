"""What a file is, found from its first bytes. The name and the browser may say anything."""

from __future__ import annotations

import csv
import re
from typing import Literal

Kind = Literal["csv", "xlsx", "pdf", "image", "html", "text", "other"]
DELIMITERS = ",;\t|"
_IMAGES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"II*\x00", b"MM\x00*")
_LOOK = 65_536
_HTML = re.compile(
    rb"\s{0,200}(?:<!--.{0,2000}?-->\s{0,200})?<(?:!doctype html|html|head|body|table|meta|div)\b",
    re.I | re.S,
)
_CONTROL = re.compile(rb"[\x00-\x08\x0e-\x1a\x1c-\x1f]")


class Refused(ValueError):
    """This file is not accepted. The text is shown to the user."""


def find(content: bytes) -> Kind:
    if not content:
        raise Refused("the file is empty")
    if b"%PDF-" in content[:1024]:
        return "pdf"
    if content.startswith(_IMAGES):
        return "image"
    if content.startswith(b"PK\x03\x04"):
        return _zip(content)
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise Refused(
            "this is an old Excel file (.xls) or a workbook with a password. "
            "Open it in Excel and save it as .xlsx without a password, or as CSV"
        )
    text = as_text(content[:_LOOK])
    if text is None:
        raise Refused("this kind of file is not known. Use CSV, XLSX, PDF, PNG, JPEG or text")
    if _HTML.match(content.removeprefix(b"\xef\xbb\xbf")):
        return "html"
    return "csv" if _is_table(text) else "text"


def _zip(content: bytes) -> Kind:
    # The names in a zip file are not compressed. It is opened in the closed box only.
    if b"xl/vbaProject.bin" in content:
        raise Refused("the workbook holds macros. Save it as a normal .xlsx file")
    if b"xl/workbook.xml" in content:
        return "xlsx"
    raise Refused("of the zip formats only .xlsx is read. Take the file out of the archive first")


def as_text(content: bytes) -> str | None:
    """The text, whatever the encoding, or None when it is not text."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content[: len(content) // 2 * 2].decode("utf-16", "replace")
    if _CONTROL.search(content):
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        # The cut may go through the middle of a character.
        if error.start >= len(content) - 3:
            return content[: error.start].decode("utf-8-sig")
        return content.decode("cp1252", "replace")


def _is_table(text: str) -> bool:
    lines = [x for x in text.splitlines()[:200] if x.strip()]
    if len(lines) < 2:
        return False
    for mark in DELIMITERS:
        try:
            widths = [len(cells) for cells in csv.reader(lines, delimiter=mark) if len(cells) > 1]
        except csv.Error:
            continue
        if widths and max(widths.count(n) for n in set(widths)) * 2 >= len(lines):
            return True
        # Two tables of different widths in one file. Sentences with commas end with a full stop.
        wide = sum(n > 2 for n in widths)
        if wide > 1 and wide * 2 >= len(lines) and sum(x.rstrip()[-1] == "." for x in lines) < 2:
            return True
    return False

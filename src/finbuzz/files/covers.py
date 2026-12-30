"""What kind of document it is and which period it covers, as its first pages say it.

The first date on a page is often that of a letter or of a law, so only words that go with a
report count: "annual report 2024-25", "quarter ended 31 December 2025".
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from finbuzz.files import finance_words as words
from finbuzz.files.document import Document

Kind = Literal["annual report", "results", "call transcript", "offer document", ""]
FRONT = 12
"""Pages at the front that are looked at."""
_KINDS: tuple[tuple[Kind, re.Pattern[str]], ...] = (
    ("offer document", re.compile(
        r"(?:red herring|draft|abridged|shelf)\s+prospectus|prospectus\s+dated|offer document",
        re.I)),
    ("call transcript", re.compile(
        r"transcript of (?:the )?[^.]{0,80}?\bcall|(?:earnings|results)\s+(?:conference\s+)?call",
        re.I)),
    ("annual report", re.compile(r"annual\s+report", re.I)),
    ("results", re.compile(
        r"(?:un)?audited\b[^.]{0,60}\bresults|financial results|limited review report", re.I)),
)  # fmt: skip
_QUARTER = re.compile(
    r"\bquarter\b[^.;]{0,60}?\bend(?:ed|ing)\s+(?:on\s+)?(?P<rest>.{0,24})", re.I
)  # fmt: skip
_REPORT = re.compile(
    r"\bannual\s+report(?:\s+for)?[\s,:|–-]*(?:the\s+)?(?:year\s+)?(\d{4})\b(?!\s?[-–/]\s?\d)", re.I
)  # fmt: skip
_WHOLE = ("FY", "Q1", "Q2", "Q3", "Q4", "H1", "H2", "9M")


def kind(document: Document) -> Kind:
    """Empty when the first pages do not say it."""
    if document.filed:
        return "results"
    for page in document.numbers[:3]:
        text = " ".join(document.page_text(page).split())
        for name, words_of in _KINDS:
            if words_of.search(text):
                return name
    return ""


def period(document: Document, year_ends: int = words.MARCH) -> str:
    """Such as FY2025 or Q3 FY2026; for an offer document its date. Empty when nothing says it."""
    if document.filed:
        return document.filed.period
    if not document.numbers:
        return ""
    what = kind(document)
    front = [" ".join(document.page_text(n).split()) for n in document.numbers[:FRONT]]
    if what == "offer document":
        return _first_day(front[:2])
    counted: Counter[str] = Counter()
    for place, text in enumerate(front):
        weight = 5 if place < 3 else 1
        for found in _named(text, what, year_ends):
            counted[found] += weight
    if counted:
        most = counted.most_common(1)[0][1]
        # The year before is named as often in a table that compares the two.
        return max((p for p, n in counted.items() if n == most), key=_order)
    return ""


def _named(text: str, what: Kind, year_ends: int) -> list[str]:
    whole = [p for _, _, p in words.periods(text, year_ends) if p.kind in _WHOLE]
    if what == "annual report":
        years = [str(p) for p in whole if p.kind == "FY"]
        return years + [f"FY{m[1]}" for m in _REPORT.finditer(text)]
    quarters = [
        str(p) for m in _QUARTER.finditer(text)
        if (p := words.period(f"quarter ended {m['rest']}", year_ends)) and p.kind[0] == "Q"
    ]  # fmt: skip
    return quarters or [str(p) for p in whole]


def _order(text: str) -> tuple[str, str]:
    return text[-4:], text


def _first_day(front: list[str]) -> str:
    for text in front:
        for _, _, found in words.periods(text):
            if found.kind == "day":
                return str(found)
    return ""

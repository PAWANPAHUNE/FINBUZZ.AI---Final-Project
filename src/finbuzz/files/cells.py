"""What a cell says: a number, a day or only text. What is not certain gives None, never a guess."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from finbuzz.files import units

_BLANK = {
    "", "-", "--", "—", "–", "−", "na", "n/a", "n.a.", "n.a", "nil", "none", "null", "#n/a",
}  # fmt: skip
_DAY_FIRST = re.compile(
    r"(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/. ,]{1,2}(\d{4}|\d{2})(?=$|[ T,])"
)
_YEAR_FIRST = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?=$|[ T])")
_TIME = re.compile(
    r"[ T,]{1,3}(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d{1,9})?)?\s?([AaPp][Mm])?(?:Z|\+05:?30)?$"
)
_LONGEST = 60
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def is_blank(text: str) -> bool:
    """Nothing, or a sign that says that there is nothing."""
    return text.strip().lower() in _BLANK


def number(text: str) -> Decimal | None:
    """In rupees or without a unit. Another currency or a scale gives None: see units.amount."""
    found = units.amount(text)
    if found is None or found.unit.times or found.unit.currency not in ("", "INR"):
        return None
    return found.value


def order(texts: Iterable[str]) -> str:
    """How a whole column writes its days: day, month, both (it contradicts itself) or unsaid."""
    firsts, seconds = False, False
    unsaid = False
    for text in texts:
        m = _DAY_FIRST.match(" ".join(text[:_LONGEST].split()))
        if m and m[2].isdecimal():
            firsts = firsts or int(m[1]) > 12
            seconds = seconds or int(m[2]) > 12
            unsaid = unsaid or m[1] != m[2]
    if firsts or seconds:
        return "both" if firsts and seconds else "day" if firsts else "month"
    return "unsaid" if unsaid else "day"


def moment(text: str, *, month_first: bool = False) -> datetime | None:
    """Day first, as in India: 03/04/2025 is 3 April."""
    text = " ".join(text[:_LONGEST].split())
    if m := _YEAR_FIRST.match(text):
        year, month, day = m.groups()
    elif m := _DAY_FIRST.match(text):
        day, month, year = m.groups()
    else:
        return None
    if month_first and month.isdecimal() and len(day) < 3 and not _YEAR_FIRST.match(text):
        day, month = month, day
    if month.isalpha():
        if month[:3].lower() not in _MONTHS:
            return None
        month = _MONTHS.index(month[:3].lower()) + 1
    clock = _clock(text[m.end() :])
    if clock is None:
        return None
    try:
        return datetime(int(year) + (2000 if len(year) == 2 else 0), int(month), int(day), *clock)
    except ValueError:
        return None


def day(text: str) -> date | None:
    found = moment(text)
    return found and found.date()


def _clock(text: str) -> tuple[int, int, int] | None:
    if not text:
        return 0, 0, 0
    m = _TIME.fullmatch(text)
    if not m:
        return None
    hour, minute, second, half = int(m[1]), int(m[2]), int(m[3] or 0), (m[4] or "").lower()
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    return hour, minute, second

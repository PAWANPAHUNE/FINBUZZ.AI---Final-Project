"""A week, a weekend, a month or a year that a question names without its days.

named("is the market open next week", Saturday 26 December 2026) -> 28 December to 3 January
"""

from __future__ import annotations

import re
from datetime import date, timedelta

_NEXT = r"(?:next|coming|upcoming|agle|agla|agli)"
_LAST = r"(?:last|past|previous|pichle|pichla|pichli|pichhle)"
_THIS = r"(?:this|current|is)"
_WEEK = r"(?:week|hafte|hafta)"
_MONTH = r"(?:month|mahine|mahina)"
_YEAR = r"(?:year|saal)"

WORDS = ("last", "previous", "weekend", "weekends")
"""What `named` has used of a question."""
DAY = timedelta(1)


def named(question: str, today: date, month: int = 0) -> tuple[date, date] | None:
    """The first and the last day. `month` is one the question calls by its name."""

    def says(which: str, what: str) -> bool:
        return bool(re.search(rf"\b{which}\s+{what}\b", question, re.I))

    monday = today - timedelta(today.weekday())
    if re.search(r"\bweekends?\b", question, re.I):
        first = monday + (-2 if says(_LAST, "weekend") else 5) * DAY
        return first, first + DAY
    if says(_NEXT, _WEEK):
        return monday + 7 * DAY, monday + 13 * DAY
    if says(_LAST, _WEEK):
        return monday - 7 * DAY, monday - DAY
    if says(_THIS, _WEEK):
        return monday, monday + 6 * DAY
    year = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", question)]
    if month:
        ahead = month < today.month
        return whole_month(year[0] if year else today.year + ahead, month)
    if says(_NEXT, _MONTH):
        return whole_month(today.year + today.month // 12, today.month % 12 + 1)
    if says(_LAST, _MONTH):
        return whole_month(today.year - (today.month == 1), (today.month - 2) % 12 + 1)
    if says(_THIS, _MONTH):
        return whole_month(today.year, today.month)
    if says(_NEXT, _YEAR) or says(_THIS, _YEAR) or says(_LAST, _YEAR):
        on = today.year + says(_NEXT, _YEAR) - says(_LAST, _YEAR)
        return date(on, 1, 1), date(on, 12, 31)
    return None


def whole_month(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year + month // 12, month % 12 + 1, 1) - DAY


def is_week(period: tuple[date, date]) -> bool:
    return period[1] - period[0] == 6 * DAY


def is_weekend(period: tuple[date, date]) -> bool:
    return period[1] - period[0] == DAY


def is_year(period: tuple[date, date]) -> bool:
    return period[1] - period[0] > 31 * DAY

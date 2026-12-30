"""The day a question means, when it does not simply write it down: before 23 July 2024, last
Monday, in 3 days, last year, the old rate.

Each of these words turns the question around, so none may get lost: "before" a day on which a rate
changed asks for the other rate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

DAY = timedelta(1)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
         r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")  # fmt: skip
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
HINDI_DAYS = {"somwar": 0, "somvar": 0, "mangalwar": 1, "mangalvar": 1, "budhwar": 2, "budhvar": 2,
              "guruwar": 3, "guruvar": 3, "shukrawar": 4, "shukravar": 4, "shaniwar": 5,
              "shanivar": 5, "raviwar": 6, "ravivar": 6}  # fmt: skip

_NTH = r"(?:st|nd|rd|th)?"
_YEAR = r"(?:19|20)\d\d"
_DATE = (rf"(?:{_YEAR}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}{_NTH}\s+{MONTH}\.?(?:,?\s+{_YEAR})?|"
         rf"{MONTH}\.?\s+\d{{1,2}}{_NTH}(?!\d)(?:,?\s+{_YEAR})?|"
         rf"{MONTH}(?:\s+{_YEAR})?)")  # fmt: skip
_BEFORE, _AFTER = r"(?:before|prior to|earlier than|until just before)", r"(?:after|post)"
_COUNT = r"(?:(\d{1,3}) (?:days?|din) |(?:the )?(?:very )?(?:next )?day )?"
_SIDE = re.compile(rf"\b{_COUNT}({_BEFORE}|{_AFTER})\s+(?:the\s+)?({_DATE})\b", re.I)
_SIDE_HINDI = re.compile(rf"\b({_DATE})\s+(?:se|ke|ko)?\s*(pehle|pahle|baad)\b", re.I)
_LAST = r"(?:last|past|previous|pichhle|pichle|pichla|pichli)"
_LAST_YEAR = re.compile(rf"\b{_LAST}\s+(?:financial |fiscal |tax )?(?:year|saal)(?:'s)?\b", re.I)
_LAST_DAY = re.compile(rf"\b{_LAST}\s+({'|'.join([*WEEKDAYS, *HINDI_DAYS])})\b(?!\s+of\b)", re.I)
_WORDED = re.compile(r"\b(?:the )?day (after tomorrow|before yesterday)\b", re.I)
_AHEAD = re.compile(r"\b(?:in|after)\s+(\d{1,3})\s+(?:days?|din)\b|"
                    r"\b(\d{1,3})\s+(?:days?|din)\s+(?:(?:ke\s+)?baad|later|from (?:now|today))\b",
                    re.I)  # fmt: skip
_AGO = re.compile(r"\b(\d{1,3})\s+(?:days?|din)\s+(?:ago|back|pehle|pahle)\b", re.I)
_ABOUT_OPEN = re.compile(r"\b(?:open\w*|clos\w*|shut|khul\w*|band|bandh|holidays?|chutti)\b", re.I)
_OLD = re.compile(
    r"\b(?:old|older|earlier|previous|former|purana|purani|purane)\s+(?!\w+\s+(?:regime|slab))"
    r"(?=(?:rates?|limits?|tax|rules?|lot|charges?|stt|stcg|ltcg|hours|timings?)\b)|"
    r"\bused to be\b|\bpehle(?= (?:\w+ ){0,3}(?:kitna|kya|kitni) (?:tha|thi)\b)|"
    r"\b(?:kitna|kya|kitni) (?:tha|thi) pehle\b", re.I)  # fmt: skip
_TAKEN = r"\b(?:bought|buying|purchased?|invested|got|held|holding|kharid\w*|liya|liye)\b"
_SOLD = re.compile(r"\b(?:sold|sell|selling|bech\w*)\b(?:\s+\w+){0,3}\s*$", re.I)
_TWO = re.compile(rf"\b\d{{1,2}}{_NTH}\s*(?:to|and|or|-|–|se|aur)\s*\d{{1,2}}{_NTH}\s+{MONTH}\b",
                  re.I)  # fmt: skip
_NO_YEAR = re.compile(rf"\b(?:(\d{{1,2}}){_NTH}\s+({MONTH})|({MONTH})\s+(\d{{1,2}}){_NTH})\b"
                      rf"(?!,?\s+{_YEAR}\b)", re.I)  # fmt: skip


@dataclass
class When:
    """What the words about time say, and the question without them."""

    text: str
    day: date | None = None
    old: bool = False
    """The value before the one that holds now."""
    last_year: bool = False
    two: bool = False
    """Two days, and nothing says which one is meant."""


def read(text: str, today: date, *, gone: bool) -> When:
    """`gone`: the question speaks of the past, so "before 5 March" is the last one."""
    made = When(text)
    for step in (_worded, _weekday, _side, _year, _old, _days_away, _two):
        step(made, today, gone)
    return made


def _cut(made: When, found: re.Match, day: date | None) -> None:
    made.day = day
    made.text = f"{made.text[: found.start()]} {made.text[found.end() :]}"


def _worded(made: When, today: date, _: bool) -> None:
    if found := _WORDED.search(made.text):
        _cut(made, found, today + (2 if "tomorrow" in found[1].lower() else -2) * DAY)


def _weekday(made: When, today: date, _: bool) -> None:
    if found := _LAST_DAY.search(made.text):
        name = found[1].lower()
        wanted = WEEKDAYS.index(name) if name in WEEKDAYS else HINDI_DAYS[name]
        _cut(made, found, today - ((today.weekday() - wanted - 1) % 7 + 1) * DAY)


def _side(made: When, today: date, gone: bool) -> None:
    """The last day before a named one, or the first after it."""
    if found := _SIDE.search(made.text):
        count, back, said = int(found[1] or 1), bool(re.match(_BEFORE, found[2], re.I)), found[3]
    elif found := _SIDE_HINDI.search(made.text):
        count, back, said = 1, found[2].lower() != "baad", found[1]
    else:
        return
    if re.match(r"(?:jan|feb)", said, re.I) and "2018" in said:
        return  # Shares from before then have a rule of their own.
    if re.search(_TAKEN, made.text, re.I) and not _SOLD.search(made.text[: found.start()]):
        _cut(made, found, made.day)  # When it was bought is no day of a rule.
        return
    if held := _span(said, today, gone):
        _cut(made, found, held[0] - count * DAY if back else held[1] + count * DAY)


def _span(said: str, today: date, gone: bool) -> tuple[date, date] | None:
    """The first and the last day of "23 July 2024", "5 March" or "April 2026"."""
    if iso := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", said):
        return _twice(_day(*map(int, iso.groups())))
    month = MONTHS.index(re.search(MONTH, said, re.I)[0][:3].lower()) + 1  # type: ignore[index]
    year = re.search(rf"\b{_YEAR}\b", said)
    number = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", said)
    if number and year:
        return _twice(_day(int(year[0]), month, int(number[1])))
    if number:
        return _twice(nearest(today, month, int(number[1]), back=gone))
    on = int(year[0]) if year else today.year + (-(month > today.month) if gone else
                                                 (month <= today.month))  # fmt: skip
    return date(on, month, 1), date(on + month // 12, month % 12 + 1, 1) - DAY


def _twice(day: date | None) -> tuple[date, date] | None:
    return (day, day) if day else None


def _day(year: int, month: int, number: int) -> date | None:
    try:
        return date(year, month, number)
    except ValueError:
        return None


def nearest(today: date, month: int, number: int, *, back: bool) -> date | None:
    """The next such day, or the last one. A 29 February can be eight years away."""
    for years in range(9):
        day = _day(today.year - years if back else today.year + years, month, number)
        if day and (day <= today if back else day >= today):
            return day
    return None


def _year(made: When, today: date, _: bool) -> None:
    """This day a year ago; the answer names it. Not for "bought last year"."""
    if not (found := _LAST_YEAR.search(made.text)):
        return
    if re.search(rf"{_TAKEN}(?:\s+\w+){{0,3}}\s*$", made.text[: found.start()], re.I):
        made.text = f"{made.text[: found.start()]} {made.text[found.end() :]}"
        return
    _cut(made, found, _day(today.year - 1, today.month, today.day) or today - 365 * DAY)
    made.last_year = True


def _old(made: When, _: date, __: bool) -> None:
    if found := _OLD.search(made.text):
        made.text = f"{made.text[: found.start()]} {made.text[found.end() :]}"
        made.old = True


def _days_away(made: When, today: date, _: bool) -> None:
    """Only for the exchange being open: "sell after 300 days" counts from the purchase."""
    if made.day or not _ABOUT_OPEN.search(made.text):
        return
    if found := _AGO.search(made.text):
        _cut(made, found, today - int(found[1]) * DAY)
    elif found := _AHEAD.search(made.text):
        _cut(made, found, today + int(found[1] or found[2]) * DAY)


def _two(made: When, today: date, gone: bool) -> None:
    """Of two days the one of the sale counts. Else nobody can say which."""
    if _TWO.search(made.text):
        made.two = True
        return
    found = list(_NO_YEAR.finditer(made.text))
    if len({(f[1] or f[4], (f[2] or f[3])[:3].lower()) for f in found}) < 2:
        return
    sales = [f for f in found if _SOLD.search(made.text[: f.start()])]
    if len(sales) != 1:
        made.two = True
        return
    one = sales[0]
    month = MONTHS.index((one[2] or one[3])[:3].lower()) + 1
    made.day = nearest(today, month, int(one[1] or one[4]), back=gone)
    made.text = _NO_YEAR.sub(" ", made.text)

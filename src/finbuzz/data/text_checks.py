"""Looks for usual slips in a written market report: a price of the wrong instrument, a weekday
that does not fit its date, weights that do not add up, a figure without a unit.

The checks and limits are those of upstream's check_data_quality.py for English text. Added for
India: rupee prices, Indian indices and funds, dates with the day first, and lakh next to million.
Every finding is a hint for a person to look at.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Iterator
from datetime import date
from itertools import product, takewhile
from typing import Literal, NamedTuple


class Slip(NamedTuple):
    level: Literal["ERROR", "WARNING", "INFO"]
    kind: str
    line: int | None
    text: str


# Price of the wrong instrument

DIGITS = {
    "GLD": (2, 3), "GC": (3, 4), "SPY": (2, 3), "SPX": (4, 5), "VIX": (1, 2), "TLT": (2, 3),
    "SLV": (2, 2), "SI": (2, 2), "USO": (2, 2), "CL": (2, 3),
    "NIFTY50": (5, 5), "NIFTY": (5, 5), "BANKNIFTY": (5, 5), "SENSEX": (5, 6),
    "INDIAVIX": (1, 2), "NIFTYBEES": (3, 3), "BANKBEES": (3, 3), "GOLDBEES": (2, 3),
    "USDINR": (2, 3),
}  # fmt: skip
"""Digits before the point. The Indian ones are our own, from the prices of 2026."""
RATIOS = {
    ("GLD", "GC"): 15, ("SLV", "SI"): 2.3, ("USO", "CL"): 0.85, ("SPY", "SPX"): 10,
    ("NIFTYBEES", "NIFTY50"): 88, ("NIFTYBEES", "NIFTY"): 88, ("BANKBEES", "BANKNIFTY"): 98,
}  # fmt: skip
INDIAN = {"NIFTY50", "NIFTY", "BANKNIFTY", "SENSEX", "INDIAVIX", "NIFTYBEES", "BANKBEES",
          "GOLDBEES", "USDINR"}  # fmt: skip
OFF_BY = 0.5
MOST_PRICES = 100
"""Of one name. Each is compared with each of another name."""
_NAMED = re.compile(
    r"(?:^|[\s(])(" + "|".join(sorted(DIGITS, key=len, reverse=True)) + r")(?=[)\s:,])", re.M
)
_DOLLARS = re.compile(r"\$([0-9,]+(?:\.[0-9]+)?)")
_RUPEES = re.compile(
    r"(?:₹|\bRs\.?|\bINR|\bat|@|:)\s{0,9}₹?\s{0,9}([0-9][0-9,]*(?:\.[0-9]+)?)(?!\s*%)"
)


def _prices(text: str) -> dict[str, list[tuple[float, int]]]:
    found: dict[str, list[tuple[float, int]]] = {}
    line = _lines(text)
    for named in _NAMED.finditer(text):
        name = named[1]
        if len(found.get(name, ())) >= MOST_PRICES:
            continue
        near = text[named.end() : named.end() + 80].split("\n")[0]
        price = (_RUPEES if name in INDIAN else _DOLLARS).search(near)
        value = float(price[1].replace(",", "") or 0) if price else 0
        if value > 0:
            found.setdefault(name, []).append((value, line(named.start(1))))
    return found


def price_scale(text: str, _: date) -> Iterator[Slip]:
    held = _prices(text)
    for name, prices in held.items():
        low, high = DIGITS[name]
        for value, line in prices:
            digits = len(str(int(value)))
            if not low <= digits <= high:
                usual = f"{low}" if low == high else f"{low} to {high}"
                why = f"{name} at {value:,.2f} has {digits} digits before the point, usual: {usual}"
                yield Slip("WARNING", "price_scale", line, why)
    for (fund, whole), usual in RATIOS.items():
        for (a, line), (b, other) in product(held.get(fund, []), held.get(whole, [])):
            if abs(b / a - usual) / usual > OFF_BY:
                why = (f"{whole} is {b / a:.1f} times {fund}, usual: about {usual}. Perhaps one "
                       "price belongs to the other")  # fmt: skip
                yield Slip("WARNING", "price_scale", min(line, other), why)


# One thing under several names

NAMES = {
    "gold": ("Gold", "GLD", "GC", "GOLDBEES"),
    "S&P 500": ("S&P 500", "S&P500", "SPX", "SPY", "SP500"),
    "oil": ("WTI", "Crude", "CL", "USO"),
    "silver": ("Silver", "SLV", "SI"),
    "bonds": ("TLT", "10Y"),
    "Nifty 50": ("Nifty 50", "NIFTY50", "NIFTYBEES"),
    "Nifty Bank": ("Nifty Bank", "Bank Nifty", "BANKNIFTY", "BANKBEES"),
}


def notation(text: str, _: date) -> Iterator[Slip]:
    for thing, names in NAMES.items():
        used = [
            n for n in names
            if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.I if len(n) > 3 else 0)
        ]  # fmt: skip
        if len(used) > 1:
            yield Slip("WARNING", "notation", None, f"{thing} is called {', '.join(used)}")


# Weekdays

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAY = r"(?P<weekday>(?:mon|tues?|wed(?:nes)?|thur?s?|fri|sat(?:ur)?|sun)(?:day)?)"
_MONTH = r"(?P<month>(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\.?"
_BEFORE = r"(?<![\dA-Za-z_./-])"
_FORMS = [
    re.compile(form, re.I)
    for form in (
        rf"\b{_MONTH}\s+(?P<day>\d{{1,2}})(?:,?\s+(?P<year>\d{{4}}))?\s*\({_DAY}\)",
        rf"{_BEFORE}(?P<day>\d{{1,2}})\s+{_MONTH}(?:,?\s+(?P<year>\d{{4}}))?\s*\({_DAY}\)",
        rf"\b{_DAY},?\s+(?P<day>\d{{1,2}})\s+{_MONTH}(?:,?\s+(?P<year>\d{{4}}))?",
        rf"{_BEFORE}(?P<year>\d{{4}})[-/](?P<month>\d{{1,2}})[-/](?P<day>\d{{1,2}})\s*\({_DAY}\)",
        rf"{_BEFORE}(?P<month>\d{{1,2}})/(?P<day>\d{{1,2}})(?:/(?P<year>\d{{4}}))?\s*\({_DAY}\)",
    )
]
_YEAR = re.compile(r"(?<!\d)(20[2-3]\d)(?!\d)")


def weekdays(text: str, written: date) -> Iterator[Slip]:
    seen: set[int] = set()
    line = _lines(text)
    for form in _FORMS:
        for found in form.finditer(text):
            if found.start("day") in seen:
                continue
            seen.add(found.start("day"))
            days = _readings(found, written)
            said = found["weekday"].lower()[:3]
            if days and all(_DAYS[d.weekday()][:3] != said for d in days):
                guess = "" if found["year"] else f" in {days[0].year}, the year we take"
                right = " or a ".join(dict.fromkeys(_DAYS[d.weekday()].title() for d in days))
                yield Slip("ERROR", "dates", line(found.start()),
                           f"{found[0].strip()}: this day is a {right}{guess}")  # fmt: skip


def _readings(found: re.Match, written: date) -> list[date]:
    """10/11 is a day of October or of November, so both count."""
    month, day = found["month"], int(found["day"])
    first = int(month) if month.isdigit() else _MONTHS.index(month.lower()[:3]) + 1
    pairs = [(first, day)]
    if month.isdigit() and "/" in found[0] and found.start("year") != found.start():
        pairs.append((day, first))
    days = []
    for m, d in pairs:
        year = int(found["year"]) if found["year"] else _near(m, written)
        try:
            days.append(date(year, m, d))
        except ValueError:
            continue
    return days


def _near(month: int, written: date) -> int:
    """Upstream: more than six months away means the year before or after."""
    away = month - written.month
    return written.year + (away < -6) - (away > 6)


def written_on(text: str) -> date:
    """The day of a report that does not say it: the first year in the text, or today."""
    today = date.today()
    year = _YEAR.search(text)
    return date(int(year[1]), 6, 30) if year and int(year[1]) != today.year else today


# Weights

_HEADING = re.compile(r"^#{1,6}\s+(.*)$")
_PARTS = ("allocation",)
_COLUMNS = ("allocation", "weight", "ratio")
# Every part is bounded: an open "+" would look at a long row of digits once for each digit.
_PART = r"(?<![\d.])(\d{1,6}(?:\.\d{1,9})?)"
_RANGE = re.compile(rf"{_PART}\s{{0,9}}[-~]\s{{0,9}}(\d{{1,6}}(?:\.\d{{1,9}})?)\s{{0,9}}%")
_SINGLE = re.compile(rf"{_PART}\s{{0,9}}%")


def _sections(text: str) -> Iterator[tuple[int, str]]:
    """Text under a heading about allocation, and tables with a column of weights."""
    lines = text.split("\n")
    under: list[str] | None = None
    start, table = 0, []
    for n, line in enumerate([*lines, "# end"], 1):
        if heading := _HEADING.match(line):
            if under:
                yield start, "\n".join(under)
            wanted = any(k in heading[1].lower() for k in _PARTS)
            under, start = ([] if wanted else None), n
        elif under is not None:
            under.append(line)
        if "|" in line:
            table.append(line)
            continue
        if table and under is None and any(k in table[0].lower() for k in _COLUMNS):
            yield n - len(table), "\n".join(table)
        table = []


# Ours: weights in one sentence. "Weights: IT 40%, Banks 40%, Pharma 30%."
_LISTED = re.compile(
    r"\b(?:allocations?|weights?|weightings?|asset mix)\b[^:\n%]{0,40}:"
    r"|\b(?:portfolio|allocation|asset mix)\s+(?:is|has|holds|was)\b(?=\s+\d)", re.I,
)  # fmt: skip
_A_PART = re.compile(
    r"\b(?:top|largest|biggest|main|some|rest|others?|such as|e\.g|include[sd]?)\b", re.I
)
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
_BETWEEN = re.compile(r"[,;]|\band\b", re.I)
_TOTAL = re.compile(r"\b(?:total|sum|in all)\b", re.I)
_CHANGE = re.compile(
    r"\b(?:up|down|from|to|by|rose|fell|raised|cut|larger|smaller|safer|more|less|than)\b", re.I
)


def _lists(text: str, seen: set[int]) -> Iterator[tuple[int, str, bool]]:
    """Each list of weights, and whether it names only a part of the whole."""
    lines = text.split("\n")
    for n, line in enumerate(lines, 1):
        if n in seen or not (label := _LISTED.search(line)):
            continue
        rest = line[label.end() :]
        if rest.strip():
            end = _SENTENCE_END.search(rest)
            items = _joined(_BETWEEN.split(rest[: end.start()] if end else rest))
        else:
            items = list(takewhile(str.strip, lines[n:]))
        items = [p for p in items if not _TOTAL.search(p)]
        # "The portfolio has 12% in cash" does not promise the whole.
        part = (
            label[0][-1] != ":"
            or bool(_A_PART.search(line))
            or any(_A_PART.search(p) for p in items)
        )
        items = [p for p in items if _SINGLE.search(p) or not _A_PART.search(p)]
        # One part with no weight, two of them or a change: this is another kind of sentence.
        if all(len(_SINGLE.findall(p)) == 1 and not _CHANGE.search(p) for p in items):
            yield n, ", ".join(items), part


def _joined(parts: list[str]) -> list[str]:
    """ "small and mid caps 50%" is one part: a name without a weight belongs to the next."""
    found, open_ = [], ""
    for p in filter(str.strip, parts):
        open_ = f"{open_} {p}"
        if _SINGLE.search(p):
            found.append(open_)
            open_ = ""
    return found + ([open_] if open_ else [])


def weights(text: str, _: date) -> Iterator[Slip]:
    plain = text.replace("–", "-").replace("—", "-")
    held = [(line, part, False) for line, part in _sections(plain)]
    seen = {n for start, part, _ in held for n in range(start, start + part.count("\n") + 2)}
    for line, part, some in [*held, *_lists(plain, seen)]:
        ranges = [(float(a), float(b)) for a, b in _RANGE.findall(part)]
        single = [float(v) for v in _SINGLE.findall(_RANGE.sub(" ", part))]
        if len(ranges) + len(single) < 2:
            continue
        low = sum(a for a, _ in ranges) + sum(single)
        high = sum(b for _, b in ranges) + sum(single)
        if low > 100.5 or (high < 99.5 and not some):
            total = f"{low:g}%" if low == high else f"{low:g}% to {high:g}%"
            yield Slip("WARNING", "allocations", line, f"the weights add up to {total}, not 100%")


# Units

_THING = re.compile(
    r"\b(gold|silver|oil|crude|wti|spy|spx|vix|gld|gc|tlt|slv|uso|cl|si|nifty|sensex|banknifty)\b",
    re.I,
)
_MOVED = re.compile(
    r"\b(moved|rose|fell|dropped|gained|lost|up|down|changed|increased|decreased)\b", re.I
)
_UNIT = re.compile(r"\$\d|₹\s*\d|\bRs\.?\s*\d|\d\s*(?:%|bps?\b|points?\b|per ?cent)", re.I)
_YIELD, _PERCENT, _BASIS = (re.compile(p, re.I) for p in (r"yield|rate", r"\d%", r"\d\s{0,9}bp"))
_LAKH, _MILLION = (
    re.compile(rf"\d\s*(?:{w})\b", re.I) for w in ("lakhs?|crores?|cr", "millions?|mn|billions?|bn")
)


def units(text: str, _: date) -> Iterator[Slip]:
    lines = text.split("\n")
    if _BASIS.search(text) and any(
        _PERCENT.search(one, said.end()) for one in lines if (said := _YIELD.search(one))
    ):
        yield Slip("INFO", "units", None, "rates are given in basis points and in percent")
    if _LAKH.search(text) and _MILLION.search(text):
        yield Slip("INFO", "units", None, "lakh or crore and million or billion are both used")
    for n, line in enumerate(lines, 1):
        moved = _THING.search(line) and _MOVED.search(line) and re.search(r"\b\d", line)
        if moved and not _UNIT.search(line):
            yield Slip("WARNING", "units", n, f"a move without a unit: {line.strip()[:120]}")


CHECKS: tuple[Callable[[str, date], Iterator[Slip]], ...] = (
    price_scale, notation, weekdays, weights, units,
)  # fmt: skip
_ORDER = ("ERROR", "WARNING", "INFO")


def check(text: str, written: date | None = None) -> list[Slip]:
    on = written or written_on(text)
    found = [slip for one in CHECKS for slip in one(text, on)]
    return sorted(found, key=lambda s: (_ORDER.index(s.level), s.line or 0))


def _lines(text: str) -> Callable[[int], int]:
    """Gives the number of the line of a place in the text."""
    ends = [found.start() for found in re.finditer("\n", text)]
    return lambda at: bisect_left(ends, at) + 1

"""Periods, measures and companies as people write them in financial texts."""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

MARCH = 3
_LONGEST = 500
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_G = r"\s{1,3}"
_DATE = (
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[ -]{_MONTH},?[ -]\d{{4}}"
    rf"|{_MONTH}{_G}\d{{1,2}}(?:st|nd|rd|th)?,?{_G}\d{{4}})"
)
_SPAN = (
    r"(?:(?:twelve|12) months|(?:nine|9) months|(?:six|6) months|(?:three|3) months"
    r"|half[- ]year|year|quarter)"
)
_YEAR = r"'?(?:\d{4}\s?[-–/]\s?\d{2,4}|\d{4}|\d{2})\b"
_FY = rf"(?:FY|fiscal(?:{_G}year)?|financial{_G}year|वित्त वर्ष)"
_PERIOD = re.compile(
    rf"(?P<span>{_SPAN}){_G}(?:that{_G})?end(?:ed|ing){_G}(?:on{_G})?"
    rf"(?P<end>{_DATE}|{_MONTH}{_G}\d{{4}})"
    rf"|\b(?P<part>Q[1-4]|[1-4]Q|H[12]|[12]H|9M)[\s,-]{{0,3}}(?:of{_G})?FY\s?(?P<partyear>{_YEAR})"
    rf"|\b(?P<nth>first|second|third|fourth|last){_G}(?P<size>quarter|half){_G}of{_G}(?:the{_G})?"
    rf"(?:FY|fiscal(?:{_G}year)?|financial{_G}year)\s{{0,3}}(?P<nthyear>{_YEAR})"
    rf"|(?<!\w){_FY}\s{{0,3}}(?P<year>{_YEAR})"
    rf"|\b(?P<day>{_DATE})\b"
    rf"|\b(?P<month>{_MONTH}(?:['’]?{_G}|-)\d{{4}}|{_MONTH}[-'’]\s?\d{{2}})\b"
    r"|\b(?P<pair>20\d\d\s?[-–/]\s?\d{2})\b"
    r"|(?<![₹$\d.,])\b(?P<alone>(?:19|20)\d\d)\b(?!\s?[\d.,]{0,20}\s?(?:crore|lakh|million|billion"
    r"|cr\b|%))",
    re.I,
)
_SPANS = {
    "year": "FY", "twelve months": "FY", "half year": "H", "six months": "H",
    "nine months": "9M", "12 months": "FY", "6 months": "H", "9 months": "9M", "3 months": "Q",
    "quarter": "Q", "three months": "Q",
}  # fmt: skip


@dataclass(frozen=True)
class Period:
    """FY2025, Q1 FY2026, H1 FY2026, 9M FY2025, a day, a month or a calendar year."""

    kind: str
    year: int
    day: date | None = None

    def __str__(self) -> str:
        if self.kind == "day":
            return str(self.day)
        if self.kind == "month":
            return f"{self.day:%Y-%m}"
        if self.kind == "calendar":
            return str(self.year)
        return f"FY{self.year}" if self.kind == "FY" else f"{self.kind} FY{self.year}"

    def last_day(self, year_ends: int = MARCH) -> date | None:
        if self.kind == "day":
            return self.day
        done = {"FY": 12, "Q1": 3, "Q2": 6, "Q3": 9, "Q4": 12, "H1": 6, "H2": 12, "9M": 9}
        if self.kind not in done:
            return None
        months = self.year * 12 + year_ends - 1 - (12 - done[self.kind])
        year, month = divmod(months, 12)
        return date(year, month + 1, calendar.monthrange(year, month + 1)[1])


def periods(text: str, year_ends: int = MARCH) -> Iterator[tuple[int, int, Period]]:
    for m in _PERIOD.finditer(text):
        if found := _period(m, year_ends):
            yield m.start(), m.end(), found


def period(text: str, year_ends: int = MARCH) -> Period | None:
    return next((p for _, _, p in periods(text, year_ends)), None)


def _period(m: re.Match, year_ends: int) -> Period | None:
    if m["span"]:
        return _ended(" ".join(m["span"].lower().replace("-", " ").split()), m["end"], year_ends)
    if m["part"]:
        part = m["part"].upper()
        part = part if part == "9M" or part[0] in "QH" else part[::-1]
        return Period(part, _year(m["partyear"]))
    if m["nth"]:
        quarter = m["size"].lower() == "quarter"
        nth = ("first", "second", "third", "fourth").index(m["nth"].lower()) if (
            m["nth"].lower() != "last") else 3 if quarter else 1  # fmt: skip
        return Period(f"{'Q' if quarter else 'H'}{nth + 1}", _year(m["nthyear"]))
    if m["year"] or m["pair"]:
        return Period("FY", _year(m["year"] or m["pair"]))
    if m["day"] or m["month"]:
        day = _day(m["day"] or m["month"])
        return day and Period("day" if m["day"] else "month", day.year, day)
    return Period("calendar", int(m["alone"]))


def _year(text: str) -> int:
    """The year in which it ends: 2024-25 and 25 are both 2025."""
    parts = re.findall(r"\d+", text)
    year = int(parts[-1])
    return year if year > 99 else 2000 + year


def _day(text: str) -> date | None:
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
        if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text):
            return date(int(m[3]), int(m[2]), int(m[1]))
        month = _MONTHS.index(re.search(r"[A-Za-z]{3}", text)[0].lower()) + 1
        numbers = [int(x) for x in re.findall(r"\d+", text)]
        year = numbers[-1] if numbers[-1] > 99 else 2000 + numbers[-1]
        day = numbers[0] if len(numbers) > 1 else calendar.monthrange(year, month)[1]
        return date(year, month, day)
    except ValueError:
        return None


def _ended(span: str, end: str, year_ends: int) -> Period | None:
    day = _day(end)
    if day is None:
        return None
    # How many months of the financial year are over on that day.
    over = (day.month - year_ends - 1) % 12 + 1
    year = day.year + (day.month > year_ends)
    kind = _SPANS[span]
    fits = {"FY": 12, "9M": 9}.get(kind)
    if fits:
        return Period(kind, year) if over == fits else None
    size = 3 if kind == "Q" else 6
    return Period(f"{kind}{over // size}", year) if over % size == 0 else None


# Measures

MEASURES = {
    "revenue": "(?:total )?revenue from operations"
    "|revenues?|net sales|sales|turnover|top ?line|राजस्व",
    "total revenue": "total revenues?",
    "total income": "total income",
    "other income": "other income", "interest income": "interest income|finance income",
    "net interest income": "net interest income|nii",
    "net profit": "net profits?|net loss(?:es)?|net income|(?:net )?(?:profits?|loss) after tax"
    "|pat|net earnings|bottom ?line|(?:net )?(?:profit|loss) for the (?:year|period|quarter)"
    "|loss(?:es)?|lost"
    "|profits?|शुद्ध लाभ|शुद्ध मुनाफा|मुनाफा|शुद्ध घाटा|घाटा",
    "profit before tax": "(?:profits?|loss) before tax|pbt",
    "gross profit": "gross (?:profits?|loss)",
    "operating profit": "operating (?:profits?|loss)", "operating income": "operating income",
    "ebit": "ebit", "ebitda": "ebitda",
    "ebitda margin": "ebitda margins?",
    "operating margin": "operating (?:profit )?margins?|opm", "ebit margin": "ebit margins?",
    "net margin": "net (?:profit )?margins?|npm|pat margins?",
    "gross margin": "gross (?:profit )?margins?",
    "eps": "eps|(?:earnings|loss) per share",
    "basic eps": "basic eps|basic (?:earnings|loss) per share",
    "diluted eps": "diluted eps|diluted (?:earnings|loss) per share",
    "total debt": "total debt|gross debt|total borrowings?|borrowings?|debt",
    "net debt": "net debt",
    "debt to equity": "debt[- ]to[- ]equity(?: ratio)?|debt/equity(?: ratio)?|d/e(?: ratio)?",
    "cash": "cash and cash equivalents|cash and equivalents|cash balance|cash",
    "operating cash flow": "(?:net )?cash flows? from operati(?:ons|ng activities)"
    "|operating cash flows?|cfo",
    "free cash flow": "free cash flows?|fcf",
    "capital expenditure": "capital expenditures?|capex",
    "total assets": "total assets", "assets": "assets", "liabilities": "(?:total )?liabilities",
    "equity": "shareholders'? (?:equity|funds)|net worth",
    "inventory": "inventor(?:y|ies)",
    "receivables": "trade receivables|receivables",
    "roe": "return on equity|roe",
    "roce": "return on capital employed|roce",
    "roa": "return on assets|roa",
    "p/e": "price[- ]to[- ]earnings(?: ratio)?|p/?e ratio|p/e|pe",
    "p/b": "price[- ]to[- ]book(?: ratio)?|p/?b ratio|p/b",
    "dividend per share": "dividends? per share|dps|dividends?",
    "final dividend": "final dividends?(?: per share)?",
    "interim dividend": "interim dividends?(?: per share)?",
    "dividend yield": "dividend yield",
    "book value": "book value per share|book value",
    "market value": "market capitali[sz]ation|market cap|m-?cap",
    "price": "share price|stock price|closing price|price",
    "promoter holding": "promoters?'? (?:share)?holding|promoter stake",
    "pledged shares": "pledged shares|promoter pledge|pledge",
    # Things a text may mix up with the ones above.
    "order book": "order ?book|order backlog", "order inflow": "order inflows?|orders",
    "tax": "tax expenses?|tax", "interest": "interest(?: costs?| expenses?)?|finance costs?",
    "depreciation": "depreciation", "imports": "imports?",
    "expenses": "total expenses|expenses", "operating expenses": "operating expenses|opex",
    "costs": "costs?", "exports": "exports?", "provisions": "provisions?",
    "gross npa": "gross npas?|gnpas?", "net npa": "net npas?|nnpas?", "npa": "npas?",
    "gross npa ratio": "(?:gross npas?|gnpas?) ratio", "npa ratio": "npas? ratio",
    "net npa ratio": "(?:net npas?|nnpas?) ratio",
    "provision coverage": "provision coverage(?: ratio)?|pcr",
    "capital adequacy": "capital adequacy(?: ratio)?|crar", "casa ratio": "casa ratio",
    "gross advances": "gross advances", "net advances": "net advances", "advances": "advances",
    "deposits": "(?:total )?deposits",
    "volume": "volumes?|units sold", "market share": "market share",
    "headcount": "employees|headcount|staff", "customers": "customers", "users": "users",
    "enterprise value": "enterprise value|ev", "ev/ebitda": "ev/ebitda", "valuation": "valuation",
    "margin": "margins?", "growth rate": "cagr",
}  # fmt: skip
WIDER = {
    "revenue": ("total revenue",), "eps": ("basic eps", "diluted eps"),
    "total assets": ("assets",), "assets": ("total assets",),
    "dividend per share": ("final dividend",), "npa": ("gross npa", "net npa"),
    "npa ratio": ("gross npa ratio", "net npa ratio"),
}  # fmt: skip
"""Used only when the file does not have the first one. If these differ, nothing is proven."""
_NAMES = {f"m{i}": name for i, name in enumerate(MEASURES)}
_ORDER = sorted(
    (
        (word, key)
        for key, name in _NAMES.items()
        for word in re.split(r"\|(?![^()]{0,99}\))", MEASURES[name])
    ),
    key=lambda x: -len(x[0]),
)  # fmt: skip
_MEASURE = re.compile(
    r"(?<![\w/\u0900-\u097F])(?=[A-Za-z\u0900-\u097F])(?:"
    + "|".join(f"(?P<{k}_{i}>{w.replace(' ', _G)})" for i, (w, k) in enumerate(_ORDER))
    + r")(?![\w/\u0900-\u097F])",
    re.I,
)
STOCKS = {
    "total debt", "net debt", "debt to equity", "cash", "total assets", "assets", "liabilities",
    "equity", "inventory", "receivables",
    "book value", "market value", "price", "promoter holding", "pledged shares", "p/e", "p/b",
    "order book", "gross npa", "net npa", "npa", "headcount", "gross npa ratio",
    "net npa ratio", "npa ratio", "provision coverage", "capital adequacy", "casa ratio",
    "gross advances", "net advances", "advances", "deposits",
}  # fmt: skip
"""Counted on one day, so the last day of a year and the year itself mean the same."""
SIGNED = {
    "net profit", "profit before tax", "gross profit", "operating profit", "eps", "basic eps",
    "diluted eps",
}  # fmt: skip
"""A loss is the same measure with a minus."""
SHARE_OF = {"gross npa": "gross npa ratio", "net npa": "net npa ratio", "npa": "npa ratio"}
"""Banks write one name for the amount and for the share. The percent sign tells them apart."""
LOSS = re.compile(r"\b(?:loss(?:es)?|lost)\b|घाटा", re.I)


def measures(text: str, extra: Iterable[str] = ()) -> list[tuple[int, int, str]]:
    """Where a measure is named. `extra` holds the labels only this file uses, in small letters.
    The longest name wins."""
    small = text.lower()
    own = [e for e in extra if e and e in small]
    found = [
        (m.start(), m.end(), name) for name in own
        for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I)
    ]  # fmt: skip
    found += [(m.start(), m.end(), _NAMES[m.lastgroup.split("_")[0]])
              for m in _MEASURE.finditer(text)]  # fmt: skip
    kept: list[tuple[int, int, str]] = []
    for a, b, name in sorted(found, key=lambda x: x[0] - x[1]):
        if not any(x < b and a < y for x, y, _ in kept):
            kept.append((a, b, name))
    return sorted(kept)


def measure(text: str) -> str:
    """One name for the same thing: turnover and sales are revenue."""
    text = " ".join(text[:_LONGEST].lower().split())
    base = re.sub(r"\s?\b(?:growth|change)$|^growth (?:in|of)\s?", "", text)
    m = _MEASURE.fullmatch(base)
    name = _NAMES[m.lastgroup.split("_")[0]] if m else base
    return f"{name} growth" if base != text else name


# Companies

_NEAR = 20
_SUFFIX = re.compile(
    r"[\s,]{1,3}(?:ltd|limited|inc|corp|corporation|plc|company|co|llc|pvt|private)\.?$", re.I
)
# Words that may stand first in a sentence or in capitals and still name no company.
_COMMON = """
the a an in on at for from to of by with as and or but it its this that these those they their he
she we our i you see page note table source total net gross both each all however meanwhile overall
while although though after before during since when if because also then here there management
shares stock stocks margins growth year quarter half fiscal financial consolidated standalone india
indian us usa u.s global rs inr usd nse bse sebi rbi january february march april may june july
august september october november december jan feb mar apr jun jul aug sep oct nov dec fy per
compared against no not what which about around over under nearly more less first second third last
next one two three four five report reports annual results board respectively earlier later
"""
NOT_NAMES = frozenset(_COMMON.split())
_CAPITAL = re.compile(
    r"[A-Z][\w&-]{0,40}(?:\.(?=\w)\w{1,40}){0,9}(?:\s{1,3}(?:of\s{1,3})?[A-Z][\w&-]{0,40}){0,12}"
)
_SUBJECT = re.compile(
    r"\s{0,3}(?:['’]s?\b|['’](?=\s)|(?:has|had|have|made|reported|posted|earned|paid|was|were|is"
    r"|are|sells?|sold|trades?|saw|recorded|grew|rose|fell|did|does|declined|increased|decreased|generated|holds?|"
    r"owns?|spent|booked|clocked|delivered|registered|stood|will|expects?)\b)"
)
_AFTER = re.compile(r"\b(?:of|by|at|and|than|for|against|versus|vs|to|unlike|like)\s{1,3}$", re.I)


def short_name(name: str) -> str:
    while (cut := _SUFFIX.sub("", name)) != name:
        name = cut
    return name


def companies(
    text: str, names: dict[str, str], taken: list[tuple[int, int]]
) -> list[tuple[int, int, str]]:
    """Where a company is named. One that is not in `names` comes back as an empty text."""
    found = []
    for alias in sorted(names, key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", text, re.I):
            if any(a < m.end() and m.start() < b for a, b, _ in found):
                continue
            found.append((m.start(), m.end(), names[alias]))
    known = [(a, b) for a, b, _ in found]
    for m in _CAPITAL.finditer(text):
        for start, end in _pieces(m, [*known, *taken]):
            word = text[start:end]
            if all(w.lower().strip(".") in NOT_NAMES or len(w) < 2 for w in word.split()):
                continue
            beside = next((x for x in found if x[1] + 1 == start or end + 1 == x[0]), None)
            if beside and _SUFFIX.fullmatch(f" {word}"):
                continue
            if beside:
                # "Alpha Motors Finance" is another company than Alpha Motors.
                found.remove(beside)
                found.append((min(start, beside[0]), max(end, beside[1]), ""))
            elif _SUBJECT.match(text, end) or _AFTER.search(text[max(0, start - _NEAR) : start]):
                found.append((start, end, ""))
    return sorted(found)


def _pieces(m: re.Match, taken: list[tuple[int, int]]) -> Iterator[tuple[int, int]]:
    """The parts of a run of capital words that are nothing else yet."""
    start = None
    end = m.start()
    for w in re.finditer(r"\S{1,99}", m[0]):
        a, b = m.start() + w.start(), m.start() + w.end()
        other = any(x < b and a < y for x, y in taken)
        if other or (start is None and w[0].lower().strip(".") in NOT_NAMES):
            if start is not None:
                yield start, end
            start = None
            continue
        start = a if start is None else start
        end = b
    if start is not None:
        yield start, end

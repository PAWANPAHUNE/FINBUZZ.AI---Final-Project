"""Figures a person types from a report, one on each line."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from finbuzz.files import finance_words as words

NAMES = {
    "revenue": "revenue", "sales": "revenue", "gross profit": "gross_profit", "ebitda": "ebitda",
    "ebit": "ebit", "operating profit": "ebit", "interest": "interest_expense",
    "net profit": "net_profit", "total assets": "total_assets",
    "current assets": "current_assets", "current liabilities": "current_liabilities",
    "inventory": "inventory", "receivables": "receivables", "total debt": "total_debt",
    "cash": "cash", "equity": "equity", "shares": "shares",
    "operating cash flow": "operating_cash_flow", "capital expenditure": "capex",
    "free cash flow": "free_cash_flow", "retained earnings": "retained_earnings",
    "total liabilities": "total_liabilities", "fixed assets": "net_ppe",
    "selling and office costs": "sga", "depreciation": "depreciation",
    "long-term debt": "long_term_debt",
}  # fmt: skip
TITLES = {code: title for title, code in reversed(NAMES.items())}
"""How each figure is called on the page."""
HELP = (
    "Figures you read in the report yourself, for those the data does not have. One on each line, "
    "as: retained earnings, FY2025, 1200 crore. Names: " + ", ".join(NAMES)
)
_TIMES = {"crore": 10**7, "cr": 10**7, "lakh": 10**5, "million": 10**6, "billion": 10**9, "": 1}
_LINE = re.compile(
    r"^\s*(?P<name>[a-z -]+?)\s*[,:;]\s*(?P<year>[^,:;]+?)\s*[,:;]"
    r"\s*(?P<minus>-?)\s*"
    r"(?:₹|rs\.?)?\s*(?P<value>(?:\d+|[1-9]\d?(?:,\d{2})*,\d{3}|[1-9]\d{0,2}(?:,\d{3})+)"
    r"(?:\.\d+)?)\s*"
    r"(?P<unit>crore|cr|lakh|million|billion|)\s*$", re.I
)  # fmt: skip


def read(text: str, year_ends: int = 3) -> list[tuple[str, date, Decimal]]:
    """(name, last day of the year, value in single units). A line that is not clear stops it."""
    found = []
    for line in filter(str.strip, text.splitlines()):
        m = _LINE.match(line)
        name = m and NAMES.get(" ".join(m["name"].lower().split()))
        if not m or not name:
            raise ValueError(f"this line is not clear: {line.strip()[:80]}. Write it like: "
                             "retained earnings, FY2025, 1200 crore")  # fmt: skip
        found.append((name, _end(m["year"], year_ends, line), _value(m)))
    return found


def _end(text: str, year_ends: int, line: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        period = words.period(text, year_ends)
    end = period and period.last_day(year_ends)
    if not end or period.kind != "FY":
        raise ValueError(f"the year is not clear in: {line.strip()[:80]}. Write FY2025 for the "
                         "year that ended in March 2025")  # fmt: skip
    return end


def _value(m: re.Match) -> Decimal:
    try:
        value = Decimal(m["value"].replace(",", ""))
    except InvalidOperation:
        raise ValueError(f"the amount is not clear: {m['value']}") from None
    return value * _TIMES[m["unit"].lower()] * (-1 if m["minus"] else 1)

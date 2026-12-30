"""What a promise says in figures, and whether a later figure reached it. No model takes part."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from finbuzz.data.contracts import Figure
from finbuzz.files import finance_words as words
from finbuzz.harness import numbers

FUTURE = re.compile(
    r"\b(?:will|shall|plans?|planned|planning|targets?|targeting|targeted|aims?|aiming|intends?|"
    r"expects?|expecting|expected|guidance|guiding|guide|commit(?:s|ted|ment)?|propose[sd]?|"
    r"on track|going to|would be|should be|should reach|by (?:FY|March|the end|Q[1-4]|H[12]))\b"
    r"|करेंगे|होगा|लक्ष्य|योजना", re.I
)  # fmt: skip
_AT_MOST = re.compile(
    r"\b(?:reduc(?:e|ed|ing|tion)|bring down|lower(?:ed|ing)?|below|under|cut|less than|"
    r"not (?:more|exceed)|at most|within|down to|up to|cap(?:ped)? at)\b", re.I
)  # fmt: skip
_AT_LEAST = re.compile(
    r"\b(?:at least|more than|over|above|exceed|cross(?:ing)?|increase|grow|reach|achieve|"
    r"minimum|upwards of|double)\b", re.I
)  # fmt: skip
_GROWTH = re.compile(r"\b(?:grow(?:th|ing)?|increase|rise)\b", re.I)
MEASURES = {
    "revenue": "revenue", "total revenue": "revenue", "net profit": "net_profit",
    "ebitda": "ebitda", "total debt": "total_debt", "capital expenditure": "capex",
    "operating cash flow": "operating_cash_flow", "free cash flow": "free_cash_flow", "eps": "eps",
    "cash": "cash",
}  # fmt: skip
"""Measures of a text that the company figures of Finbuzz have too."""
MARGINS = {"ebitda margin": "ebitda", "net margin": "net_profit", "ebit margin": "ebit",
           "operating margin": "ebit"}  # fmt: skip


@dataclass(frozen=True)
class Target:
    due_on: date | None = None
    measure: str = ""
    aim: Literal["", "level", "growth", "margin"] = ""
    at_most: bool = False
    value: Decimal | None = None
    step: Decimal | None = None


def read(quote: str, year_ends: int = 3) -> Target:
    """Only what is beyond doubt: one measure, one amount, one period. Else that part is empty."""
    spans = list(words.periods(quote, year_ends))
    ends = {p.last_day(year_ends) or p.day for _, _, p in spans if p.kind != "calendar"} - {None}
    due = ends.pop() if len(ends) == 1 else None
    rest = list(quote)
    for a, b, _ in spans:
        rest[a:b] = " " * (b - a)
    amounts = [n for n in numbers.find("".join(rest)) if not n.plain]
    named = {name for _, _, name in words.measures(quote)} - {"growth rate"}
    if len(amounts) != 1 or len(named) != 1:
        return Target(due)
    [amount], [measure] = amounts, named
    percent = len(amount.also) > 1
    down, up = bool(_AT_MOST.search(quote)), bool(_AT_LEAST.search(quote))
    aim = ""
    if percent and measure in MARGINS:
        aim = "margin"
    elif percent and measure in MEASURES and _GROWTH.search(quote) and not down:
        aim = "growth"
    elif not percent and measure in MEASURES:
        aim = "level"
    if not aim or (down and up):
        return Target(due, measure)
    value, step = (amount.value * amount.also[-1], amount.step * amount.also[-1]) if (
        percent and len(amount.also) == 3) else (amount.value, amount.step)  # fmt: skip
    return Target(due, measure, aim, down, value, step)


def needed(measure: str, aim: str) -> list[str]:
    """The names of the company figures that judge it."""
    if aim == "margin":
        return [MARGINS[measure], "revenue"]
    return [MEASURES[measure]] if aim else []


def reached(target: Target, figures: Sequence[Figure]) -> Decimal | None:
    """The same measure as it later came out, for the year that ends on the promised day."""
    held = {(f.name, f.period_end): f for f in figures if f.period == "year"}
    names = needed(target.measure, target.aim)
    end = target.due_on
    if not names or end is None or (names[0], end) not in held:
        return None
    first = Decimal(str(held[names[0], end].value))
    if target.aim == "level":
        # Some sources write money that is spent with a minus.
        return abs(first) if names[0] == "capex" else first
    if target.aim == "margin":
        whole = held.get(("revenue", end))
        return first / Decimal(str(whole.value)) * 100 if whole and whole.value > 0 else None
    before = next(
        (f for (n, day), f in held.items()
         if n == names[0] and 358 <= (end - day).days <= 373 and f.value > 0), None
    )  # fmt: skip
    return (first / Decimal(str(before.value)) - 1) * 100 if before else None


def met(target: Target, value: Decimal) -> bool:
    """A figure that rounds to the promised one counts as reaching it."""
    near = (target.step or Decimal(0)) / 2
    if target.at_most:
        return value <= target.value + near
    return value >= target.value - near

"""Numbers and lines as people write them.

"5,00,000", "500,000", "₹5 lakh", "5L", "1.5 cr" and "50k" are numbers. A comma inside a number is
only believed where it stands as in India or in the west. In "INFY, 100,1450" it stands in neither
way, so a space is missing and these are two numbers. "INFY, 10,500" can be 10,500 or 10 and 500:
`readings` gives both, and whoever asked for the line refuses it when both make sense.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

TIMES = {
    "k": 10**3, "thousand": 10**3, "l": 10**5, "lac": 10**5, "lacs": 10**5, "lakh": 10**5,
    "lakhs": 10**5, "million": 10**6, "mn": 10**6, "cr": 10**7, "crore": 10**7, "crores": 10**7,
}  # fmt: skip
GROUPED = re.compile(r"[1-9]\d?(?:,\d{2})*,\d{3}|[1-9]\d{0,2}(?:,\d{3})+")
"""5,00,000 or 500,000."""
_SIGN = r"[+-]?\s*(?:₹|\$|rs\.?|inr|usd)?\s*[+-]?\s*"
_DIGITS = rf"(?:{GROUPED.pattern}|\d+)?(?:\.\d+)?"
_NUMBER = re.compile(
    rf"(?P<sign>{_SIGN})(?P<digits>{_DIGITS})\s*(?P<unit>[a-z]*\.?)(?:/-)?", re.IGNORECASE
)
_NAMED = re.compile(r"[A-Za-z][A-Za-z0-9_ ]{0,40}?\s*[:=]\s*")
_LEADING_ZERO = re.compile(r"0\d")
MOST_COMMAS, MOST_WAYS = 400, 64


def number(text: str) -> Decimal | None:
    """None when this is no number, or one with a comma in a strange place."""
    found = _NUMBER.fullmatch(text.strip())
    if not found or not found["digits"]:
        return None
    unit = found["unit"].lower().rstrip(".")
    if unit and unit not in TIMES:
        return None
    try:
        value = Decimal(found["digits"].replace(",", ""))
    except InvalidOperation:
        return None
    if unit:
        value = (value * TIMES[unit]).normalize()
    return -value if found["sign"].count("-") % 2 else value


def plain(value: Decimal) -> str:
    """2500000, never 2.5E+6."""
    return f"{value:f}"


def readings(line: str) -> list[list[str]]:
    """The ways to cut a line at its commas, the ones with fewer cells first. A comma with a space
    behind it always ends a cell; another one may also stand inside a number. More than MOST_WAYS
    of them mean that there are still others."""
    pieces = line.split(",")
    if len(pieces) > MOST_COMMAS:
        return [[p.strip() for p in pieces]]
    ways: list[list[list[str]]] = [[] for _ in range(len(pieces) + 1)]
    ways[len(pieces)] = [[]]
    for start in range(len(pieces) - 1, -1, -1):
        found = []
        for end in range(len(pieces), start, -1):
            cell = ",".join(pieces[start:end])
            if _one_cell(cell, end - start, start > 0 and pieces[start - 1][-1:].isdigit()):
                found += [[cell.strip(), *rest] for rest in ways[end]]
        ways[start] = sorted(found, key=len)[: MOST_WAYS + 1]
    # Every comma as an end is still better than no way at all: the reader then says what is wrong.
    return ways[0] or [[p.strip() for p in pieces]]


def _one_cell(cell: str, pieces: int, after_a_digit: bool) -> bool:
    if after_a_digit and _LEADING_ZERO.match(cell):
        return False  # "00" is no number of its own, so the comma before it stood inside one.
    if pieces == 1:
        return True
    if re.search(r",\s", cell):
        return False
    named = _NAMED.match(cell.strip())
    text = cell.strip()[named.end() :] if named else cell
    return number(text) is not None


def shown(ways: list[list[str]]) -> str:
    """Both readings, for the person who has to choose."""
    return " or ".join(f"“{' | '.join(way)}”" for way in ways[:2])

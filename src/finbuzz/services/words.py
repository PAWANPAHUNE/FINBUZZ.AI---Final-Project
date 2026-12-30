"""Figures as people in India write them, and texts without signs that nobody sees."""

from __future__ import annotations

import math
import re
import unicodedata

YEARS = range(1900, 2101)
# What is counted one by one: 1 day, 2 days. "1 times" stays, because a ratio is no count.
_ONES = frozenset(
    ["days", "months", "years", "minutes", "shares", "units", "holdings", "contracts"]
)
_HIDING = frozenset(["Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp", "Zs"])
# Letters and marks that Unicode does not call hidden, but that nobody sees.
_BLANK = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufe00-\ufe0f\U000e0100-\U000e01ef]"
)


def show(value: object, unit: str = "") -> str:
    """A figure as people in India write it."""
    if value is None:
        return "not known"
    if isinstance(value, bool):
        return "yes" if value else "no"
    # Without a unit a text is a name or a code, and such a whole number is a year.
    if not unit and (isinstance(value, str) or (isinstance(value, int) and value in YEARS)):
        return str(value)
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        # "no limit" and "none" are words and take no unit.
        return f"{value} {unit}".strip() if re.search(r"\d", str(value)) else str(value)
    if not math.isfinite(number):
        return "not known"
    shown = grouped(number, 0 if number == int(number) else 2)
    if unit == "INR":
        return f"-₹{shown[1:]}" if shown.startswith("-") else f"₹{shown}"
    if unit == "USD":
        return f"-${abs(number):,.2f}" if number < 0 else f"${number:,.2f}"
    if unit.endswith(" INR"):
        # "crore INR" is ₹428.45 crore.
        return f"{show(number, 'INR')} {unit.removesuffix(' INR')}"
    if abs(number) == 1 and unit in _ONES:
        unit = unit[:-1]
    return f"{shown}%" if unit == "%" else f"{shown} {unit}".strip()


def many(number: int, one: str) -> str:
    """1 open trade, 2 open trades."""
    return f"{number} {one}" + ("" if number == 1 else "s")


_WESTERN = re.compile(r"(?<![^\W\d])((?:₹|Rs\.?)\s?-?)(\d{1,3}(?:,\d{3})+)(?![\d,]*,?\d)")


def indian(text: str) -> str:
    """Rupees with the commas of India: ₹1,043,391 is ₹10,43,391. The digits stay the same."""
    return _WESTERN.sub(lambda m: m[1] + grouped(int(m[2].replace(",", "")), 0), text)


def grouped(number: float, places: int) -> str:
    """12,34,567.80"""
    whole, _, part = f"{abs(number):.{places}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    text = f"{head},{tail}" if head else tail
    sign = "-" if number < 0 and float(f"{number:.{places}f}") != 0 else ""
    return sign + text + (f".{part}" if part else "")


def signs(text: object) -> str:
    """Signs that hide, or that turn the reading direction, are shown by their number. What you
    read is then what is there."""
    return "".join(f"[U+{ord(c):04X}]" if _hides(c) else c for c in str(text))


def exact(value: object) -> str:
    """The same, with visible line breaks. For values that you say yes to."""
    lines = str(value).replace("\r\n", "\n").split("\n")
    return "↵ ".join(signs(line).replace("\t", "[U+0009]") for line in lines)


def _hides(sign: str) -> bool:
    if sign in "\n\t ":
        return False
    return unicodedata.category(sign) in _HIDING or bool(_BLANK.match(sign))

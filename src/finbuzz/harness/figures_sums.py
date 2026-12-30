"""How a saved figure is written, and the sums that code may make from saved figures."""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal, localcontext

from finbuzz.files import finance_words as words
from finbuzz.files import units
from finbuzz.harness.proof_known import Known

_SIGNS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
_WESTERN = ("million", "billion", "trillion")
_PLACES = 60
"""Digits kept while calculating: more than any amount has."""
_MOST_DECIMALS = 6
_OF_A_YEAR = {"FY": 12, "9M": 9, "Q": 3, "H": 6}


class NoSense(ValueError):
    """Why two figures cannot be put into this sum, in fixed words."""


def shown(value: Decimal, unit: str, currency: str) -> str:
    """With its unit and with exactly the decimals it was saved with."""
    minus = "-" if value < 0 else ""
    western = unit in _WESTERN or currency not in ("", "INR")
    digits = _grouped(abs(value), western)
    if unit in ("%", "percent"):
        return f"{minus}{digits}%"
    if unit == "x":
        return f"{minus}{digits}x"
    money = _SIGNS.get(currency, f"{currency} " if currency else "")
    return f"{minus}{money}{digits} {unit}".strip()


def _grouped(value: Decimal, western: bool) -> str:
    whole, _, part = format(value, "f").partition(".")
    size = 3 if western else 2
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(rf"(?<=\d)(?=(?:\d{{{size}}})+$)", ",", head)
    return (f"{head},{tail}" if head else tail) + (f".{part}" if part else "")


def signed(value: Decimal, unit: str, currency: str) -> str:
    return ("+" if value > 0 else "") + shown(value, unit, currency)


def growth(new: Known, old: Known, year_ends: int) -> tuple[Decimal, str]:
    _need_one_base(new, old)
    _need_later(new, old, year_ends)
    if new.kind == "%":
        raise NoSense("two percentages have a difference in percentage points and no growth")
    if old.value <= 0 or new.value < 0:
        raise NoSense("growth from or to a loss or from zero says nothing. Use the difference")
    with localcontext(prec=_PLACES):
        change = _rounded((new.full - old.full) / old.full * 100)
    return change, signed(change, "%", "")


def difference(a: Known, b: Known, year_ends: int) -> tuple[Decimal, str]:
    _need_one_base(a, b, same_measure=a.period != b.period)
    if a.period != b.period:
        _need_later(a, b, year_ends)
    with localcontext(prec=_PLACES):
        change = (a.full - b.full) / units.TIMES.get(a.unit, 1)
    unit = " percentage points" if a.kind == "%" else a.unit
    if a.kind == "%":
        sign = "+" if change > 0 else "-" if change < 0 else ""
        return change, f"{sign}{_grouped(abs(change), False)}{unit}"
    return change, signed(change, unit, a.currency)


def share(part: Known, whole: Known, _: int) -> tuple[Decimal, str]:
    _need_one_base(part, whole, same_measure=False)
    if part.period != whole.period:
        raise NoSense("the two figures are of different periods")
    if part.kind != "amount" or not part.currency:
        raise NoSense("only an amount of money can be a share of another one")
    if part.value < 0 or whole.value <= 0:
        raise NoSense("there is no share of a loss, or of nothing")
    with localcontext(prec=_PLACES):
        found = _rounded(part.full / whole.full * 100)
    return found, shown(found, "%", "")


SUMS: dict[str, tuple[Callable[[Known, Known, int], tuple[Decimal, str]], str]] = {
    "growth": (growth, "({0} − {1}) ÷ {1}"),
    "difference": (difference, "{0} − {1}"),
    "share": (share, "{0} ÷ {1}"),
}


def _rounded(value: Decimal) -> Decimal:
    """To one decimal, or to the first ones that show that it is not zero."""
    for places in range(1, _MOST_DECIMALS + 1):
        found = value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
        if found or not value:
            return found
    return found


def _need_one_base(a: Known, b: Known, *, same_measure: bool = True) -> None:
    if a == b:
        raise NoSense("both are the same figure")
    if a.company != b.company:
        raise NoSense("the two figures are of different companies")
    if a.basis != b.basis:
        raise NoSense("one is consolidated and the other is not, or the file does not say so")
    if (a.kind, a.currency) != (b.kind, b.currency):
        raise NoSense("the two figures have different units")
    same = words.measure(a.metric) == words.measure(b.metric) and a.versus == b.versus
    if same_measure and not same:
        raise NoSense("the two figures are different measures of different periods")
    if not same_measure and same:
        raise NoSense("both figures are the same measure")


def _need_later(new: Known, old: Known, year_ends: int) -> None:
    a, b = words.period(new.period, year_ends), words.period(old.period, year_ends)
    if a is None or b is None:
        raise NoSense("the period of a figure is not known")
    if length(a) != length(b):
        raise NoSense("the two periods are not equally long")
    if not is_later(a, b, year_ends):
        raise NoSense("the later figure must stand first")


def length(p: words.Period) -> int | str:
    """In months, or the kind of day it is."""
    return next((n for k, n in _OF_A_YEAR.items() if p.kind.startswith(k)), p.kind)


def is_later(a: words.Period, b: words.Period, year_ends: int) -> bool:
    ends = a.last_day(year_ends) or a.day, b.last_day(year_ends) or b.day
    return ends[0] > ends[1] if None not in ends else a.year > b.year

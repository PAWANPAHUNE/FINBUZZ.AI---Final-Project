"""Which account is which, however its name is written and wherever it was saved from.

A file gives a number that is kept only cut short, so its rows carry a keyed mark of the whole
number beside it. The same mark is made of a number that a person types.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from finbuzz.files import private, store

_NTH = re.compile(r" \(\d{1,3}\)\Z")
"""What tells two accounts that are shown alike apart."""
_SHORT = re.compile(r"(?<![\w.])\.{3}(?=\s?\w)|[*•]{2,}|(?<![a-z])x{3,}", re.I)


@dataclass(frozen=True)
class Who:
    words: str
    """The name without its number."""
    number: str
    """The mark of the whole number. Empty when only a name or a short form is known."""
    ending: str
    short: bool = False
    """Only its end is known."""
    partial: bool = False
    """The number is so short that it may only be an end."""


def who(account: str, account_id: str = "") -> Who:
    shown = private.plain(account)
    if account_id:
        # Only beside a mark is "(2)" sure to be ours and no part of the name.
        return Who("", account_id, private.name_key(_NTH.sub("", shown))[-4:])
    if _SHORT.search(shown):
        nth = _NTH.search(shown)
        end = "".join(c for c in _NTH.sub("", shown) if c.isalnum())[-4:].casefold()
        return Who(nth[0].strip() if nth else "", "", end, short=True)
    number, rest = "", shown
    for start, end in reversed(private.numbers(shown)):
        piece = private.name_key(shown[start:end])
        if len(piece) >= 4 and sum(c.isdigit() for c in piece) >= 2:
            number, rest = piece + number, rest[:start] + " " + rest[end:]
    mark = store.mark(number) if number else ""
    return Who(private.name_key(rest), mark, number[-4:], partial=0 < len(number) <= 4)


def may_be(a: Who, b: Who) -> bool:
    """Could two that are not surely one account be one? Two different names, or two different
    numbers, cannot."""
    if a == b:
        return a.short
    if a.short or b.short:
        short, other = (a, b) if a.short else (b, a)
        return not other.ending or other.ending == short.ending
    if a.number and b.number:
        return a.number == b.number or (a.partial or b.partial) and a.ending == b.ending
    # A name alone and a number alone say nothing about each other. Two names that differ do.
    return any(x.number and not y.number and x.words in ("", y.words) for x, y in ((a, b), (b, a)))


def spellings(named: Iterable[tuple[str, str]]) -> dict[tuple[str, str], tuple[str, str]]:
    """For each name and mark the one way to write its account: the first spelling of it, with the
    mark that belongs to that spelling. Two accounts that would be shown alike get a number."""
    first: dict[Who, str] = {}
    marks: dict[Who, str] = {}
    pairs = list(dict.fromkeys(p for p in named if p[0]))
    for account, account_id in pairs:
        one = who(account, account_id)
        first.setdefault(one, _NTH.sub("", account) if account_id else account)
        marks.setdefault(one, account_id)
    alike: dict[str, list[Who]] = {}
    for one, shown in first.items():
        alike.setdefault(private.name_key(shown), []).append(one)
    for same in alike.values():
        if len(same) > 1:
            for n, one in enumerate(same, 1):
                first[one] = f"{first[one]} ({n})"
    return {(a, i): (first[who(a, i)], marks[who(a, i)]) for a, i in pairs}


def one_spelling(events: Iterable[Any], marks: Mapping[str, str]) -> list[Any]:
    """Trades and events with each account written one way, so that their lots meet."""
    events = list(events)
    names = [a for e in events for a in (e.account, e.to_account)]
    shown = spellings((a, marks.get(a, "")) for a in names)

    def one(a: str) -> str:
        return shown.get((a, marks.get(a, "")), (a, ""))[0]

    return [replace(e, account=one(e.account), to_account=one(e.to_account)) for e in events]

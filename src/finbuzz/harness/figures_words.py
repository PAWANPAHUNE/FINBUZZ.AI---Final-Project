"""What a text with places may not say by itself, in English and in Hindi.

Whoever writes such a text, a model or a template, has not seen the values. So a digit, a unit or an
amount in words beside the places cannot be right, except in a date, a list or a small count.
"""

from __future__ import annotations

import re
import unicodedata

from finbuzz.files import finance_words as words
from finbuzz.harness import numbers, proof_text
from finbuzz.harness import proof_vocabulary as vocabulary

HOLE = "\ue000"
"""Stands for a place while the words around it are read."""
_H = "\u0900-\u097f"
_GAP = "[ \t]{0,3}"
_SMALL = "two|three|four|five|six|seven|eight|nine|ten"
_LARGE = (
    "eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    "forty|fifty|sixty|seventy|eighty|ninety"
)
_UNIT = re.compile(
    r"[₹$€£¥%‰]|(?<![A-Za-z])(?:hundreds?|thousands?|lakhs?|lacs?|crores?|crs?|millions?|mn|"
    r"billions?|bn|trillions?|dozens?|per ?cent|percentage points?|bps|basis points?|rupees?|"
    r"rs|inr|usd|dollars?|euros?|k)(?![A-Za-z])", re.I
)  # fmt: skip
_AMOUNT = re.compile(
    rf"\b(?:{_LARGE})\b|\b(?:doubled?|doubling|tripled?|trebled?|quadrupled?|halved?|halving|twice|"
    rf"thrice|\w{{2,9}}fold)\b|\b(?:{_SMALL}|many|several) times\b"
    rf"|\b(?:one|a|{_SMALL})[ -](?:thirds?|fourths?|fifths?|tenths?)\b"
    r"|\bhalf (?:of )?(?:the|its|that|as)\b"
    rf"|(?<![{_H}])सौ(?![{_H}])|गुन[ाीे]|(?<![{_H}])आध[ाीे](?![{_H}])|तिहाई|चौथाई", re.I
)  # fmt: skip
_TOUCHES = re.compile(
    rf"[A-Za-z\d+\-−–.,]{HOLE}|{HOLE}[A-Za-z\d]|{HOLE}{_GAP}{HOLE}"
    rf"|{HOLE}{_GAP}(?:per|each|apiece|times|x|points?|प्रति)(?![A-Za-z])"
    rf"|{HOLE}{_GAP}an?\s(?:share|unit|day|week|month|customer|employee)\b", re.I
)  # fmt: skip
_BRACES = re.compile(r"\{\{|\}\}")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}"
_DATE = re.compile(
    rf"\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s{_MONTH}|{_MONTH}\s\d{{1,2}}(?:st|nd|rd|th)?)\b"
    r"|\b(?:Q[1-4]|[1-4]Q|H[12]|[12]H|9M)\b", re.I
)  # fmt: skip
_YEAR_BEFORE = re.compile(
    r"\b(?:in|during|since|until|year|calendar|quarter|half)\s{1,3}(?:of\s{1,3})?$", re.I
)
_YEAR_AFTER = re.compile(rf"\s{{1,3}}(?:में|से|तक|के|की|का)(?![{_H}])")
_FIGURE = re.compile(r"\d(?:[\d,.]{0,40}\d)?")
_WORD_FIGURE = re.compile(rf"\b(?:{_SMALL})\b", re.I)
_NEXT = re.compile(rf"\s{{1,3}}([A-Za-z]{{2,40}}|[{_H}]{{2,40}})")
_STATED = re.compile(r"\b(?:was|were|is|are|at|to|by|of|from|than|reached)\s{1,3}$", re.I)
_MOST_SAID = 5

_ROSE = re.compile(r"बढ|वृद्धि|उछ")
_FELL = re.compile(r"घट|गिर|कमी")
_MOVES = re.compile(
    rf"\b(?:(?P<rise>{vocabulary.RISE}|grow|rise|widen|expand|improve)|"
    rf"(?P<fall>{vocabulary.FALL}|narrow|shrink|decline))\b", re.I
)  # fmt: skip
_NOUNS = {"growth"}
"""A growth may be below zero, and its figure shows the sign."""


_PAGE = re.compile(
    r"\bpages?\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|"
    r"(?:twen|thir|for|fif|six|seven|eigh|nine)ty(?:[\s-]\w+)?|(?:a|one)\s+hundred)\b|"
    r"\b(?:first|second|third|\w+th|twenty-\w+)\s+page\b", re.I,
)  # fmt: skip


def problems(text: str, names: list[str], year_ends: int) -> list[str]:
    """Every figure that the text states by itself. `text` has a HOLE for each place."""
    plain = unicodedata.normalize("NFKC", proof_text.even(text))
    found = []
    if _BRACES.search(plain):
        found.append("double braces hold something that is no place")
    for m in _TOUCHES.finditer(plain):
        said = m[0].replace(HOLE, "the place")
        found.append(f'"{said.strip()}" would change the figure at the place')
    for pattern in (_UNIT, _AMOUNT):
        found += [f'"{m[0]}" states an amount' for m in pattern.finditer(plain)]
    found += [f'"{m[0]}" names a page' for m in _PAGE.finditer(plain)]
    rest = _without_dates(plain, names, year_ends)
    found += [f'"{m[0]}" is a figure without a place' for m in _FIGURE.finditer(rest)
              if not _is_count(rest, m, "digits")]  # fmt: skip
    found += [f'"{m[0]}" is a figure without a place' for m in _WORD_FIGURE.finditer(rest)
              if not _is_count(rest, m, "word")]  # fmt: skip
    return list(dict.fromkeys(found))[:_MOST_SAID]


def _without_dates(text: str, names: list[str], year_ends: int) -> str:
    """Without list marks, dates, years and names such as 3M India."""
    spans = [m.span() for m in numbers.LIST_MARK.finditer(text)]
    for a, b, p in words.periods(text, year_ends):
        if p.kind != "calendar" or _YEAR_BEFORE.search(text, max(0, a - 30), a) or (
            _YEAR_AFTER.match(text, b)
        ):  # fmt: skip
            spans.append((a, b))
    spans += [m.span() for m in _DATE.finditer(text)]
    for name in names:
        spans += [m.span() for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I)]
    letters = list(text)
    for a, b in spans:
        letters[a:b] = " " * (b - a)
    return "".join(letters)


def _is_count(text: str, m: re.Match, kind: str) -> bool:
    """A small count of things: "3 segments". "EPS was 9" and "9 in FY2025" are none."""
    if kind == "digits":
        found = numbers.find(m[0])
        glued = m.start() and text[m.start() - 1].isalnum()
        if glued or not found or not found[0].plain or found[0].value > numbers.SMALL:
            return False
    follows = _NEXT.match(text, m.end())
    if follows is None or follows[1].lower() in vocabulary.NEUTRAL:
        # "the two", "all three": a word that points back is no figure.
        before = text[max(0, m.start() - 20) : m.start()]
        return kind == "word" and not _STATED.search(before)
    return True


def moves(sentence: str) -> set[int]:
    """1 when the sentence says that something rose, -1 when it says that something fell."""
    sentence = unicodedata.normalize("NFKC", sentence)
    found = {1 if m["rise"] else -1 for m in _MOVES.finditer(sentence)
             if m[0].lower() not in _NOUNS}  # fmt: skip
    if _ROSE.search(sentence):
        found.add(1)
    if _FELL.search(sentence):
        found.add(-1)
    return found


def changes_the_meaning(sentence: str) -> bool:
    return bool(vocabulary.UNTRUE.search(sentence) or vocabulary.DENIED.search(sentence))

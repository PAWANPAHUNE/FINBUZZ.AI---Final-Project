"""Figures written in words, in English and Hindi: "nine lakh", "ढाई करोड़", "do hazaar"."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

_ENGLISH = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen"
)
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_HINDI = (
    "एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस "
    "बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस "
    "अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
    "इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ "
    "सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी "
    "इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे "
    "पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
)
_LATIN_HINDI = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
    "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "pandrah": 15, "bees": 20,
    "pachees": 25, "tees": 30, "chalis": 40, "pachaas": 50, "pachas": 50, "saath": 60,
    "sattar": 70, "assi": 80, "nabbe": 90, "dedh": 1.5, "dhai": 2.5,
}  # fmt: skip
_OTHER = {
    "पांच": 5, "छः": 6, "छे": 6, "छ:": 6, "पन्द्रह": 15, "अठ्ठाईस": 28, "डेढ़": 1.5, "ढाई": 2.5,
}  # fmt: skip
_SCALES = {
    "hundred": 100, "thousand": 10**3, "lakh": 10**5, "lakhs": 10**5, "lac": 10**5, "lacs": 10**5,
    "million": 10**6, "crore": 10**7, "crores": 10**7, "billion": 10**9, "trillion": 10**12,
    "सौ": 100, "हज़ार": 10**3, "लाख": 10**5, "करोड़": 10**7, "अरब": 10**9, "sau": 100,
    "hazaar": 10**3, "hazar": 10**3, "karod": 10**7, "arab": 10**9,
}  # fmt: skip
# "सवा दो" is two and a quarter, "साढ़े तीन" three and a half, "पौने दो" a quarter less than two.
_BEFORE = {"सवा": "0.25", "साढ़े": "0.5", "पौने": "-0.25", "sava": "0.25", "sadhe": "0.5"}
_PARTS = {"half": Decimal("0.5"), "quarter": Decimal("0.25")}
_AND = ("and", "और", "aur")
_POINT = "point"
_PERCENT = r"per\s?cent|प्रतिशत|फ़ीसदी|फीसदी"
_NUKTA = "\u093c"
_WHOLE = str.maketrans({"\u095c": "ड" + _NUKTA, "\u095d": "ढ" + _NUKTA, "\u095b": "ज" + _NUKTA})


def _same_word(word: str) -> str:
    """One spelling for all: a dot below that is left out, or one sign instead of two."""
    return word.casefold().translate(_WHOLE).replace(_NUKTA, "").replace("ँ", "ं")


def _spoken() -> dict[str, Decimal]:
    found = {w: n for n, w in enumerate(_ENGLISH.split(), 1)}
    found |= {w: n * 10 for n, w in enumerate(_TENS.split(), 2)}
    found |= {_same_word(w): n for n, w in enumerate(_HINDI.split(), 1)}
    found |= {_same_word(w): n for w, n in (_LATIN_HINDI | _OTHER).items()}
    return {w: Decimal(str(n)) for w, n in found.items()}


SPOKEN = _spoken()
SCALES = {_same_word(w): Decimal(n) for w, n in _SCALES.items()}
_SHIFT = {_same_word(w): Decimal(n) for w, n in _BEFORE.items()}
_ARTICLES = ("a", "an")
_JOINS = tuple(map(_same_word, _AND))
_KNOWN = {*SPOKEN, *SCALES, *_SHIFT, *_PARTS, *_ARTICLES, *_JOINS, _POINT}


def _spelled(word: str) -> str:
    """The word with or without the dot below, and with either sign for the nasal."""
    marks = {"ड": f"(?:ड{_NUKTA}?|\u095c)", "ढ": f"(?:ढ{_NUKTA}?|\u095d)",
             "ज": f"(?:ज{_NUKTA}?|\u095b)", "फ": f"फ{_NUKTA}?", "ं": "[ंँ]"}  # fmt: skip
    return "".join(marks.get(c, re.escape(c)) for c in word)


_SIGNS = "\u0900-\u0963\u0970-\u097f"
_LETTER = rf"[^\W\d_]|[{_SIGNS}]"
_ONE = "|".join(_spelled(w) for w in sorted(_KNOWN, key=lambda w: (-len(w), w)))
_ANY = re.compile(rf"(?:{_ONE})(?=(?:{'|'.join(map(_spelled, SCALES))})|(?!{_LETTER}))", re.I)
_START = re.compile(rf"(?<![^\W\d_])(?<![{_SIGNS}])(?={_ONE})", re.I)
_GAP = re.compile(r"[\s-]{0,3}")
_SHARE = re.compile(rf"[\s-]{{0,3}}(?:{_PERCENT})", re.I)


@dataclass(frozen=True)
class Phrase:
    start: int
    end: int
    value: Decimal
    step: Decimal
    percent: bool


def phrases(text: str) -> Iterator[Phrase]:
    """Those with a number and a scale such as lakh or hundred, or with percent. "Three reasons"
    and "lakhs of people" are none."""
    at = 0
    while begin := _START.search(text, at):
        words, at = _run(text, begin.start())
        while words and (words[-1][0] in (*_ARTICLES, _POINT) or words[-1][0] in _JOINS):
            words.pop()
        while words and words[0][0] in _JOINS:
            words.pop(0)
        if not words:
            continue
        names = [w for w, _, _ in words]
        share = _SHARE.match(text, words[-1][2])
        counted = any(w in SPOKEN or w in _PARTS or w in _ARTICLES for w in names)
        if not counted or not (share or any(w in SCALES for w in names)):
            continue
        value, step = _worth(names)
        yield Phrase(words[0][1], share.end() if share else words[-1][2], value, step, bool(share))


def _run(text: str, at: int) -> tuple[list[tuple[str, int, int]], int]:
    """Number words that follow each other from here, and where to look on."""
    words: list[tuple[str, int, int]] = []
    end = at
    while found := _ANY.match(text, _GAP.match(text, end).end() if words else at):
        words.append((_same_word(found[0]), found.start(), found.end()))
        end = found.end()
    return words, max(end, at + 1)


def _worth(names: list[str]) -> tuple[Decimal, Decimal]:
    total = now = shift = Decimal(0)
    step, place, scaled = Decimal(1), None, False
    for name in names:
        if name in SPOKEN and place is not None:
            place /= 10
            now += SPOKEN[name] * place
        elif name in SPOKEN:
            now += SPOKEN[name] + shift
            shift, scaled = Decimal(0), False
        elif name in _PARTS:
            now += _PARTS[name]
        elif name in _SHIFT:
            shift = _SHIFT[name]
        elif name == _POINT:
            place = Decimal(1)
        elif name in SCALES:
            scale = SCALES[name]
            if scale == 100:
                now = (now or 1) * scale
            elif scaled and not now:  # "One lakh crore."
                total *= scale
            else:
                total, now = total + (now or 1) * scale, Decimal(0)
            step, place, scaled = scale, None, scale != 100
    return total + now, step if now == 0 else Decimal(1)


__all__ = ["SCALES", "SPOKEN", "Phrase", "phrases"]

"""Every number in an answer must come from the question, a tool or a source."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finbuzz.harness.number_words import phrases

REMOVED = "[number without proof removed]"
SMALL = 10
_TIMES = {
    "thousand": 10**3, "k": 10**3, "lakh": 10**5, "lakhs": 10**5, "lac": 10**5, "l": 10**5,
    "million": 10**6, "mn": 10**6, "m": 10**6, "crore": 10**7, "crores": 10**7, "cr": 10**7,
    "billion": 10**9, "bn": 10**9, "b": 10**9, "x": 1, "lakh crore": 10**12, "trillion": 10**12,
}  # fmt: skip
_TIMES |= {
    "hundred": 100, "सौ": 100, "हजार": 10**3, "लाख": 10**5, "करोड": 10**7, "अरब": 10**9,
}  # fmt: skip
_TIMES |= {
    "sau": 100, "hazaar": 10**3, "hazar": 10**3, "hajaar": 10**3, "hajar": 10**3, "karod": 10**7,
    "karor": 10**7, "arab": 10**9,
}  # fmt: skip
_HINDI = "सौ|ह(?:ज\u093c?|\u095b)ार|लाख|करो(?:ड\u093c?|\u095c)|अरब"
_SIGNS = "\u0900-\u0963\u0970-\u097f"
_END = rf"(?![^\W_]|[{_SIGNS}])"
# Digits are taken whole or not at all, so nothing of a figure is left beside the gap. The thin
# spaces are those that some models put between groups of digits: 500 000.
_NUMBER = re.compile(
    r"(?:(?<!\w)(?P<money>₹|Rs\.?|rupees?|INR|US\$|\$)\s*|(?<![^\W_])(?<!\w_)(?<!\d\.))"
    r"(?P<sign>[-−–])?"
    r"(?P<digits>(?>\d(?:[\d,]|[\u00a0\u2009\u202f](?=\d{2,3}(?!\d)))*)(?:\.\d++)?|\.\d++)"
    rf"(?:\s*(?P<percent>%|(?:per ?cent|प्रतिशत){_END})"
    rf"|\s*(?P<bps>bps|basis points?){_END}"
    r"|\s*(?P<times>lakh crore|hundred|thousand|lakhs?|lac|million|mn|crores?|cr|billion|bn"
    rf"|trillion|{_HINDI}|sau|ha[zj]aa?r|karo[dr]|k|x|(?-i:L)|(?(money)(?:(?-i:[MB])|arab)|(?!)))"
    rf"(?:(?=rupees?|rs|inr)|{_END}))?"
    r"(?P<tail>[^\W\d_]*)",
    re.IGNORECASE,
)
_MONEY = frozenset({"inr", "rs", "usd", "rupee", "rupees"})
_CLAUSE = re.compile(r"\([^()\s]{1,4}\)")
_GAP = re.compile(r"[,\u00a0\u2009\u202f]")
# A tool or a file may keep the unit in the name of the field: "profit_crore": 212.4
_NAMED = re.compile(r'"\w*_(crore|lakh)"\s*:\s*(-?\d+(?:\.\d+)?)')
_DAY = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b")
_FIRST_YEAR = re.compile(r"\b((?:19|20)\d\d)[-–/]$")
LIST_MARK = re.compile(r"^[ \t]{0,99}(?:[-*][ \t]{0,99})?(?:\*\*)?\d{1,2}[.)](?=\s)", re.MULTILINE)


_HUNDREDTH = Decimal("0.01")
_ALSO = {
    "": (Decimal(1),),
    "percent": (Decimal(1), _HUNDREDTH),
    "bps": (Decimal(1), _HUNDREDTH, _HUNDREDTH**2),
}


@dataclass(frozen=True)
class Number:
    text: str
    start: int
    end: int
    value: Decimal
    step: Decimal
    also: tuple[Decimal, ...]
    """12% may be written as 12 or as 0.12 in the source, and 120 bps as 1.2%."""
    plain: bool


def _is_name(m: re.Match) -> bool:
    """80C, 115BAC, 10(10D), 10th and the 1990s name something. Longer digits, or a short run of
    them with a longer word on it, are a figure that lost its space."""
    if m["money"] or m["percent"] or m["bps"] or m["times"] or not m["digits"].isdigit():
        return False
    tail, length = m["tail"].lower(), len(m["digits"])
    if tail:
        return tail not in _MONEY and (
            (length <= 3 and len(tail) <= 3) or (length == 4 and tail in ("s", "th"))
        )
    return length <= 3 and bool(_CLAUSE.match(m.string, m.end()))


def _ends_year(text: str, m: re.Match) -> bool:
    """The 28 of the tax year 2027-28 says no more than the 2027 before it."""
    start = m.start("digits")
    before = _FIRST_YEAR.search(text, max(0, start - 6), start)
    digits = m["digits"].rstrip(",")
    return bool(before and re.fullmatch(r"\d\d", digits) and not m["tail"]
                and (int(before[1]) + 1) % 100 == int(digits))  # fmt: skip


def find(text: str) -> list[Number]:
    marks = [m.span() for m in LIST_MARK.finditer(text)]
    found = []
    for m in _NUMBER.finditer(text):
        if any(a <= m.start("digits") < b for a, b in marks) or _is_name(m) or _ends_year(text, m):
            continue
        digits = _GAP.sub("", m["digits"])
        times = _TIMES[_plain_word(m["times"])] if m["times"] else 1
        places = len(digits.partition(".")[2])
        found.append(
            Number(
                text=m[0].strip().rstrip(","),
                start=m.start() + len(m[0]) - len(m[0].lstrip()), end=m.end(),
                value=Decimal(digits) * times * (-1 if m["sign"] else 1),
                step=Decimal(1).scaleb(-places) * times, 
                also=_ALSO["percent" if m["percent"] else "bps" if m["bps"] else ""],
                plain=not (m["percent"] or m["bps"] or m["times"] or m["money"] or places),
            )
        )  # fmt: skip
    found += [
        Number(text[w.start : w.end], w.start, w.end, w.value, w.step,
               _ALSO["percent" if w.percent else ""], plain=False)
        for w in phrases(text)
    ]  # fmt: skip
    return sorted(found, key=lambda n: n.start)


def _plain_word(word: str) -> str:
    return word.lower().replace("\u095b", "ज").replace("\u095c", "ड").replace("\u093c", "")


def joined(text: str) -> str:
    """Without the commas or thin spaces between the digits of a number."""
    return re.sub(r"(?<=\d)[,\u00a0\u2009\u202f](?=\d)", "", text)


def _named(text: str) -> str:
    return "".join(f" {value} {unit} " for unit, value in _NAMED.findall(text))


def same(shown: Number, known: Number) -> bool:
    """Equal, or the source rounded to as many places as the answer shows."""
    for part in shown.also:
        a, step = shown.value * part, shown.step * part
        for b in (*(known.value * p for p in known.also), known.value * shown.also[-1] ** -1):
            # "It fell by 8%" and "-8%" say the same thing.
            if abs(abs(a) - abs(b)) * 2 <= (step if a != b else 0):
                return True
            if a == b:
                return True
    return False


def unproven(answer: str, sources: Iterable[str], small: int = SMALL) -> list[Number]:
    """Whole numbers up to `small` need no proof: "three reasons" is no figure."""
    known = [n for text in sources for n in find(text + _named(text))]
    return [
        n
        for n in find(answer)
        if not (n.plain and abs(n.value) <= small) and not any(same(n, k) for k in known)
    ]


def unproven_days(text: str, sources: Iterable[str]) -> tuple[list[str], str]:
    """The days written like 2026-06-30 that no source names, in full, and the text without days."""
    said = " ".join(sources).lower()
    found = []
    for iso in _DAY.findall(text):
        try:
            day = date.fromisoformat(iso)
        except ValueError:
            continue
        parts = str(day.year) in said and f"{day:%b}".lower() in said
        number = re.search(rf"\b0?{day.day}(?:st|nd|rd|th)?\b", said)
        named = iso in said or (parts and number)
        found += [] if named else [f"{day.day} {day:%B %Y}"]
    return found, _DAY.sub(" ", text)


def proven_by(number: Number, sources: Iterable[str]) -> bool:
    return any(same(number, k) for text in sources for k in find(text + _named(text)))


def remove(answer: str, sources: Iterable[str]) -> str:
    return without(answer, unproven(answer, sources))


def without(answer: str, some: Iterable[Number]) -> str:
    """The answer with a visible gap in the place of these numbers."""
    for number in sorted(some, key=lambda n: -n.start):
        answer = answer[: number.start] + REMOVED + answer[number.end :]
    return answer

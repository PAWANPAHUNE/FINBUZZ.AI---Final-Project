"""What a budget speech or a resolution on rates says, and what is new in it. Fixed rules only."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from difflib import SequenceMatcher
from typing import NamedTuple

PERCENT = r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:per\s?cent|percent|%)"
ALIKE = 0.7
"""Two sentences this much alike are one sentence that was changed."""
MOST_SENTENCES = 1500
SHORTEST = 12
_SHORT = re.compile(
    r"\b(?:[A-Z]|Rs|Dr|Prof|Mr|Ms|Mrs|Shri|Smt|No|Nos|vs|viz|i\.e|e\.g|cf|St|Hon|approx)\.$",
    re.IGNORECASE,
)
_END = re.compile(r"(?<=[.!?])\s+(?=[\"'“(₹A-Z0-9])")
_VIEW_OF_ONE = re.compile(
    r"(?:\b(?:one|two|three|another|some|few) (?:external )?members?"
    r"|\b(?:dr|prof|shri|smt|ms)\.?\s)"
    r"[^;]{0,120}?\b(?:voted|preferred|argued|(?:was|were) of the view)\b", re.IGNORECASE,
)  # fmt: skip
"""One member's vote is not the decision."""

RATES: Mapping[str, Mapping[str, tuple[str, str, str]]] = {
    "rbi": {
        "repo": ("Repo rate", "%",
                 rf"(?<!reverse )\brepo\s+rate\b[^.;]{{0,140}}?\b(?:at|to)\s+{PERCENT}"),
        "sdf": ("Standing deposit rate", "%",
                rf"standing deposit facility\b[^.;]{{0,80}}?\b(?:at|to)\s+{PERCENT}"),
        "crr": ("Cash reserve ratio", "%",
                rf"cash reserve ratio\b.{{0,140}}?\b(?:at|to)\s+{PERCENT}"),
        "stance": ("Stance", "", ""),
        "growth": ("Growth expected by RBI", "%",
                   rf"\bGDP growth for (?:the (?:financial )?year )?\d{{4}}-\d{{2,4}}\b"
                   rf"[^;]{{0,80}}?\b(?:at|to)\s+{PERCENT}"),
        "inflation": ("Inflation expected by RBI", "%",
                      rf"\bCPI inflation for (?:the (?:financial )?year )?\d{{4}}-\d{{2,4}}\b"
                      rf"[^;]{{0,80}}?\b(?:at|to)\s+{PERCENT}"),
    },
    "budget": {
        "deficit": ("Fiscal deficit", "% of GDP",
                    rf"\bfiscal deficit\b[^;]{{0,120}}?\b(?:at|to|be|is|of)\s+{PERCENT}\s+of\s+"
                    r"(?:the\s+)?GDP"),
        "capex": ("Spending on building", "lakh crore INR",
                  r"\bcapital expenditure\b[^;]{0,140}?(?:₹|Rs\.?|INR)\s*(\d{1,3}(?:\.\d{1,2})?)\s*"
                  r"lakh\s+crore"),
        "borrowing": ("Gross borrowing of the state", "lakh crore INR",
                      r"\bgross market borrowings?\b[^;]{0,140}?(?:₹|Rs\.?|INR)\s*"
                      r"(\d{1,3}(?:\.\d{1,2})?)\s*lakh\s+crore"),
    },
}  # fmt: skip
"""name, unit and the pattern in one sentence. The number is the first group."""
STANCES = ("neutral", "accommodative", "withdrawal of accommodation", "calibrated tightening")
_STANCE = "|".join(STANCES)
_NEW_STANCE = re.compile(rf"\bstance\b[^.]{{0,80}}?\bfrom\b[^.]{{0,60}}?\bto\s+['\"“‘]?({_STANCE})",
                         re.IGNORECASE)  # fmt: skip
_HELD_STANCE = re.compile(rf"\b({_STANCE})['\"”’]?\s+stance\b|\bstance\b[^.]{{0,40}}?\b"
                          rf"(?:as|to|at|remains?)\s+['\"“‘]?({_STANCE})",
                          re.IGNORECASE)  # fmt: skip
STEP = re.compile(r"\brepo rate\b[^.;]{0,120}?\bby\s+(\d{1,3})\s*(?:basis points|bps)",
                  re.IGNORECASE)  # fmt: skip

SECTORS: Mapping[str, str] = {
    "Banks": r"\bbanks?\b|\bbanking\b|deposit rates?",
    "Lenders without a bank licence": r"\bNBFCs?\b|non-banking financial|microfinance",
    "Homes and property": r"\bhousing\b|real estate|home loans?|affordable homes?",
    "Cars and vehicles": r"\bautomobiles?\b|\bvehicles?\b|\btractors?\b",
    "Railways": r"\brailways?\b|\btrains?\b",
    "Defence": r"\bdefence\b",
    "Roads and building": r"\bhighways?\b|\broads?\b|\binfrastructure\b|\bports?\b",
    "Power and clean energy": r"\bsolar\b|\bwind power\b|renewable|\belectricity\b|"
                              r"\bpower sector\b|\bnuclear\b",
    "Oil and gas": r"\bpetrol(?:eum)?\b|\bdiesel\b|crude oil|natural gas",
    "Farming and fertiliser": r"\bfarm(?:ers?|ing)?\b|\bagricultur\w+|"
                              r"\bfertili[sz]ers?\b|\bcrops?\b",
    "Medicine and hospitals": r"\bpharma\w*|\bmedicines?\b|\bhospitals?\b|\bhealth\b",
    "Software and electronics": r"\bsoftware\b|\bsemiconductors?\b|\belectronics?\b|"
                                r"artificial intelligence",
    "Metals and mining": r"\bsteel\b|\balumini?um\b|\bmining\b|critical minerals?",
    "Gold and jewellery": r"\bgold\b|\bjewell?ery\b",
    "Tobacco and drinks": r"\btobacco\b|\bcigarettes?\b|\bliquor\b",
    "Textiles": r"\btextiles?\b|\bgarments?\b|\bcotton\b",
    "Exporters": r"\bexport\w*",
    "Insurance": r"\binsur\w+",
    "Stock market itself": r"securities transaction tax|\bSTT\b|capital gains?|\bdividends?\b",
    "Household spending": r"personal income tax|income tax slabs?|standard deduction|\bGST\b",
}  # fmt: skip


class Compared(NamedTuple):
    new: list[str]
    gone: list[str]
    changed: list[tuple[str, str]]
    same: int


def sentences(text: str) -> list[str]:
    """Whole sentences. A point inside a number or after a short form does not end one."""
    made: list[str] = []
    for part in _END.split(" ".join(text.split())):
        if made and _SHORT.search(made[-1]):
            made[-1] = f"{made[-1]} {part}"
        elif part:
            made.append(part)
    return made[:MOST_SENTENCES]


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
)
_FROM = (
    r"(?:\d{1,2}(?:st|nd|rd|th)?\s*,\s*)*"
    r"\d{1,2}(?:st|nd|rd|th)?(?:\s*(?:to|and|-|–)\s*(?P<to>\d{1,2})(?:st|nd|rd|th)?)?"
)
"""One day, a list or a range of days of one month: the last one counts."""
_DATES = (
    re.compile(rf"\b(?=(?P<first>\d{{1,2}})){_FROM}\s+{_MONTH},?\s+(?P<year>20\d\d)\b", re.I),
    re.compile(rf"\b{_MONTH}\s+(?=(?P<first>\d{{1,2}})){_FROM},\s*(?P<year>20\d\d)\b", re.I),
)
_OF_LATER = re.compile(r"\b(?:next|scheduled|will be|shall be|due)\b", re.IGNORECASE)
"""A sentence about something to come does not date the announcement."""


_OF_EARLIER = re.compile(r"\b(?:since|previous|earlier|last|had)\b", re.IGNORECASE)
"""Said just before a date, it is the date of something before the announcement."""


def dated(text: str, until: date) -> date | None:
    """The first day, not after `until`, that the text states outright."""
    for sentence in sentences(text):
        if _OF_LATER.search(sentence):
            continue
        found = sorted((m for p in _DATES for m in p.finditer(sentence)), key=lambda m: m.start())
        for m in found:
            if _OF_EARLIER.search(re.split(r"[,;]", sentence[: m.start()])[-1]):
                continue
            month = _MONTHS.index(m["month"][:3].lower()) + 1
            try:
                day = date(int(m["year"]), month, int(m["to"] or m["first"]))
            except ValueError:
                continue
            if day <= until:
                return day
    return None


def figures(text: str, kind: str) -> dict[str, float | str]:
    """The figures that the text states once, or several times with the same value. One that it
    states with two values is left out: nobody can tell which one holds."""
    said = [s for s in sentences(text) if not _VIEW_OF_ONE.search(s)]
    found: dict[str, float | str] = {}
    for key, (_, _, pattern) in RATES[kind].items():
        if not pattern:
            continue
        values = {float(m.group(1)) for s in said for m in re.finditer(pattern, s, re.IGNORECASE)}
        if len(values) == 1:
            found[key] = values.pop()
    if kind == "rbi" and (stance := _stance(said)):
        found["stance"] = stance
    return {key: found[key] for key in RATES[kind] if key in found}


def _stance(said: list[str]) -> str | None:
    moved = {m.group(1).lower() for s in said if (m := _NEW_STANCE.search(s))}
    held = {(m.group(1) or m.group(2)).lower() for s in said if (m := _HELD_STANCE.search(s))}
    found = moved or held
    return found.pop() if len(found) == 1 else None


def compare(before: str, now: str) -> Compared:
    """Sentences that are new, gone or changed. Order and spacing do not count."""
    old, new = _by_words(before), _by_words(now)
    left = {k: s for k, s in old.items() if k not in new}
    fresh, changed = [], []
    for key, sentence in new.items():
        if key in old:
            continue
        near = _nearest(key, left)
        if near is None:
            fresh.append(sentence)
        else:
            changed.append((left.pop(near), sentence))
    return Compared(fresh, list(left.values()), changed, len(new) - len(fresh) - len(changed))


def _by_words(text: str) -> dict[str, str]:
    return {" ".join(re.findall(r"[\w.%]+", s.lower())): s
            for s in sentences(text) if len(s) >= SHORTEST}  # fmt: skip


def _nearest(key: str, left: Mapping[str, str]) -> str | None:
    words = set(key.split())
    best, found = ALIKE, None
    for other in left:
        theirs = set(other.split())
        if len(words & theirs) < 0.4 * max(len(words), len(theirs)):
            continue
        score = SequenceMatcher(None, key.split(), other.split(), autojunk=False).ratio()
        if score >= best:
            best, found = score, other
    return found


def touched(text: str) -> dict[str, list[str]]:
    """Each sector with the sentences that name it, the most named first."""
    said = sentences(text)
    found = {name: [s for s in said if re.search(pattern, s, re.IGNORECASE)]
             for name, pattern in SECTORS.items()}  # fmt: skip
    return dict(sorted(((n, s) for n, s in found.items() if s), key=lambda pair: -len(pair[1])))

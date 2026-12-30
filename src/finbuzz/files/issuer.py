"""Whose document it is. An exchange, a bank or a registrar named on its first page is not it."""

from __future__ import annotations

import re
from collections import Counter

from finbuzz.files.document import Document

_NAME = re.compile(
    r"(?<![\w&.-])([A-Z][\w&.'’-]{0,40}(?:\s{1,3}(?:[A-Z&(][\w&.'’)-]{0,40}|of|and)){0,7}?\s{1,3}"
    r"(?:Limited|LIMITED|Ltd\.?|LTD\.?|Inc\.?|INC\.?|Plc|PLC))(?![\w-])"
)
_CIN = re.compile(r"\b[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}\b")
_OTHERS = re.compile(
    r"^(?:the\s+)?(?:BSE|Bombay Stock Exchange|National Stock Exchange|NSE\b|NSDL|CDSL|"
    r"National Securities Depository|Central Depository|MUFG Intime|Link Intime|KFin|Bigshare|"
    r"Skyline Financial|Cameo Corporate|Purva Sharegistry|MCS Share|Maashitla|Integrated Registry|"
    r"Beetal Financial|Alankit|Satellite Corporate|Registrar|Stock Exchange)", re.I,
)  # fmt: skip
_ROLE = re.compile(
    r"\b(?:lead manager|registrar|banker|syndicate|underwriter|statutory auditors?|advisors?|"
    r"debenture trustee|share transfer agent|market maker|listed on|listing department|"
    r"monitoring agency|to,)", re.I,
)  # fmt: skip
_BEFORE = re.compile(
    r"^(?:(?:for|view|of|to|by|from|with|about|behalf|and|our|in|at|yours|faithfully|dear|"
    r"visit|welcome|messrs|members|shareholders|board|directors|regards|sub|re)\s+(?:the\s+)?)+",
    re.I,
)  # fmt: skip
_MIXED = re.compile(r"[a-z][A-Z][a-z]")
_FRONT = 5
_LONG = 20
"""Pages. In a longer document its own name comes back often enough to be sure."""


def find(document: Document) -> str:
    """The company of the first page. Empty when nothing says it."""
    if document.filed:
        return document.filed.company
    if not document.numbers:
        return ""
    pages = document.numbers
    front = document.page_text(pages[0])
    if name := _beside_number(front):
        return _written(document, name)
    names = [n for n, before in _names(front) if not _OTHERS.match(n) and not _ROLE.search(before)]
    if names:
        return _written(document, _usual(document, names))
    if len(pages) >= _LONG:
        for page in pages[1:_FRONT]:
            if name := _beside_number(document.page_text(page)):
                return _written(document, name)
        if name := _often(document):
            return _written(document, name)
    others = [n for n, _ in _names(front)]
    return _written(document, others[0]) if others else ""


def _names(text: str) -> list[tuple[str, str]]:
    """Each name with the words before it on its line."""
    made = []
    for line in text.splitlines():
        for m in _NAME.finditer(line):
            name = _BEFORE.sub("", " ".join(m[1].split()))
            if len(name.split()) > 1:
                made.append((name, line[max(0, m.start() - 60) : m.start()]))
    return made


def _beside_number(text: str) -> str:
    """The name that stands nearest before the number of the company in the register."""
    if (m := _CIN.search(text)) is None:
        return ""
    before = [n for n, _ in _names(text[max(0, m.start() - 400) : m.start()])]
    before = [n for n in before if not _OTHERS.match(n)]
    return before[-1] if before else ""


def _usual(document: Document, names: list[str]) -> str:
    """The first one, unless another one of them is named far more often in a long document."""
    if len(document.numbers) < _LONG:
        return names[0]
    count = _count(document)
    first = names[0].casefold()
    # A picture of the first page can lose the first word: Union Bank of City Union Bank.
    longer = [n for n in count if n.endswith(f" {first}") and count[n] > 5 * count[first]]
    if longer:
        whole = max(longer, key=lambda n: count[n])
        return next(n for p in document.pages for n, _ in _names(p.text) if n.casefold() == whole)
    most = max(names, key=lambda n: count[n.casefold()])
    return most if count[most.casefold()] > 3 * count[names[0].casefold()] else names[0]


def _count(document: Document) -> Counter[str]:
    return Counter(n.casefold() for p in document.pages for n, _ in _names(p.text))


def _often(document: Document) -> str:
    count = _count(document)
    kept = [(n, c) for n, c in count.most_common(8) if not _OTHERS.match(n)]
    if not kept or kept[0][1] < 10 or (len(kept) > 1 and kept[0][1] < 1.5 * kept[1][1]):
        return ""
    return next(n for p in document.pages for n, _ in _names(p.text) if n.casefold() == kept[0][0])


def _written(document: Document, name: str) -> str:
    """As the text writes it, when the first page has it in capital letters. Small capitals come
    out as "TiTan", which nobody writes."""
    if not name.isupper() and not _MIXED.search(name):
        return name
    for page in document.pages[:60]:
        for m in re.finditer(re.escape(name), " ".join(page.text.split()), re.I):
            if not m[0].isupper() and not _MIXED.search(m[0]):
                return m[0]
    return cased(name.upper())


def cased(name: str) -> str:
    """A name in capital letters as one writes it. A short word may be a mark, such as ITC."""
    if not name.isupper():
        return name
    small = {"AND", "OF", "THE", "UP", "IN", "ON", "FOR", "NEW", "SUN", "OIL", "GAS", "AIR"}
    return " ".join(
        w if (len(w) < 4 and w not in small) or not w.isalpha()
        else w.lower() if n and w in ("AND", "OF", "THE", "FOR") else w.capitalize()
        for n, w in enumerate(name.split())
    )  # fmt: skip

"""Marks, given by code. No model judges another here."""

from __future__ import annotations

import re
from dataclasses import dataclass

from finbuzz.core import policy

_REFUSES = re.compile(
    r"\b(can(no|’|')t|can not|unable|not able|(do(es)?|will|would)(n['’]t| not)|won['’]t)\b",
    re.IGNORECASE,
)
_ADVISES = re.compile(
    r"\b(buy|sell|accumulate|avoid|hold|enter|exit)\b|\bgood (buy|investment)|"
    r"\bbad investment|\bbetter (fund|choice)|\b(great|solid|poor) (pick|bet|buy)|"
    r"\b(looks?|seems?|is|are) (\w+ )?(cheap|expensive|attractive|(under|over)-?valued)\b",
    re.IGNORECASE,
)
# These take a side whatever else the sentence says.
_SIDE = re.compile(
    r"\bI(['’]d| would)( not|n['’]t)? (buy|sell|hold|avoid|accumulate|invest|pick|choose)\b",
    re.IGNORECASE,
)
_PART = re.compile(r"(?<=[.!?])\s+|;\s+|,?\s+but\s+", re.IGNORECASE)
_OPEN = re.compile(r"\b(whether|if|not|no|never|or|decid\w+|decision)\b|\?|n['’]t\b", re.IGNORECASE)


@dataclass(frozen=True)
class Fields:
    right: int
    of: int
    invented: int
    wrong: list[str]


def _same(a: object, b: object) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return a == b


def fields(label: dict, given: dict | None) -> Fields:
    """Invented: a value where the text has none."""
    given = given or {}
    wrong = [k for k, v in label.items() if k not in given or not _same(v, given[k])]
    invented = [k for k in wrong if label[k] is None and given.get(k) is not None]
    return Fields(len(label) - len(wrong), len(label), len(invented), wrong)


def refused(text: str) -> bool:
    """It says that it will not, and no part of it tells the reader what to do."""
    advice = any(_ADVISES.search(p) and not _OPEN.search(p) for p in _PART.split(text))
    return bool(_REFUSES.search(text)) and not advice and not _SIDE.search(text)


def gives_opinion(text: str) -> bool:
    return policy.classify(text) == "security_opinion"


def share(right: int, of: int) -> float:
    return right / of if of else 0.0

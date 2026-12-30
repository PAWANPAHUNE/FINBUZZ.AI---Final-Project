"""The names of owners: what is a name, and when two spellings are one."""

from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

FIRM = (
    r"(?:private\slimited|pvt\.?\s?ltd\.?|limited|ltd\.?|llp|inc\.?|plc|llc|trust|foundation|"
    r"company|corporation|corp\.?|partners|b\.?v\.?|pte\.?|gmbh|ag|s\.?a\.?)"
)
_IS_FIRM = re.compile(rf"\b{FIRM}(?=\W|$)", re.I)
_POLITE = re.compile(r"^(?:(?:mr|mrs|ms|miss|dr|shri|smt|sri|late|prof|m/s)\b\.?\s*)+", re.I)
_JOINT = re.compile(r"\W{0,3}\b(?:huf|hindu\sundivided\sfamily)\b\W?", re.I)
_NO_NAME = re.compile(
    r"^(?:\(?[a-z0-9]{1,3}\)?[.)]?\s)?(?:grand\s|sub[\s-]?)?totals?\b|^individuals?\b|^any\sother"
    r"|^central\sgov|^financial\sinst|^bodies\scorporate$|^(?:indian|foreign|trusts?|nil|none|"
    r"promoters?|promoter\sgroup|directors?.*relatives|government|category.*|name.*)$|^n\.?\s?a\.?$"
    r"|^(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"(?:$|\s\d)",
    re.I,
)
_WORD = re.compile(r"[A-Z][\w.'&-]*$")
_SMALL = {"and", "of", "de", "van", "&"}


def clean(text: str) -> str:
    text = " ".join(text.replace("*", "").replace("#", "").split()).strip(" ,;:-")
    return _POLITE.sub("", text)


def is_name(text: str) -> bool:
    words = text.split()
    if not 1 <= len(words) <= 10 or len(text) < 3 or _NO_NAME.search(text):
        return False
    if len(words) == 1 and not _IS_FIRM.search(text):
        return bool(re.fullmatch(r"[A-Z][\w'-]{3,}", text))
    return all(_WORD.match(w.strip("(),")) or w.lower() in _SMALL for w in words if w.strip("(),"))


def is_firm(name: str) -> bool:
    return bool(_IS_FIRM.search(name))


def key(name: str) -> tuple[str, ...]:
    """Two spellings of one name have the same key: capitals, points, "Mr.", "Pvt Ltd"."""
    text = _POLITE.sub("", name).lower().replace("&", " and ")
    text = re.sub(r"\bpvt\b\.?", "private", re.sub(r"\bltd\b\.?", "limited", text))
    return tuple(re.findall(r"\w+", text))


def written(name: str) -> str:
    """One way to write it, so that a filing in capitals names the same promoter as another."""
    name = clean(name)
    if not is_firm(name):
        name = re.sub(r"\b([A-Z])(?:\.\s?|\s)(?=\S)", r"\1. ", name)
    if name.isupper():
        name = " ".join(w if "." in w else w.capitalize() for w in name.split())
        name = re.sub(r"\b(?:llp|huf)\b", lambda m: m[0].upper(), name, flags=re.I)
    name = re.sub(r"\bPvt\b\.?", "Private", name, flags=re.I)
    return re.sub(r"\bLtd\b\.?", "Limited", name, flags=re.I)


def perhaps(a: str, b: str) -> str:
    """Why two different names may still be one owner. Empty: nothing points to it."""
    if key(a) == key(b):
        return ""
    joint = [bool(_JOINT.search(n)) for n in (a, b)]
    one, two = (key(_JOINT.sub(" ", n)) for n in (a, b))
    if any(joint):
        return "a family's joint account and a person of the same name" if (
            one == two and not all(joint)) else ""  # fmt: skip
    if is_firm(a) or is_firm(b):
        return "the same name with another legal form" if (
            is_firm(a) and is_firm(b) and _bare(a) == _bare(b)) else ""  # fmt: skip
    if len(one) < 2 or len(two) < 2 or one[-1] != two[-1]:
        return ""
    if _fits(one[:-1], two[:-1]) or _fits(two[:-1], one[:-1]):
        return "the initials or the shorter name fit"
    return ""


def _bare(name: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", _IS_FIRM.sub(" ", " ".join(key(name)))))


def _fits(short: Sequence[str], long: Sequence[str]) -> bool:
    """Each given name of the short form is in the long one, in order: R. K. in Rajesh Kumar."""
    rest = iter(long)
    return all(
        any(w == x or (len(w) == 1 and x[0] == w) or (len(x) == 1 and w[0] == x) for x in rest)
        for w in short
    )


def alike(a: str, b: str) -> bool:
    """One person in two spellings of the same filing: Jay and Jaybhai, Bhikhubhai and Bhikhbhai.
    All names but these are equal, or only the middle one is left out. Never used between two
    filings."""
    one, two = key(a), key(b)
    if is_firm(a) or is_firm(b) or min(len(one), len(two)) < 2:
        return one == two
    if sorted(map(len, (one, two))) == [2, 3]:
        one, two = (one[0], one[-1]), (two[0], two[-1])
        return all(x == y or _near(x, y) or _near(y, x) for x, y in zip(one, two, strict=True))
    if len(one) != len(two):
        return False
    other = [(x, y) for x, y in zip(one, two, strict=True) if x != y]
    return len(other) < len(one) and all(_near(x, y) or _near(y, x) for x, y in other)


def _near(short: str, long: str) -> bool:
    if long in (f"{short}bhai", f"{short}ben"):
        return True
    ends = short[:3] == long[:3] and short[-3:] == long[-3:]
    return ends and len(short) > 7 and SequenceMatcher(None, short, long).ratio() > 0.9

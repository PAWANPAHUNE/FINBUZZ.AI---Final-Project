"""Reads what the exchange writes about a corporate action, in full words on its website and cut to
25 signs in its packets: "Bonus 1:1", "BON 1:1/SPLIT RS.10TORS.2", "AGM/DIV-RS107SPDIV-RS143"."""

from __future__ import annotations

import re
from typing import NamedTuple

SHORT = 25
"""The packets cut a purpose here, so a number at the very end may have lost its last digits."""
MOST_TEXT = 500
"""Longer than any purpose. The rest of a text is not read, so none can take long."""
_AMOUNT = r"\d+(?:\.\d+)?|(?<=\s)\.\d+"
_MONEY = rf"(?:rs?\.?|re\.?|inr)\s*-?\s*({_AMOUNT})"
_SPLIT = re.compile(
    rf"(?:from|frm|spli?t|cnsldat\w*|consolidat\w*)\s*{_MONEY}.*?to\s*{_MONEY}", re.IGNORECASE
)
_BONUS = re.compile(r"\bbon(?:us)?\b.*?(\d+)\s*:\s*(\d+)", re.IGNORECASE)
_OTHER_PAPER = re.compile(r"\bbon(?:us)?\b[^/]*?(?:ncrps|ncd|deb|pref|warrant)", re.IGNORECASE)
"""BONUS NCRPS 4:1 gives preference shares. The number of ordinary shares stays the same."""
_PAID = re.compile(
    rf"\b(?:int|nt|spl|fnl|fin)?div(?:idend)?\b(?:[^/+]*?{_MONEY}|\s*-\s*(\d+(?:\.\d+)?)(?![\d.]*\s*%))",
    re.IGNORECASE,
)
"""INTDIV - RS 26 PER SH, NTDIV - RE 1, SPLDIV-1.50/INTDIV-1.50: as the exchange writes them."""
_DIVIDEND = re.compile(
    r"(?:^|[/\s&])(?:agm|afm|int|nt|fin|spl?)?\s*-?(?:div(?!est)|dv)", re.IGNORECASE
)
_WORD = r"\b(?:int|nt|spl|fnl|fin)?div(?:idend)?\b"
_CLAUSE = re.compile(rf"{_WORD}(?:/-|(?!{_WORD})[^/+])*", re.IGNORECASE)
"""One dividend and what is said of it, up to the next one."""
_FACE = re.compile(
    rf"(?:\bface value|\bf\.?v\b\.?|\bpaid[\s-]?up(?: value| capital)?)\W*(?:of\s*)?{_MONEY}"
    rf"|\bshares? of\s*{_MONEY}\s*(?:/-)?\s*each\b", re.IGNORECASE
)  # fmt: skip
"""What a share counts as in the books. A dividend "50% on face value Rs 10" is Rs 5."""
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per\s?cent\b)", re.IGNORECASE)
_ANY_MONEY = re.compile(_MONEY, re.IGNORECASE)
_NUMBER = re.compile(rf"(?<![\d:])({_AMOUNT})(?![\d.]*\s*[%:])")
_OTHER_PARTS = re.compile(r"\bbon(?:us)?\b[^/]*|[^/]*\bfrm\b[^/]*|[^/]*spli?t[^/]*", re.IGNORECASE)
_RIGHTS = re.compile(r"\br(?:i?ghts|gts)\b", re.IGNORECASE)
_TERMS = re.compile(rf"(\d+)\s*:\s*(\d+)\s*@?\s*(?:prm|premium)\D*?({_AMOUNT})", re.IGNORECASE)
_KINDS = (
    ("demerger", re.compile(r"\bde-?merger|spin-?off", re.IGNORECASE)),
    ("scheme", re.compile(r"scheme of arr|\bsch agmt", re.IGNORECASE)),
    ("scheme", _OTHER_PAPER),
    ("merger", re.compile(r"\bmerger|amalgamation", re.IGNORECASE)),
    ("capital_reduction", re.compile(r"capital reduction|reduction of capital", re.IGNORECASE)),
    ("buyback", re.compile(r"buy\s?-?back", re.IGNORECASE)),
    ("rights", _RIGHTS),
    ("dividend", _DIVIDEND),
)


def read_purpose(text: str) -> list[tuple[str, float]]:
    """("Bonus 1:1") -> bonus, 2 shares after for one before."""
    found: list[tuple[str, float]] = []
    text = text[:MOST_TEXT]
    if match := _SPLIT.search(text):
        before, after = float(match[1]), float(match[2])
        if after > 0:
            found.append(("split", before / after))
    if (match := _BONUS.search(text)) and not _OTHER_PAPER.search(text):
        new, held = int(match[1]), int(match[2])
        if held:
            found.append(("bonus", (new + held) / held))
    if paid := _dividend(text):
        found.append(("dividend", paid))
    return found


def _dividend(text: str) -> float:
    """What is paid for one share. Two on one day, such as a final and a special one, are paid
    together. Zero: none, or its amount is not told whole."""
    given, face, untold = text, _FACE.search(text), []

    def in_money(clause: re.Match) -> str:
        made = _in_money(clause[0], face)
        if made is None:
            untold.append(clause)
        return made or ""

    text = _CLAUSE.sub(in_money, text)
    if untold:
        return 0
    if len(given) > SHORT:
        paid = [float(m) for pair in _PAID.findall(text) for m in pair if m]
        return round(sum(paid), 6)
    rest = _OTHER_PARTS.sub("", text)
    if not _DIVIDEND.search(rest) or (len(given) == SHORT and given[-1].isdigit()):
        return 0
    return round(sum(float(m) for m in _NUMBER.findall(rest)), 6)


def _in_money(text: str, shared: re.Match | None) -> str | None:
    """The words of one dividend without the face value, and a percent of it as money. `shared` is
    a face value named anywhere. None: a part of it is told in a way that gives no sum."""
    own = _FACE.search(text)
    rest = text[: own.start()] + text[own.end() :] if own else text
    percents = {float(p) for p in _PERCENT.findall(rest)}
    if not percents:
        return rest
    money = [float(m) for m in _ANY_MONEY.findall(rest)]
    if (face := own or shared) is None:
        return rest if money else None
    if len(percents) > 1:
        return None
    worth = percents.pop() * float(face[1] or face[2]) / 100
    if money:
        # "25% (Rs 2.50 per share)" says one thing twice. Another sum beside it is not understood.
        return rest if abs(sum(money) - worth) < 0.005 else None
    return f"Dividend Rs {worth:.6f} "


def kinds_of(text: str) -> set[str]:
    """What happens, also where the words give no number."""
    text = text[:MOST_TEXT]
    found = {kind for kind, _ in read_purpose(text)}
    return found or {next((k for k, words in _KINDS if words.search(text)), "corporate_action")}


class Rights(NamedTuple):
    """New shares that a holder may buy: `new` for each `held`, at a premium on the face value."""

    new: int
    held: int
    premium: float


def rights_of(text: str) -> Rights | None:
    text = text[:MOST_TEXT]
    if not _RIGHTS.search(text) or (match := _TERMS.search(text)) is None:
        return None
    new, held = int(match[1]), int(match[2])
    return Rights(new, held, float(match[3])) if new and held else None

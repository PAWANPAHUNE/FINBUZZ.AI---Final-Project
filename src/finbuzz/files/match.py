"""Finds the security of a row: by ISIN, then by symbol, then by name with a score.

What is not certain is not matched. The row stays, with the reason.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel, ConfigDict

from finbuzz.data.contracts import DataGap, Instrument

SURE = 0.88
LEAD = 0.08
_FILLER = {
    "LTD", "LIMITED", "THE", "CO", "COMPANY", "CORP", "CORPORATION", "INC", "EQ", "EQUITY",
    "SHARES", "SHARE", "RS", "RE", "NEW", "FV", "PVT", "PLC",
}  # fmt: skip
_SHORT = {"INDS": "INDUSTRIES", "IND": "INDUSTRIES", "BK": "BANK", "MF": "FUND",
          "FIN": "FINANCE", "SERV": "SERVICES", "TECH": "TECHNOLOGIES"}  # fmt: skip

Find = Callable[[str], list[Instrument]]


class Match(BaseModel):
    model_config = ConfigDict(frozen=True)

    by: Literal["isin", "symbol", "name", "none"]
    score: float = 0
    symbol: str = ""
    name: str = ""
    isin: str = ""
    why: str = ""
    """In fixed words. Only for a row that is not matched."""


NOT_FOUND = "no security with this ISIN, symbol or name was found"
NOT_HERE = "no list on this computer has it"
_GAPS = {"no_source": "there is no list of securities to look it up in",
         "not_found": NOT_FOUND, "missing": NOT_FOUND, "not_here": NOT_HERE}  # fmt: skip
"""The data part raises too when it looked and found nothing."""


def match(find: Find, isin: str = "", symbol: str = "", name: str = "") -> Match:
    """`find` searches the instruments of the data part. It may have none yet."""
    gap = ""
    for by, text in (("isin", isin), ("symbol", symbol), ("name", name)):
        if not text:
            continue
        try:
            known = find(text)
        except DataGap as problem:
            gap = _GAPS.get(
                problem.reason_code, "the list of securities could not be asked just now"
            )
            continue
        found = _pick(by, text, isin, known)
        if found is not None:
            return found
    return Match(by="none", why=gap or NOT_FOUND)


def _pick(by: str, text: str, isin: str, known: list[Instrument]) -> Match | None:
    if by == "isin":
        same = [i for i in known if i.isin == text]
        # One company is listed on more than one exchange under one ISIN.
        return _made("isin", 1.0, same[0]) if same else None
    if by == "symbol":
        same = [i for i in known if i.symbol.upper() == text.upper()]
        if not same:
            return None
        if any(_other_paper(i, isin) for i in same):
            return Match(by="none", why="the symbol is known with another ISIN")
        return _made("symbol", 0.95, same[0]) if len({i.isin for i in same}) == 1 else None
    scored = sorted(((alike(text, i.name), i) for i in known), key=lambda x: -x[0])
    if not scored or scored[0][0] < SURE:
        return None
    best, first = scored[0]
    if any(s > best - LEAD and i.isin != first.isin for s, i in scored[1:]):
        return Match(by="none", why="more than one security has a name like this")
    if _other_paper(first, isin):
        return Match(by="none", why="the name is known with another ISIN")
    return _made("name", round(best, 2), first)


def _other_paper(known: Instrument, isin: str) -> bool:
    return bool(isin and known.isin and known.isin != isin)


def _made(by: Literal["isin", "symbol", "name"], score: float, found: Instrument) -> Match:
    return Match(by=by, score=score, symbol=found.symbol, name=found.name, isin=found.isin)


def alike(a: str, b: str) -> float:
    """1 for the same name. Words that every company has do not count."""
    first, second = _words(a), _words(b)
    if not first or not second:
        return 0
    if first == second:
        return 1
    # Another number or series is another paper: Fund 1 and Fund 2, 2026 and 2028.
    if _marks(first) != _marks(second):
        return 0
    score = SequenceMatcher(None, " ".join(first), " ".join(second)).ratio()
    # A whole word that only one name has says more than a few letters.
    only = set(first) ^ set(second)
    close = {w for w in only if any(_typing(w, o) for o in only - {w})}
    return max(0.0, score - 0.1 * len(only - close))


def _typing(a: str, b: str) -> bool:
    return min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8


def _words(name: str) -> list[str]:
    text = name.upper().replace("&", " AND ")
    words = [_SHORT.get(w, w) for w in re.findall(r"[A-Z0-9]+", text)]
    return [w for w in words if w not in _FILLER]


def _marks(words: list[str]) -> set[str]:
    kinds = {"DIRECT", "REGULAR", "GROWTH", "IDCW", "DVR", "ETF", "BEES", "BANK", "FINANCE"}
    return {w for w in words if w in kinds or any(c.isdigit() for c in w)}

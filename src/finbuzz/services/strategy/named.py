"""Which index a person's words name. "Nifty Midcap 50" must not become "Nifty 50"."""

from __future__ import annotations

import re
from collections.abc import Iterable

from finbuzz.data.found import Problem
from finbuzz.data.symbols import ALIASES, INDICES, clean
from finbuzz.services.strategy.said import plain

INDEX = re.compile(
    r"\b(?:bank ?nifty|fin ?nifty|nifty(?:[ -]?(?:next|mid ?cap|small ?cap|bank|it|auto|pharma|"
    r"fmcg|metal|realty|energy|media|infra|psu|private|pvt|financial services|fin service|select|"
    r"\d{2,3}(?![\d.]*[- ]?(?:%|per ?cent|[sde]?ma\b|days?\b|d\b|weeks?\b|period))))*"
    r"|sensex|nasdaq(?: 100)?|s ?& ?p(?: 500)?|dow(?: jones)?|russell(?: 2000)?)(?!\w)"
)
"""An index by the name that people use for it."""
_SPOKEN = {
    "dow jones": "DOW30", "dow": "DOW30", "nasdaq": "NASDAQ100", "s&p": "SP500", "s & p": "SP500",
    "russell": "RUSSELL2000", "nifty financial services": "NIFTYFINSERV",
    "nifty fin service": "NIFTYFINSERV", "nifty private bank": "NIFTYPVTBANK",
    "nifty infra": "NIFTYINFRA", "midcap 100": "NIFTYMIDCAP100", "midcap 150": "NIFTYMIDCAP150",
    "midcap 50": "NIFTYMIDCAP50", "smallcap 100": "NIFTYSMALLCAP100",
    "smallcap 250": "NIFTYSMALLCAP250", "smallcap 50": "NIFTYSMALLCAP50",
    "next 50": "NIFTYNEXT50", "auto sector": "NIFTYAUTO", "it sector": "NIFTYIT",
    "pharma sector": "NIFTYPHARMA", "fmcg sector": "NIFTYFMCG", "metal sector": "NIFTYMETAL",
    "realty sector": "NIFTYREALTY", "banking sector": "NIFTYBANK", "bank sector": "NIFTYBANK",
    "energy sector": "NIFTYENERGY", "metal": "NIFTYMETAL", "realty": "NIFTYREALTY",
    "real estate": "NIFTYREALTY", "energy": "NIFTYENERGY", "fmcg": "NIFTYFMCG",
    "pharma": "NIFTYPHARMA", "auto": "NIFTYAUTO", "media": "NIFTYMEDIA", "bank": "NIFTYBANK",
    "banking": "NIFTYBANK", "it": "NIFTYIT", "psu bank": "NIFTYPSUBANK",
    "psu banks": "NIFTYPSUBANK",
}  # fmt: skip
"""Short for an index, with nothing beside it."""
_BESIDE = frozenset(
    ("the", "index", "shares", "stocks", "members", "of", "ke", "share", "stock", "s", "from", "in")
)
_MORE_THAN_ITS_NAME = re.compile(
    "next|(large|mid|small|micro)*cap|mid|small|micro|large|select|private|pvt|alpha|quality|value|"
    "momentum|low|volatility|high|beta|dividend|equal|weight|consumption|commodities|cpse|pse|mnc|"
    "healthcare|oil|gas|consumer|durables|services?|financial|finserv|digital|defence|housing|"
    "tourism|total|ex|bank|auto|pharma|fmcg|metal|realty|psu|energy|media|infra|infrastructure"
)
"""A word that makes another index of it: "Nifty Midcap 50" is not "Nifty 50"."""


def _pieces(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", plain(text))


def title_of(name: str) -> str:
    key = name.upper().replace(" ", "")
    return f"{INDICES[key][0]} {key}" if key in INDICES else name


def _is_another(pieces: Iterable[str]) -> bool:
    return any(_MORE_THAN_ITS_NAME.fullmatch(p) for p in pieces)


def is_named(name: str, quote: str) -> tuple[bool, str]:
    """Whether these words name the index, and what to tell when they do it in short."""
    try:
        name = clean(name.replace("&", ""))
    except Problem:
        return False, ""
    said = _pieces(quote)
    if name in INDICES:
        for own in (_pieces(INDICES[name][0]), _pieces(name)):
            if set(own) <= set(said) and not _is_another(set(said) - set(own)):
                return True, ""
    elif any(p.startswith("nifty") for p in said):
        # A Nifty index without prices here. Its letters must be there, one after the other.
        first = next(n for n, p in enumerate(said) if p.startswith("nifty"))
        for end in range(first + 1, len(said) + 1):
            joined = "".join(said[first:end])
            if name.lower() in (joined, joined.replace("private", "pvt")):
                return not _is_another(said[end:]), ""
    if said == ["it"]:
        return False, ""  # "Buy it" names nothing, "IT stocks" does.
    core = " ".join(p for p in said if p not in _BESIDE)
    for word, key in (*ALIASES.items(), *_SPOKEN.items()):
        if key == name and core == " ".join(p for p in _pieces(word) if p not in _BESIDE):
            return True, f"“{quote}” is read as the index {INDICES.get(key, (key,))[0]}."
    return False, ""

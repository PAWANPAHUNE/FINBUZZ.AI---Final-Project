"""Does a headline name the company? By its symbol, its name, or a short name people use.

A news source gives for one share whatever it thinks belongs to it: rivals, the sector, now and
then a horse race. Only what names the company counts as news of it. Where a short name could mean
another company, it does not count: the headline is then still shown, in the list of the others.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import NamedTuple

# Short names that the official name does not give.
ALSO: dict[str, tuple[str, ...]] = {
    "ACC": ("ACC Ltd", "ACC Cement"),
    "ADANIPORTS": ("Adani Ports",),
    "APOLLOHOSP": ("Apollo Hospitals",),
    "BHARTIARTL": ("Airtel",),
    "BPCL": ("Bharat Petroleum",),
    "BRITANNIA": ("Britannia",),
    "BSE": ("BSE Ltd", "BSE Limited", "BSE shares", "BSE stock"),
    "DIVISLAB": ("Divi's", "Divis Labs"),
    "DRREDDY": ("Dr Reddy's", "Dr. Reddy's", "Dr Reddy", "Dr. Reddy"),
    # "Eternal" is a word: the company is meant where a market word stands beside it.
    "ETERNAL": (
        "Zomato",
        "Eternal Ltd",
        "Eternal Limited",
        "Eternal's",
        "Eternal shares",
        "Eternal stock",
        "Eternal net profit",
        "Eternal Q1",
        "Eternal Q2",
        "Eternal Q3",
        "Eternal Q4",
    ),
    "GRASIM": ("Grasim",),
    "HCLTECH": ("HCLTech", "HCL Tech"),
    "HDFCLIFE": ("HDFC Life",),
    "HINDALCO": ("Hindalco",),
    "HINDUNILVR": ("HUL",),
    "IDEA": ("Vodafone Idea", "Idea Cellular"),
    "INDIGO": ("IndiGo",),
    "INDUSINDBK": ("IndusInd",),
    "IOC": ("Indian Oil",),
    "JIOFIN": ("Jio Financial",),
    "KOTAKBANK": ("Kotak Bank", "Kotak Mahindra Bank", "Kotak"),
    "LT": ("L&T", "Larsen", "Larsen & Toubro"),
    "M&M": ("Mahindra & Mahindra",),
    "MARUTI": ("Maruti",),
    "MAXHEALTH": ("Max Healthcare",),
    "ONGC": ("Oil & Natural Gas Corporation", "Oil & Natural Gas Corp"),
    "POWERGRID": ("Power Grid", "PowerGrid"),
    "RELIANCE": ("Reliance", "RIL"),
    "SBILIFE": ("SBI Life",),
    "SBIN": ("SBI",),
    "SUNPHARMA": ("Sun Pharma",),
    "TATACONSUM": ("Tata Consumer",),
    "TCS": ("Tata Consultancy",),
    # The two companies that Tata Motors became. A headline with the old name may be of either.
    "TMCV": ("Tata Motors",),
    "TMPV": ("Tata Motors",),
    "ULTRACEMCO": ("UltraTech",),
    "ZEEL": ("Zee Entertainment",),
}
# A short name followed by one of these is another company.
NOT_BEFORE: dict[str, str] = {
    "KOTAKBANK": r"securities|life|general",
    "LT": r"finance|technology|technologies|tech\b",
    "M&M": r"financial|finance",
    "IOC": r"imports?|exports?|demand|refiners|companies|firms|buyers|consumption",
    "RELIANCE": r"power|infra\w*|capital|communications|home|naval|group|adag?\b",
    "SBIN": r"life|card\w*|general|mutual|funds?\b|holdings|securities|caps?\b|capital markets",
    "TITAN": r"group|cement|america|submersible",
    "TRENT": r"boult|bridge|alexander|rockets",
}
# A name that means something else when the headline is of that matter: (the name, the matter).
NOT_WHEN: dict[str, tuple[str, str]] = {
    "TCS": (
        "TCS",
        r"remittances?|\bLRS\b|tour packages?|tax collected|\bTCS rate"
        r"|thoroughbred|fillies",
    ),
    "ITC": ("ITC", r"input tax|tax credit|fake ITC|ITC (claim|credit|refund|reversal|fraud)"),
    "POWERGRID": ("Power Grid", r"\b(US|U\.S\.|UK|national|European|global)\b"),
}
# Names made of everyday words count only with their capitals.
CAPITALS = frozenset({"Power Grid", "Indian Oil"})
# Here the official name without its legal ending is everyday words: only the names above count.
NO_SHORT = frozenset({"ETERNAL", "ONGC"})
# Symbols that are also everyday words or other things: they do not name the company alone.
NOT_ALONE = frozenset({"ACC", "BSE", "IDEA", "IOC", "LT", "TITAN", "ETERNAL"})
_LEGAL = re.compile(
    r"(?<![\s,])[\s,]+(ltd|limited|inc|plc|corporation|co|company)\.?$", re.IGNORECASE
)


@dataclass(frozen=True)
class Company:
    symbol: str
    names: tuple[str, ...]
    """Every way it is named, the symbol among them."""
    rules: tuple[re.Pattern[str], ...]
    query: str = ""
    """What to search for: the longest name that people use."""
    common: bool = False
    """One word alone also finds everything else that is called so."""

    def named_in(self, text: str) -> bool:
        said = _plain(text)
        blocked, matter = NOT_WHEN.get(self.symbol, ("", ""))
        other = bool(blocked) and re.search(matter, said, re.IGNORECASE) is not None
        return any(
            rule.search(said) and not (other and name == blocked)
            for name, rule in zip(self.names, self.rules, strict=True)
        )  # fmt: skip


def _plain(text: str) -> str:
    """One line without accents, "and" written as "&"."""
    bare = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )  # fmt: skip
    return re.sub(r"\band\b", "&", " ".join(bare.split()).replace("\u2019", "'"))


def _short(name: str) -> str:
    """The official name without what says that it is a company."""
    text = " ".join(re.sub(r"\([^)]*\)", " ", name).split())
    while (cut := _LEGAL.sub("", text).strip()) != text and cut:
        text = cut
    return text


MOST_LETTERS = 18
"""Longer than this does not fit under a small picture."""


def called(symbol: str, official: str) -> str:
    """How a page names the company: Infosys, HDFC Bank, Sun Pharma."""
    short = _short(official)
    if len(short) > MOST_LETTERS:
        return next(iter(ALSO.get(symbol, ())), short)
    return short or symbol


class Beside(NamedTuple):
    before: str
    after: str
    whole: str


Around = Mapping[str, set[Beside]]
NOBODY: Around = {}


def around(officials: Iterable[str]) -> Around:
    """Every part of a listed name, with the words beside it: "Vedanta" is followed by "Aluminium"
    in the name of another company, and "Bank of India" stands behind "Union"."""
    found: dict[str, set[Beside]] = {}
    for official in officials:
        whole = _plain(_short(official)).lower()
        said = whole.split()
        for i in range(len(said)):
            for j in range(i + 1, len(said) + 1):
                if j - i < len(said):
                    ends = said[i - 1] if i else "", said[j] if j < len(said) else ""
                    found.setdefault(" ".join(said[i:j]), set()).add(Beside(*ends, whole))
    return found


def _others(name: str, own: str, held: Around) -> tuple[str, str]:
    """What must not stand before the name and behind it, because another company is meant."""
    beside = [b for b in held.get(_plain(name).lower(), ()) if b.whole != own]
    ahead = "".join(rf"(?<!\b(?i:{re.escape(w)}) )" for w in sorted({b.before for b in beside})
                    if w[-1:].isalnum())  # fmt: skip
    behind = "|".join(re.escape(w) for w in sorted({b.after for b in beside}) if w[:1].isalnum())
    return ahead, rf"(?!\s+(?i:{behind})(?!\w))" if behind else ""


def _rule(name: str, symbol: str, own: str, held: Around) -> re.Pattern[str]:
    """One word counts only as it is written, or all in capitals: "Titan", not "a titan of"."""
    one_word = " " not in name
    written = re.escape(_plain(name))
    if one_word and name != symbol:
        written = f"(?:{written}|{re.escape(name.upper())})"
    after = NOT_BEFORE.get(symbol)
    ahead = rf"(?!\s+(?i:{after}))" if after else ""
    flags = 0 if one_word or name in CAPITALS else re.IGNORECASE
    before, behind = _others(name, own, held)
    return re.compile(rf"(?<![\w&]){before}{written}(?![\w&]){ahead}{behind}", flags)


def company(symbol: str, official: str, held: Around = NOBODY) -> Company:
    """`official`: the name as the data gives it, or "" when it is not known. `held`: the names of
    all listed companies, so that a longer one is not taken for this one."""
    names = list(ALSO.get(symbol, ()))
    if (short := _short(official)) and short != symbol and symbol not in NO_SHORT:
        names.append(short)
    if symbol not in NOT_ALONE:
        names.append(symbol)
    names = list(dict.fromkeys(names))
    query = _short(official) or next(iter(names), symbol)
    own = _plain(_short(official)).lower()
    return Company(symbol, tuple(names), tuple(_rule(n, symbol, own, held) for n in names),
                   query.replace('"', " "), " " not in query)  # fmt: skip

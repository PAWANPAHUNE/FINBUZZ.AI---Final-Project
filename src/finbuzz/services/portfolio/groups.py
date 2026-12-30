"""What belongs to a group such as "banks": yes, no, or nobody can say.

A fund, a security nobody found and a share without a finer industry are never a "no" by silence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from finbuzz.services.portfolio.book import Position

Belongs = Literal["yes", "maybe", "no"]
CLOSED = ("etf", "fund", "trust", "bond", "other", "not known")
"""What is inside, or who stands behind it, is not in our data."""
NO_COMPANY = ("gold_bond", "government_bond")


@dataclass(frozen=True)
class Group:
    name: str
    words: tuple[str, ...]
    """Any of these, at the start of a word of the sector or industry, makes a share belong."""
    parents: tuple[str, ...] = ()
    """Broad sectors that may hold such a share. Any other broad sector is a no."""
    index: str = ""
    """Its members belong. A share that is not a member may still belong."""
    vague: tuple[str, ...] = ()
    """An industry with one of these may hold such a share, but does not say so."""
    never: tuple[str, ...] = ()
    """An industry with one of these is a no."""
    within: tuple[str, ...] = ()
    """Wider groups. Your own word for one of them leaves it open."""
    kinds: tuple[str, ...] = ()
    """Kinds of security that belong as they are."""
    perhaps: tuple[str, ...] = ()
    owner: bool = False
    """It is about who owns the company, and an industry seldom says that."""
    mapped: bool = True
    """Finbuzz knows how such a share is recognised. Without that nothing is a no."""


_MONEY = ("financial",)
_BANKS = ("banks", "finance")
KNOWN: dict[str, Group] = {
    g.name: g
    for g in (
        Group("banks", ("bank",), _MONEY, "NIFTYBANK", within=("finance",)),
        Group("private banks", ("private sector bank",), _MONEY, vague=("bank",),
              never=("public sector bank",), within=_BANKS),
        Group("public banks", ("public sector bank",), _MONEY, "NIFTYPSUBANK", vague=("bank",),
              never=("private sector bank",), within=_BANKS),
        Group("state-owned companies", ("public sector",), index="NIFTYPSUBANK",
              never=("private sector",), owner=True),
        Group("insurance", ("insur",), _MONEY, within=("finance",)),
        Group("finance", ("financ", "bank", "insur", "capital market"), _MONEY),
        Group("software", ("software", "information technology", "it service"),
              ("information technology", "technology"), "NIFTYIT"),
        Group("pharma", ("pharma", "drug", "biotech"), ("health",), "NIFTYPHARMA",
              within=("health",)),
        Group("health", ("health", "pharma", "hospital", "drug", "biotech", "medical"),
              ("health",)),
        Group("autos", ("auto",), ("auto", "consumer", "capital goods", "industrial"),
              "NIFTYAUTO"),
        Group("metals", ("metal", "steel", "alumin", "copper"), ("metal", "material"),
              "NIFTYMETAL"),
        Group("energy", ("oil", "gas", "energy", "petrol", "refiner", "coal"),
              ("oil", "energy", "power", "utilit")),
        Group("power", ("power", "electric"), ("power", "utilit", "energy"), within=("energy",)),
        Group("property", ("real estate", "realty", "reit"), ("real", "construction")),
        Group("telecom", ("telecom",), ("telecom", "communication")),
        Group("fmcg", ("fast moving", "fmcg", "consumer defensive", "consumer staple"),
              ("fast moving", "consumer"), "NIFTYFMCG"),
        Group("chemicals", ("chemical", "fertili"), ("chemical", "material")),
        Group("cement", ("cement",), ("construction", "material")),
        Group("textiles", ("textile", "garment", "apparel"), ("textile", "consumer")),
        Group("media", ("media", "entertainment", "broadcast", "publish"),
              ("media", "communication"), "NIFTYMEDIA"),
        Group("gold", ("gold",), ("metal", "material"), kinds=("gold_bond",),
              within=("metals",)),
        Group("bonds", ("bond",), ("bond",), kinds=("bond", "government_bond"),
              perhaps=("gold_bond",)),
    )
}  # fmt: skip
SAME = {
    "bank": "banks", "banking": "banks", "it": "software", "information technology": "software",
    "tech": "software", "technology": "software", "financials": "finance",
    "financial": "finance", "financial services": "finance", "insurer": "insurance",
    "insurers": "insurance", "pharmaceuticals": "pharma", "pharmaceutical": "pharma",
    "drugs": "pharma", "healthcare": "health", "auto": "autos", "automobile": "autos",
    "automobiles": "autos", "metal": "metals", "oil": "energy", "oil and gas": "energy",
    "real estate": "property", "realty": "property", "telecoms": "telecom",
    "consumer goods": "fmcg", "fast moving consumer goods": "fmcg", "consumer staples": "fmcg",
    "chemical": "chemicals", "textile": "textiles", "cements": "cement", "bond": "bonds",
    "private bank": "private banks", "private banking": "private banks",
    "private sector banks": "private banks", "private sector bank": "private banks",
    "public bank": "public banks", "public sector banks": "public banks",
    "public sector bank": "public banks", "psu banks": "public banks", "psu bank": "public banks",
    "government banks": "public banks", "state banks": "public banks",
    "psu": "state-owned companies", "psus": "state-owned companies",
    "public sector": "state-owned companies", "government": "state-owned companies",
    "state-owned": "state-owned companies", "public sector undertakings": "state-owned companies",
}  # fmt: skip
_EXTRA = re.compile(r"\b(stocks?|shares?|sector|companies|company|industry|the)\b")


def find(name: str) -> Group:
    """A known group, or one made from the word itself."""
    whole = " ".join(name.casefold().replace("&", " and ").split())
    word = " ".join(_EXTRA.sub(" ", whole).split()) or whole
    for said in (whole, word):
        said = SAME.get(said, said)
        if said in KNOWN:
            return KNOWN[said]
    return Group(word, (re.sub(r"(?<=\w{3})s$", "", word),), mapped=False)


def _starts(words: tuple[str, ...], text: str) -> bool:
    low = text.casefold().replace("&", " and ")
    return any(re.search(rf"\b{re.escape(w)}", low) for w in words)


def belongs(group: Group, held: Position) -> tuple[Belongs, str]:
    """And what says so, in a few words."""
    if held.why:
        return "maybe", "it was not matched to a security"
    if held.kind in group.kinds:
        return "yes", f"it is a {held.kind.replace('_', ' ')}"
    if held.kind in group.perhaps:
        return "maybe", f"a {held.kind.replace('_', ' ')} can be counted either way"
    if held.kind in NO_COMPANY and group.mapped:
        return "no", "it is no share of a company"
    if held.kind in CLOSED:
        return "maybe", "nothing in our data says what is in it"
    if group.index and group.index in held.indexes:
        more = f", industry {held.industry}" if held.industry else ""
        return "yes", f"member of {group.index}{more}"
    if held.industry or held.sector:
        found = _by_industry(group, held)
        if found:
            return found
    if held.said:
        return _by_own_word(group, held)
    if not group.mapped:
        return "maybe", f"nothing in our data says what counts as {group.name}"
    where = f"sector {held.sector}, but no finer industry" if held.sector else "no sector known"
    return "maybe", where


def _by_industry(group: Group, held: Position) -> tuple[Belongs, str] | None:
    """Nothing when the data leaves it open and your own word may say more."""
    text = f"industry {held.industry}" if held.industry else f"sector {held.sector}"
    if _starts(group.words, held.industry) or _starts(group.words, held.sector):
        return "yes", text
    if _starts(group.never, held.industry):
        return "no", text
    if not group.mapped:
        return None
    if group.owner or _starts(group.vague, held.industry):
        return "maybe", f"{text}, which does not say who owns it"
    if held.industry or (group.parents and not _starts(group.parents, held.sector)):
        return "no", text
    return None


def _by_own_word(group: Group, held: Position) -> tuple[Belongs, str]:
    if not held.proven:
        return "maybe", "only your own word, and nothing says that it is a share"
    text, mine = f"your own word: {held.said}", find(held.said)
    if mine.name == group.name or _starts(group.words, held.said):
        return "yes", text
    clear = group.mapped and mine.mapped and not group.owner and mine.name not in group.within
    return ("no" if clear else "maybe"), text

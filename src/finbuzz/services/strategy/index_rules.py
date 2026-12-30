"""A rule reads either the price of each share or the closes of one index. Which one is meant?"""

from __future__ import annotations

import re

from finbuzz.quant.spec import MARKET_INDEX
from finbuzz.services.strategy import meaning, named, proof, readings
from finbuzz.services.strategy.found import PLACES, Found, places_of
from finbuzz.services.strategy.meaning import Read, calls
from finbuzz.services.strategy.said import plain
from finbuzz.services.strategy.words import Draft

# The index itself, or its shares

_GENERAL = r"(?:the |overall |broad(?:er)? |whole )*(?:index|market|bazaar|bazar)"
_VERBS = (r"(?: (?:itself|khud|is|was|are|stays?|trades?|trading|closes?|goes|falls?|drops?|rises?|"
          r"moves?|cross\w*|breaks?|remains?|jab|ho|bhi|also|too|ke|ka|ki|apne|its|"
          r"the))*")  # fmt: skip
_SUBJECT = re.compile(
    rf"(?P<index>{named.INDEX.pattern}|\b{_GENERAL}\b){_VERBS}"
    rf"(?: (?:{meaning.ABOVE}|{meaning.BELOW})\b| ?[<>]"
    r"| (?:up|down|falls?|drops?|crash\w*|loses?|gir\w*|rises?|gains?)\b"
    r"| \d+[- ]?(?:day|d|week)?[- ]?(?:[sde]?ma|average)\b)"
)
_ITS_SHARES = re.compile(
    r"\b(?:shares?|stocks?|members?|companies) (?:of|in|from) (?:the )?$|\bin $|"
    r"\b(?:beat|beats|beating|outperform\w*|than|against|over) (?:the )?$"
)


def speaks_of_index(text: str) -> str:
    """ "Nifty is above its 200 day average": the index is what is looked at, not its shares."""
    for hit in _SUBJECT.finditer(text):
        if not _ITS_SHARES.search(text[: hit.start()]):
            return hit["index"]
    return ""


def names_index(text: str) -> bool:
    return bool(named.INDEX.search(text) or re.search(rf"\b{_GENERAL}\b", text))


_ITS_LIST = re.compile(r"\s*(?:ke |ka |ki |index )*(?:shares?|stocks?|members?|companies|names)\b")


def _compared_with(draft: Draft, market: str) -> str:
    """The index that above_index() takes. Empty while the list of the shares is open."""
    if draft.market and (draft.only_when or draft.sell_market):
        return draft.market.name
    if draft.index is None:
        return MARKET_INDEX[market]
    return "" if draft.index.name in readings.GENERAL.values() else draft.index.name


def look_at(found: Found, draft: Draft, market: str) -> None:
    """A rule on the index reads one index, the one in `market`, and every other rule the share."""
    for name, raw, read in found.rules:
        side = {"buy": "buy", "sell_when": "sell"}.get(name)
        text = " … ".join(p.text.strip() for p in proof.pieces(read, side))
        if name in ("only_when", "sell_market"):
            text = _without_the_shares(found, draft, read) or text
            if not names_index(text):
                found.fault(f"{PLACES[name]}: “{text}” does not speak of an index, so it belongs "
                            "in the rule to buy or to sell")  # fmt: skip
            for hit in named.INDEX.finditer(text):
                if draft.market and not named.is_named(draft.market.name, hit[0])[0]:
                    found.fault(f"{PLACES[name]}: “{hit[0]}” is another index than "
                                f"{draft.market.name[:40]}, and all rules on an index read the "
                                "same one")  # fmt: skip
        elif calls(raw, "above_index"):
            against = _compared_with(draft, market)
            said = " … ".join(found.whole[p.start : p.end] for held in read.quotes for p in held)
            for hit in named.INDEX.finditer(said):
                if (against and not _ITS_LIST.match(said, hit.end())
                        and not named.is_named(against, hit[0])[0]):  # fmt: skip
                    found.fault(f"{PLACES[name]}: “{hit[0]}” is named, and the shares are compared "
                                f"with the {named.title_of(against)}", hard=False)  # fmt: skip
        elif index := speaks_of_index(_without_other_rules(found, name, read, side)):
            found.fault(f"{PLACES[name]}: “{text}” seems to speak of the {index} itself, and this "
                        "rule reads the price of each share: use only_when or sell_market",
                        hard=False)  # fmt: skip


def _without_other_rules(found: Found, name: str, read: Read, side: str | None) -> str:
    """ "RSI below 30 only when Nifty is above ...": the second half has a rule of its own."""
    whole = found.whole
    for other, _, held in found.rules:
        for at in (p for places in held.quotes for p in places if other != name):
            whole = whole[: at.start] + " " * (at.end - at.start) + whole[at.end :]
    pieces = [whole[p.at.start : p.at.end] for p in proof.pieces(read, side)]
    return " … ".join(" ".join(text.split()) for text in pieces)


def _without_the_shares(found: Found, draft: Draft, read: Read) -> str:
    """The words of a rule on the index, without the name of the list that the shares come from:
    "buy Nifty 500 stocks only when Nifty is above ..." speaks of two."""
    whole, held = found.whole, [p for places in read.quotes for p in places]
    pieces = [p.at for p in proof.pieces(read)]
    listed = places_of(plain(draft.index.words), whole) if draft.index else []
    for p in (p for p in listed if not any(q.start <= p.start < q.end for q in held)):
        whole = whole[: p.start] + " " * (p.end - p.start) + whole[p.end :]
    quoted = " … ".join(whole[p.start : p.end] for p in held)
    return " ".join(quoted.split()) if names_index(quoted) else " … ".join(
        " ".join(whole[p.start : p.end].split()) for p in pieces)  # fmt: skip

"""Whether a sentence speaks of somebody else, or takes back what the sentence before it said.

Used where a text does not name the company itself. Every name that is not known counts as another
organisation: one look too many is cheap, a figure proven for the wrong company is not.
"""

from __future__ import annotations

import re

from finbuzz.files import finance_words as words
from finbuzz.harness import proof_vocabulary as vocabulary

Span = tuple[int, int]
_WORD = re.compile(r"[^\W\d_][\w&.\u0900-\u097f]{0,60}|[\u0900-\u097f]{1,60}")
_HINDI = re.compile("[\u0900-\u097f]")
_FIRM = re.compile(r"\b(?:ltd|limited|inc|plc|llp|llc|pvt)\b", re.I)
_SOMEBODY = re.compile(
    r"\b(?:rivals?|peers?|competitors?|subsidiar(?:y|ies)|associates?|segments?|divisions?|"
    r"parent|holding company|joint ventures?|the latter|the former|the other)\b", re.I
)  # fmt: skip
_FIRST_WORDS = """
actually although amid another any as because besides both business but can compared cost costs
countries customers demand despite did do does domestic due during each even every everything except
exports few finally first for four further given good great growth had has have having hence high
higher highlights however if imports indeed input just key large last later less like likewise
little long looking low lower many meanwhile more moreover most much no none nor nothing now of old
once one only operating or orders otherwise our over plants please prices profitability recent
sales same second selling several she he similarly since small so some something sometimes still
strong such thanks thank therefore they third though three through throughout thus today together
too towards two until us very volumes was we weak well were what whatever whether who why will
within without yes yet you your management yoy qoq ceo cfo md gst dear sir madam note notes source
monday tuesday wednesday thursday friday saturday sunday monsoon diwali covid
"""
_OPENING = frozenset(_FIRST_WORDS.split())
"""How a sentence may begin, or a word in capitals that is no organisation."""
_PLAIN = frozenset({
    *words.NOT_NAMES, *vocabulary.HEADING, *vocabulary.LABEL_HEAD, *vocabulary.GENERIC,
    *vocabulary.NEUTRAL, *_OPENING,
    *re.findall(r"[a-z]{2,}", " ".join(words.MEASURES.values())),
})  # fmt: skip
_BEGINS = re.compile(r"(?:^|[!?|\n])[\s•*#-]{0,9}$")

_POINTS_BACK = re.compile(
    r"^\W{0,9}(?:(?:in fact|in truth|in reality|actually|but|and|or rather|well|sorry|of course)\b"
    r"\W{0,3}){0,3}(?:(?:that|this|these|those)\s{1,3}(?:was|were|is|are|had|has|belongs?|refers?|"
    r"relates?|came|comes|figures?|numbers?|amounts?|applies|holds?|goes|would|may|might|could)\b"
    r"|(?:that|this)['’]s\b"
    r"|(?:not|no|nope|never|correction|sorry|oops|scrap|ignore|wrong|or rather|rather)\b"
    r"|(?:यह|ये|वह|वे|दरअसल|नहीं|गलत)(?![\u0900-\u097f]))", re.I
)  # fmt: skip
_IT_WAS = re.compile(
    r"^\W{0,9}(?:(?:in fact|actually|but|and)\b\W{0,3}){0,2}(?:it|they|(?:the|its|above|same)\s"
    r"(?:\w{1,20}\s)?(?:figures?|numbers?|amounts?|values?))\s{1,3}(?:above\s)?"
    r"(?:was|were|is|are|belongs?|refers?|relates?|came|comes|had been)\b", re.I
)  # fmt: skip
_GOES_ON = re.compile(r"(?<=[\w)%])[.!?]\s{1,9}(?=[a-z])")
"""A new sentence that begins with a small letter."""


def speaks_of_another(text: str, taken: list[Span], *, strict: bool = True) -> bool:
    """`taken` are the places of the company itself, of periods and of measures.

    Without `strict` a single unknown word at the beginning of a sentence is let through.
    """
    free = _without(text, taken)
    if _FIRM.search(free) or (strict and _SOMEBODY.search(free)):
        return True
    for m in _WORD.finditer(free):
        word = m[0].rstrip(".")
        if _HINDI.search(word):
            if strict and word not in vocabulary.NEUTRAL:
                return True
            continue
        if word == word.lower() or is_plain(word):
            continue
        if strict or not _BEGINS.search(free, max(0, m.start() - 12), m.start()):
            return True
    return False


def is_plain(word: str) -> bool:
    """A word that is no name, also with a capital at the beginning of a sentence: Demand."""
    parts = [p for p in re.split(r"[^\w]+", word.lower()) if p]
    return len(word) < 2 or all(p in _PLAIN or vocabulary.MOVED.fullmatch(p) for p in parts)


def _without(text: str, taken: list[Span]) -> str:
    letters = list(text)
    for a, b in taken:
        letters[a:b] = " " * (b - a)
    return "".join(letters)


def is_a_phrase(label: str) -> bool:
    """ "Mutual funds" is a row of a table. "Zenith Plastics" may be one too, and is a name."""
    first, *rest = label.split()
    return is_plain(first) and all(map(is_plain, rest)) or bool(rest) and (
        " ".join(rest) == " ".join(rest).lower()
    )  # fmt: skip


def takes_back(text: str, *, has_figure: bool, names_another: bool) -> bool:
    """The sentence behind a figure says that it is something else, or somebody else's."""
    if _POINTS_BACK.search(text):
        return True
    return not has_figure and (names_another or bool(_IT_WAS.search(text)))


def tails(text: str) -> list[str]:
    return _GOES_ON.split(text)[1:]

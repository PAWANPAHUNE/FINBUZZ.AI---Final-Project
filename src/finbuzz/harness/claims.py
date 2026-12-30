"""Statements that each rest on words of a document. Code decides which of them may stay.

A model says something in plain words, names the passage it comes from, and copies the words that
prove it. It writes no figure: the copied words hold it. A statement stays only when those words
stand on the page of that passage and speak of the same company and period. Whether they really
support it is for the reader, who sees both side by side.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field

from finbuzz.files import finance_words as words
from finbuzz.harness import figures_words
from finbuzz.harness import proof_vocabulary as vocabulary
from finbuzz.harness.proof import find_quote, rest_of_sentence

SHORTEST = 4
"""Words of a quote. Fewer stand in almost any report."""
LONGEST = 80
REF = "it names no passage that was given"
SHORT = "its quote is too short to prove anything"
LONG = "its quote is longer than a proof needs"
FIGURE = "it states a figure in its own words"
COMPANY = "it names another company than its passage"
PERIOD = "it names another period than its passage"
WAY = "it says that something went the other way than its quote"
DENIED = "either it or its quote says no, and the other does not"
CUT = "the sentence around its quote says no or names a condition, and it leaves that out"
QUOTE = "its quote is not in its passage"
_BUT = re.compile(
    r"\b(?:if|unless|until|whether|neither|nor|never|without|unable|deni(?:ed|es)|refus\w+|"
    r"fail(?:s|ed|ure)?|might|could|subject to|provided that|in case|no assurance|so-called)\b",
    re.I,
)
_THEN = re.compile(
    r"\b(?:if|unless|until|subject to|provided that|in case|den(?:y|ies|ied)|uncertain|doubt\w*|"
    r"not (?:certain|sure|assured|guaranteed|proven))\b", re.I
)  # fmt: skip
"""After a quote only these change what it says. "And its loss could hurt us" does not."""
_YEAR = r"(?! (?:the )?(?:financial |fiscal |calendar )?(?:year|FY|20))"
_SIZE = re.compile(
    rf"\b(?:quarters? of{_YEAR}|half of{_YEAR}|most of|majority|bulk of|debt[- ]free|free of debt|"
    r"soar\w*|plung\w*|surg\w+|slump\w*|skyrocket\w*|collaps\w*)", re.I
)  # fmt: skip
"""Sizes in words. A statement may use one that its quote uses, and no other."""
EMPTY = "it says nothing"
PAGES = "Pages are counted from the start of the file, not by the number printed on them."
JUDGE = (
    "Finbuzz checked that each quote stands on its page and names the same company and period. "
    f"Whether the quote supports the statement is for you to judge. {PAGES}"
)


@dataclass(frozen=True)
class Passage:
    """A piece of a document that a statement may rest on."""

    ref: str
    text: str
    page: int | None = None
    title: str = ""
    section: str = ""
    period: str = ""
    names: tuple[str, ...] = ()
    """The company it speaks of: its name first, then its symbol and other names."""

    @property
    def place(self) -> str:
        page = f"page {self.page}" if self.page else "page not known"
        return ", ".join(x for x in (self.title, self.section, page) if x)


class Claim(BaseModel):
    says: str = Field(description="One plain sentence without any figure")
    ref: str = Field(description="The ref of the passage it rests on")
    quote: str = Field(description="Words copied from that passage without any change")


@dataclass(frozen=True)
class Checked:
    claim: Claim
    passage: Passage | None
    why: tuple[str, ...] = ()
    """Why it was struck out, in fixed words. Empty: it stays."""


def check(
    claims: Iterable[Claim], passages: Sequence[Passage], *, year_ends: int = words.MARCH
) -> list[Checked]:
    held = {p.ref: p for p in passages}
    return [_one(c, held.get(c.ref.strip()), passages, year_ends) for c in claims]


def figures(text: str, names: list[str], year_ends: int = words.MARCH) -> list[str]:
    """What a text of a model states in figures of its own, also a page. Periods may be named."""
    return figures_words.problems(text, names, year_ends)


def _one(
    claim: Claim, passage: Passage | None, passages: Sequence[Passage], year_ends: int
) -> Checked:
    if not claim.says.strip():
        return Checked(claim, passage, (EMPTY,))
    names = {n: p.names[0] for p in passages for n in _aliases(p)}
    why = [FIGURE] if figures(claim.says, list(names), year_ends) else []
    if passage is None:
        return Checked(claim, None, (REF, *why))
    if not why and any(w.lower() not in claim.quote.lower() for w in _SIZE.findall(claim.says)):
        why.append(FIGURE)
    why += _quote(claim.quote, passage)
    before, after = rest_of_sentence(claim.quote, passage.text)
    lost = [p for p in (vocabulary.DENIED, _BUT) if p.search(before)]
    lost += [_THEN] if _THEN.search(after) else []
    if any(not p.search(claim.says) for p in lost):
        why.append(CUT)
    about = " ".join((passage.title, passage.section, passage.period, claim.quote))
    if _another_company(claim, passage, names, year_ends):
        why.append(COMPANY)
    if _another_period(claim.says, about, year_ends):
        why.append(PERIOD)
    why += _meaning(claim)
    return Checked(claim, passage, tuple(why))


def _aliases(passage: Passage) -> list[str]:
    found = [a for n in passage.names if n for a in (n, words.short_name(n))]
    return list(dict.fromkeys(found))


def _quote(quote: str, passage: Passage) -> list[str]:
    count = len(quote.split())
    if count < SHORTEST:
        return [SHORT]
    if count > LONGEST:
        return [LONG]
    missing, _ = find_quote(quote, {"passage": {1: passage.text}}, 1)
    return [QUOTE] if missing else []


def _another_company(claim: Claim, passage: Passage, names: dict[str, str], year_ends: int) -> bool:
    """A rival that the quote itself names may be named."""
    said = claim.says
    taken = [(a, b) for a, b, _ in words.periods(said, year_ends)]
    taken += [(a, b) for a, b, _ in words.measures(said)]
    own = passage.names[0] if passage.names else ""
    quoted = claim.quote.lower()
    return any(
        whose != own and said[a:b].lower() not in quoted
        for a, b, whose in words.companies(said, names, taken)
    )


def _another_period(said: str, about: str, year_ends: int) -> bool:
    there = [p for _, _, p in words.periods(about, year_ends)]
    ends = {p.last_day(year_ends) for p in there} - {None}
    years = {p.year for p in there}
    for _, _, p in words.periods(said, year_ends):
        if p in there or p.last_day(year_ends) in ends:
            continue
        # "In 2025" is loose, so any period of that year will do.
        if not (p.kind == "calendar" and p.year in years):
            return True
    return False


def _meaning(claim: Claim) -> list[str]:
    why = []
    said, quoted = figures_words.moves(claim.says), figures_words.moves(claim.quote)
    if said and quoted and not said & quoted:
        why.append(WAY)
    if bool(vocabulary.DENIED.search(claim.says)) != bool(vocabulary.DENIED.search(claim.quote)):
        why.append(DENIED)
    return why

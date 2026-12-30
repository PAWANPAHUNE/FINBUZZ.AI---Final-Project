"""Checks a text against saved figures and pages. Rules only: no model takes part.

An aid for text that somebody pastes. What Finbuzz writes itself goes through `figures`. Each number
gets one of three results:

- differs: company, measure, period, basis and unit are clear and the same, the value is another.
- unchecked: the text or the document leaves one of them open. `why` says which.
- proven: all of them are the same, and all saved figures that fit agree.

A refusal costs a second look; a wrong pass costs trust.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from finbuzz.files import finance_words as words
from finbuzz.files.finance_words import period
from finbuzz.harness import proof_text, proof_vocabulary
from finbuzz.harness.proof_closest import Closest
from finbuzz.harness.proof_known import Known, Shelf, settle
from finbuzz.harness.proof_sentence import IN_NO_PERIOD, NOWHERE, Sentence, Topic

__all__ = [
    "VIEW", "Cleaned", "Finding", "Known", "Missing", "check", "clean", "find_quote",
    "label", "look_up", "period",
]  # fmt: skip

VIEW = "[A model's view]"
WITHHELD = "[sentence withheld]"
"""Stays in the place of a sentence, so that the next one is not read together with the last."""
_SHORT = 14
"""Words. "That is false." speaks of the sentence beside it, a long sentence of its own matter."""
_HINDI_WORD = re.compile("[\u0900-\u097f]{0,20}")
_PAGE = re.compile(r"\b(?:page|p\.)\s{0,9}(\d{1,6})", re.I)
_QUOTE = re.compile(r"[\"“”]([^\"“”]{8,1000})[\"“”]")
_JUDGED = re.compile(
    r"\b(?:should|could|may|might|likely|unlikely|probably|expect(?:ed)?|believe|think|seems?|"
    r"appears?|looks?|suggests?|attractive|undervalued|overvalued|cheap|expensive|strong|weak|"
    r"healthy|risky|promising|favou?rable|good|bad|better|worse|buy|sell|hold|avoid|recommend|"
    r"prefer|opportunity|concern(?:s|ing)?|will)\b", re.I
)  # fmt: skip


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["number", "quote", "count"]
    """count: a number that was seen but not checked, such as "3 plants". It is never proven."""
    text: str
    start: int
    end: int
    result: Literal["differs", "unchecked", "proven"]
    why: str = ""
    known: Known | None = None
    """The figure that proves it, or the one it differs from."""
    closest: tuple[Known, ...] = ()
    """For a number that is not proven: up to three figures of the file to compare it with."""
    page: int | None = None

    @computed_field
    @property
    def ok(self) -> bool:
        return self.result == "proven"

    @property
    def nowhere(self) -> bool:
        """The text leaves the accounts or the period open, but the value fits none of them."""
        return self.why in (NOWHERE, IN_NO_PERIOD)


class Withheld(BaseModel):
    model_config = ConfigDict(frozen=True)

    sentence: str
    why: tuple[str, ...]


class Cleaned(BaseModel):
    """A text without the sentences that hold a number or a quote without proof."""

    model_config = ConfigDict(frozen=True)

    text: str
    withheld: tuple[Withheld, ...] = ()


class Missing(BaseModel):
    """What is needed to answer, and what is there instead."""

    model_config = ConfigDict(frozen=True)

    said: str


def check(
    text: str, known: Iterable[Known], pages: Mapping[str, Mapping[int, str]] | None = None, *,
    company: str = "", year_ends: int = words.MARCH,
) -> list[Finding]:  # fmt: skip
    """Every number and every quote of the text, with the figure or page that proves it.

    `company` is the one the text is about, where it does not name any.
    """
    shelf = Shelf.of(known, year_ends)
    closest = Closest(shelf)
    parts, found = _sentences(text, shelf, Topic(typed=_typed(company, shelf)), pages)
    for start, part, sentence in parts:
        for s in sentence.read():
            end = _HINDI_WORD.match(part, s.end).end()
            result = "differs" if s.differs else "unchecked" if s.why or s.count else "proven"
            near = ()
            if s.number is not None and s.why:
                n = s.number
                value = n.value / 100 if len(n.also) > 2 else n.value
                near = closest.find(value, len(n.also) > 1, s.metric, s.period)
            found.append(Finding(
                kind="count" if s.count else "number", text=part[s.start : end],
                start=start + s.start, end=start + end, result=result, why=s.why, known=s.known,
                closest=near,
            ))  # fmt: skip
    return sorted(found, key=lambda f: f.start)


def _typed(company: str, shelf: Shelf) -> str | None:
    """The company in the form as the figures name it, empty when they do not have it."""
    if not company.strip():
        return None
    names = {alias.lower(): name for alias, name in shelf.names.items()}
    wanted = " ".join(company.lower().split())
    return names.get(wanted) or names.get(words.short_name(wanted), "")


def _sentences(
    text: str, shelf: Shelf, topic: Topic, pages: Mapping[str, Mapping[int, str]] | None
) -> tuple[list[tuple[int, str, Sentence]], list[Finding]]:
    """The sentences, each one knowing those beside it, and the quotes in them."""
    parts, found = [], []
    for start, part, cut in proof_text.sentences(text):
        quotes = _quotes(part, pages) if pages is not None else []
        found += [_moved(q, start) for q in quotes]
        spans = [(q.start, q.end) for q in quotes]
        parts.append((start, part, Sentence(proof_text.even(part), shelf, topic, spans, cut)))
    for (_, one, a), (_, two, b) in zip(parts, parts[1:], strict=False):
        a.after, b.before = b, a
        a.doubted, b.doubted = a.doubted or _denies(two), b.doubted or _denies(one)
    return parts, found


def _denies(sentence: str) -> bool:
    return (
        len(sentence.split()) <= _SHORT
        and not re.search(r"\d", sentence)
        and bool(proof_vocabulary.DENIES_THE_LAST.search(sentence))
    )


def clean(
    text: str, known: Iterable[Known], pages: Mapping[str, Mapping[int, str]] | None = None, *,
    company: str = "", year_ends: int = words.MARCH,
) -> Cleaned:  # fmt: skip
    """The text without its sentences that hold a number or a quote without proof.

    Taking out only the number would leave "It rose to", which may be just as false.
    """
    bad = [
        f for f in check(text, known, pages, company=company, year_ends=year_ends)
        if not f.ok and f.kind != "count"
    ]  # fmt: skip
    parts, withheld = [], []
    for start, sentence in proof_text.whole(text):
        end = start + len(sentence)
        why = []
        while bad and bad[0].start < end:
            why.append(bad.pop(0).why)
        if not why:
            parts.append(sentence)
            continue
        withheld.append(Withheld(sentence=sentence.strip(), why=tuple(dict.fromkeys(why))))
        parts.append(WITHHELD + sentence[len(sentence.rstrip()) :])
    return Cleaned(text="".join(parts), withheld=tuple(withheld))


def _moved(f: Finding, by: int) -> Finding:
    return f.model_copy(update={"start": f.start + by, "end": f.end + by})


# Quotes


def _quotes(sentence: str, pages: Mapping[str, Mapping[int, str]]) -> list[Finding]:
    found = []
    for m in _QUOTE.finditer(sentence):
        if len(m[1].split()) < 3:
            continue
        named = _PAGE.search(sentence, m.end())
        page = int(named[1]) if named else None
        why, at = find_quote(m[1], pages, page)
        found.append(Finding(
            kind="quote", text=m[1], start=m.start(), end=m.end(),
            result="unchecked" if why else "proven", why=why, page=at,
        ))  # fmt: skip
    return found


_SENTENCE = re.compile(
    r"(?<!\bRs)(?<!\bNo)(?<!\bLtd)(?<!\bMr)(?<!\bDr)(?<!\bMs)(?<!\bPvt)(?<!\bCo)(?<!\bvs)"
    r"[.!?](?=\s[^a-z])\s"
)


def find_quote(
    quote: str, pages: Mapping[str, Mapping[int, str]], page: int | None = None
) -> tuple[str, int | None]:
    """Why the quote does not stand, or nothing, and the page it was found on."""
    where = [
        n for document in pages.values() for n in sorted(document) if _is_on(quote, document, n)
    ]  # fmt: skip
    if page is None:
        return ("", where[0]) if where else ("these words are not in the document", None)
    if page in where:
        return "", page
    if where:
        return f"these words are on page {where[0]}, not on page {page}", where[0]
    return "these words are not in the document", None


def _is_on(quote: str, document: Mapping[int, str], number: int) -> bool:
    text = _even(document[number])
    # A sentence may go on on the next page.
    follow = text + " " + _even(document.get(number + 1, ""))
    at = 0
    for piece in re.split(r"\s{0,9}(?:\[\.\.\.\]|\.\.\.|…)\s{0,9}", quote.strip()):
        wanted = _even(piece).rstrip(".,;")
        if not wanted:
            continue
        m = re.compile(rf"(?<!\w){re.escape(wanted)}(?![\w%]|[.,]\d)").search(follow, at)
        if m is None or (at == 0 and m.start() >= len(text)):
            return False
        at = m.end()
    return at > 0


def rest_of_sentence(quote: str, text: str) -> tuple[str, str]:
    """What stands before a quote in its sentence, or was left out of its middle, and what follows
    its last piece."""
    page, before, after = _even(text), [], ""
    ends = [m.end() for m in _SENTENCE.finditer(page)]
    for piece in re.split(r"\[\.\.\.\]|\.\.\.|…", quote):
        wanted = _even(piece).rstrip(".,;")
        at = page.find(wanted) if wanted else -1
        if at < 0:
            continue
        stop = at + len(wanted)
        start = max((e for e in ends if e <= at), default=0)
        before += [after, page[start:at]]
        after = page[stop : min((e for e in ends if e >= stop), default=None)]
    return " ".join(before), after


def _even(text: str) -> str:
    """Only spaces and hyphens inside words are made equal. Every other sign counts."""
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("‘’“”–—−‐‑", "''\"\"-----"))
    text = re.sub(r"(?<=[A-Za-z])-\s{0,9}(?=[A-Za-z])", "", text)
    text = " ".join(text.split())
    return re.sub(r"(?<![\w]) (?=\W)|(?<=[(₹$]) ", "", text)


# A model's view


def label(text: str) -> str:
    """Marks the sentences that judge or look ahead. A reader must see that they are no facts."""
    parts = []
    for _, sentence, _ in proof_text.sentences(text):
        bare = _QUOTE.sub("", sentence)
        marked = _JUDGED.search(bare) and not sentence.lstrip().startswith(VIEW)
        parts.append(f"{VIEW} {sentence}" if marked else sentence)
    return "".join(parts)


# What is not known


def look_up(
    known: Iterable[Known], company: str, metric: str, when: str, basis: str = "", *,
    year_ends: int = words.MARCH,
) -> Known | Missing:  # fmt: skip
    """The one figure that answers, or what is missing. It settles figures as the checker does."""
    shelf = Shelf.of(known, year_ends)
    start = f"I do not know the {metric} of {company}" + (f" in {when}" if when else "")
    names = {a.lower(): c for a, c in shelf.names.items()}
    whose = names.get(company.lower()) or names.get(words.short_name(company).lower())
    if whose is None:
        return Missing(said=f"{start}. The saved figures say nothing about {company}.")
    name = words.measure(metric)
    found = shelf.pick(whose, name)
    if not found:
        have = ", ".join(
            sorted({words.measure(k.metric) for k in shelf.known if k.company == whose})
        )
        return Missing(
            said=f"{start}. The saved figures say nothing about {metric}. They have: {have}."
        )
    asked = period(when, year_ends)
    have = ", ".join(sorted({k.period for k in found}))
    if asked is None:
        return Missing(said=f"{start}. Say which period. Known periods: {have}.")
    found = [k for k in found if shelf.same_period(k, asked, name)]
    if not found:
        return Missing(said=f"{start}. Known periods: {have}.")
    answer = settle(found, basis.lower())
    if isinstance(answer, Known):
        return answer
    if answer.startswith("there is no saved"):
        return Missing(said=f"{start}. There is no {basis} figure.")
    if "consolidated or standalone" in answer:
        return Missing(said=f"{start}. Say consolidated or standalone.")
    places = "; ".join(f"{k.value} {k.unit}".strip() + f" in {k.document}, {k.place}"
                       for k in found)  # fmt: skip
    return Missing(said=f"{start}: {answer}. There is: {places}.")

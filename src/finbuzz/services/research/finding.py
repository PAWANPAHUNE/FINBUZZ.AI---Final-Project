"""The sentence or the row of a filing that answers a question, by rules only.

A search for passages finds the words. A person asks for the thing: the row "Contingent
liabilities" with its amounts, and not the policy that explains the word. So each sentence and each
row is weighed by itself, together with the heading, the unit and the columns above it.
"""

from __future__ import annotations

import dataclasses
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from finbuzz.files import finance_words as words
from finbuzz.services.research import filing_units, same_words
from finbuzz.services.research.filing_units import TOTAL, Phrase, Unit, beside, columns, units_of
from finbuzz.services.research.same_words import stems

LEAST = 0.3
HEAD = 1.5
"""How much more it counts that the thing itself is named, and not only what it belongs to."""
_MONTH = "(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_NO_AMOUNT = re.compile(
    r"^[^\w₹$`]*\d{1,2}(?:\.\d{1,2})*[.)]?\s+(?=(?-i:[A-Z]))|"
    r"\b(?:19|20)\d\d(?:\s?[-–/]\s?\d{2,4})?\b|\b\d{1,2}(?:st|nd|rd|th)\b|"
    r"\b(?:sections?|regulations?|rules?|pages?|notes?|schedules?|annexures?|ind as|as|clauses?|"
    r"articles?|items?|forms?|acts?|part|chapter|top|udin|din|cin)\s*(?:nos?\.?)?\s*[-–]?\s*"
    r"\d+[\w().]*(?:(?:\s*,\s*|\s+and\s+)\d{1,2}\b(?![\d,.]))*|"
    rf"\b{_MONTH}\s+\d{{1,2}}\b|\b\d{{1,2}}\s+{_MONTH}\b", re.I,
)  # fmt: skip
"""Numbers that count or date something and are no amount."""
_FIGURE = re.compile(r"(?<![\w.])[(\-–]?\s?\d[\d,]*(?:\.\d+)?")
_LARGE = re.compile(r"\d{2}|\d[.,]\d|\d\s?%")
_PERCENT = re.compile(r"%|\bper\s?cent", re.I)
_NIL = re.compile(r"\b(?:nil|none|no)\b", re.I)
_EXPLAINS = re.compile(
    r"\b(?:is|are|be) (?:not )?(?:recogni[sz]ed|disclosed|measured|calculated|computed|those)\b|"
    r"\bpossible obligation|\bdoes not recogni[sz]e|\bmeans\b|\brefers to\b", re.I,
)  # fmt: skip
"""What a word means or how it is counted, and not how much it is."""
_SEE = re.compile(
    r"\bsee\b.{0,160}\b(?:page|note|section)\b|\brefer(?:red)?\s+to\b|\.{6}|…{3}", re.I
)
_POLICY = re.compile(
    r"polic(?:y|ies)|significant accounting|critical audit|key audit|estimates|judg(?:e)?ment|"
    r"definitions|abbreviations|forward looking|risk factors", re.I,
)  # fmt: skip
_CHANGE = re.compile(
    r"\b(?:growth|grew|grown|rose|fell|change|increased?|decreased?|variance|yoy|y-o-y)\b", re.I
)
_PART = re.compile(r"\b(?:proportion|contribut\w+|share|part)\b|\d\s?% (?:of|to)\b", re.I)
_MONEY = re.compile(
    r"₹|`|\b(?:rs|inr|usd|crores?|lakhs?|lacs?|millions?|billions?|mn|cr)\b|\d,\d{2,3}|"
    r"\d\.\d\d\b", re.I,
)  # fmt: skip
_SIDE = re.compile(r"(?:₹ in \w+\s*)?[*#^]|(?:[\d.,%₹]+\s+){5,}[A-Za-z]")
"""A footnote, which says how something was counted, or what is left of a chart."""
_RATIO = re.compile(r"\bratio\b", re.I)
_ONLY_SHARES = re.compile(r"(?<![\d.,])\d[\d.,]*\s?%")
_GROUP = re.compile(r"\b(?:group|consolidated)\b", re.I)
_ALONE = re.compile(r"\bstandalone\b", re.I)
_SPANS = {
    "nine months": re.compile(r"\bnine months\b|\b9M\b", re.I),
    "half year": re.compile(r"\bhalf[- ]year\b|\bsix months\b|\bH[12]\b", re.I),
    "quarter": re.compile(r"\bquarter\b|\bQ[1-4]\b|\bthree months\b", re.I),
    "year": re.compile(r"\byear\b|\bFY\s?\d|\b20\d\d-\d\d\b", re.I),
}
_ASKS_FIGURE = re.compile(
    r"\bhow (?:much|many|large|high|big)\b|\b(?:amount|number|total|value|size) of\b|\brate\b|"
    r"\bratio\b|\bmargins?\b|\bshare of\b|\bpercent|\bper share\b|%|\bcosts?\b|\bcount\b|"
    r"\bprices?\b|\bhighest\b|\blowest\b|\baverage\b", re.I,
)  # fmt: skip
_ASKS_SHARE = re.compile(
    r"\bratio\b|\brate\b|\bmargins?\b|\bpercent|%|\bwhat (?:share|part|stake)\b|\butili[sz]ation\b",
    re.I,
)
_ASKS_MONEY = re.compile(r"\bhow much\b(?!\s+capacity)|\bmoney\b|\bamount\b", re.I)
_ASKS_COUNT = re.compile(r"\bnumber\b|\bcount\b", re.I)
_ASKS_NAME = re.compile(r"\bwho\b|\bwhich (?:compan|bank|person|firm)|\bnames? of\b", re.I)
_ASKS_DAY = re.compile(r"\bwhen\b|\bwhat (?:date|day)\b|\bwhich day\b", re.I)
_HEAD = re.compile(
    r"(?:what|which|how\s+(?:much|many|large|high|big|long))\s+(?:(?:is|are|was|were|the|total)\s+)*"
    r"(.+?)(?=\s+(?:of|for|in|on|from|at|to|by|with|during|per|did|do|does|is|are|was|were|has|have|"
    r"had|will|went|came|come|go|goes)\b|\W*$)", re.I,
)  # fmt: skip
_QUESTION = re.compile(
    r"\?|^\W*(?:how|what|which|who|whom|whose|when|where|why|is|are|was|were|has|have|had|do|does|"
    r"did|can|could|will|would|should|may|in|on|by|for|to|show|tell|give|find|list|name)\b",
    re.I,
)
_ADDRESS = re.compile(r"\S*(?:www\.|https?:|@)\S*|\S+(?:/\S+){2,}")
_NAME = re.compile(
    r"\b[A-Z][\w.]*(?:\s+(?:&\s+)?[A-Z][\w.]*)+(?:\s*(?:&|and)\s+(?:Co\b\.?|Associates|Company))?"
)
_GENERIC = frozenset(stems("""
red herring draft prospectus equity share shares company board directors committee act audit
financial statements statement chartered accountants issue offer bid bidder bidders allotment advice
designated stock exchange public account internal control controls companies annual report general
meeting section note restated limited auditor registrar india mr ms mrs dr shri independent
chief executive officer managing director secretary corporate governance rules regulations sebi
january february march april may june july august september october november december
"""))  # fmt: skip
_SEGMENT, _INCOME, _SALES = (
    tuple(stems(x)) for x in ("segment", "total income", "revenue from operations")
)
_UNIT_WORDS = frozenset(stems("rs inr usd lakhs lacs crores crore millions million thousand mn cr"))


@dataclass(frozen=True)
class Asked:
    concepts: list[tuple[Phrase, list[Phrase]]]
    """What was asked for, each with the other names of the same thing."""
    figure: bool
    share: bool
    name: bool
    day: bool
    change: bool
    money: bool = False
    periods: tuple[str, ...] = ()
    span: str = ""
    total: bool = False
    whole_group: bool | None = None
    """The figures of the group, those of the company alone, or nothing said."""
    alone: bool = False
    """One thing and nothing else, such as "Related party transactions": its table is the answer."""
    verbs: tuple[str, ...] = ()
    head: frozenset[str] = frozenset()
    """The words of what is asked for, without what it belongs to: the lifespan of the project."""

    @property
    def phrases(self) -> list[Phrase]:
        return [p for names in self.names for p in names]

    @property
    def names(self) -> list[list[Phrase]]:
        """All the names of each thing, first what was asked for."""
        return [
            [c, *same] for c, same in sorted(self.concepts, key=lambda c: not self.is_head(c[0]))
        ]

    def is_head(self, phrase: Phrase) -> bool:
        return bool(self.head) and self.head.issuperset(phrase)


@dataclass(frozen=True)
class Hit:
    score: float
    unit: Unit
    shown: str
    also: list[int] = field(default_factory=list)
    """Other pages on which the same row stands."""


def read(question: str, year_ends: int = 3) -> Asked:
    periods = [(a, b, str(p)) for a, b, p in words.periods(question, year_ends)]
    rest = question
    for a, b, _ in reversed(periods):
        rest = f"{rest[:a]} {rest[b:]}"
    span = next((n for n in _SPANS if re.search(rf"\b{n}\b", rest, re.I)), "")
    rest = re.sub(r"\bnine months\b", " ", rest, flags=re.I)
    concepts = _concepts(rest)
    # "Contingent liabilities" alone asks for the figure, and "promoters" for the names.
    alone = not _QUESTION.search(question)
    role = alone and any(c[0] in same_words.OF_NAMES for c in concepts)
    name, day = role or bool(_ASKS_NAME.search(question)), bool(_ASKS_DAY.search(question))
    share = bool(_ASKS_SHARE.search(question))
    total = bool(re.search(r"\btotal\b", question, re.I))
    a_thing = any(len(c[0]) > 1 or c[1] for c in concepts if c[0] not in same_words.OF_NAMES)
    figure = bool(_ASKS_FIGURE.search(question)) or (
        (a_thing or total) and (alone or bool(re.match(r"\W*what\b", question, re.I)))
    )
    return Asked(
        concepts, figure=(figure or share) and not name and not day,
        share=share, name=name, day=day,
        money=bool(_ASKS_MONEY.search(question)) or (alone and not _ASKS_COUNT.search(question)),
        change=bool(_CHANGE.search(question)),
        periods=tuple(dict.fromkeys(p for _, _, p in periods)), span=span,
        total=total, alone=alone and len(concepts) == 1 and not periods,
        head=_head(rest),
        verbs=tuple(stems(" ".join(w for w in same_words.plain(rest) if w in same_words.VERBS))),
        whole_group=True if _GROUP.search(question) else False if _ALONE.search(question) else None,
    )  # fmt: skip


def _head(question: str) -> frozenset[str]:
    m = _HEAD.match(question.strip())
    return frozenset(w for w in stems(m[1]) if not same_words.is_small(w)) if m else frozenset()


def _concepts(text: str) -> list[tuple[Phrase, list[Phrase]]]:
    """The things that have a name in filings, the longest first, then the words that are left."""
    said = stems(text)
    small = [same_words.is_small(w) for w in same_words.plain(text)]
    taken = [False] * len(said)
    found: list[tuple[Phrase, list[Phrase]]] = []
    for phrase in sorted({p for g in same_words.GROUPS for p in g}, key=lambda p: (-len(p), p)):
        for at in range(len(said) - len(phrase) + 1):
            here = slice(at, at + len(phrase))
            if any(taken[here]) or tuple(said[here]) != phrase:
                continue
            taken[here] = [True] * len(phrase)
            if any(phrase in same for _, same in found):
                continue  # "capital adequacy ratio (CRAR)" is one thing.
            same = [p for g in same_words.GROUPS if phrase in g for p in g if p != phrase]
            found.append((phrase, list(dict.fromkeys(same))))
    return _of_a_segment(found) + [
        ((w,), []) for w, done, little in zip(said, taken, small, strict=True)
        if not done and not little
    ]  # fmt: skip


def _of_a_segment(
    found: list[tuple[Phrase, list[Phrase]]],
) -> list[tuple[Phrase, list[Phrase]]]:
    """Accounts give the revenue of a segment. People ask for the total income of a division."""
    if not any(_SEGMENT in (phrase, *same) for phrase, same in found):
        return found
    sales = next(g for g in same_words.GROUPS if _SALES in g)
    return [
        (phrase, [*same, *sales] if _INCOME in (phrase, *same) else same) for phrase, same in found
    ]


# Weighing


def find(question: str, pieces: Sequence[dict], *, period: str = "", most: int = 12) -> list[Hit]:
    """The best first. `period` is that of the filing: its own year comes before older ones."""
    asked = _with_long_names(read(question), question, pieces)
    if not asked.concepts:
        return []
    held = units_of(pieces)
    worth = _worth(asked, held)
    whole = sum(worth) or 1.0
    common = _common(pieces) if asked.name else frozenset()
    found = []
    for at, u in enumerate(held):
        fits = [_fits(c, u, asked.alone) for c in asked.concepts]
        if not any(f > 0.5 for f in fits):
            continue
        score = sum(w * f for w, f in zip(worth, fits, strict=True)) / whole
        there = {asked.is_head(c[0]) for f, c in zip(fits, asked.concepts, strict=True) if f > 0.4}
        # It speaks of the project and not of its lifespan, or of the lifespan of something else.
        weaker = 0.8 if there < {asked.is_head(c[0]) for c in asked.concepts} else 1.0
        if score > LEAST:
            suits = weaker * _suits(asked, u, period, common)
            found.append((score * suits, u))
            # "Our subsidiary uses some working capital. We put it at 100 crore."
            if asked.figure and suits < 0.6 and at + 1 < len(held):
                both = filing_units.with_next(u, held[at + 1])
                if both and (more := _suits(asked, both, period, common)) > suits:
                    found.append((0.95 * score * more, both))
    found.sort(key=lambda x: (-x[0], x[1].page or 0, x[1].piece, x[1].place))
    return _once(found, asked, most, held)


def _with_long_names(asked: Asked, question: str, pieces: Sequence[dict]) -> Asked:
    """Writes out a short name as the filing itself does: Tamilnadu ... Limited ("TIDCO")."""
    more: dict[str, set[Phrase]] = {}
    for short in set(re.findall(r"\b[A-Z][A-Z&]{2,}\b", question)):
        full = re.compile(
            r"((?:[A-Z][\w&.]*\s+(?:(?:of|and|for)\s+)?){2,9})"
            rf"\(\s*(?:the\s+)?[“\"'‘]?{re.escape(short)}\b"
        )
        for p in pieces:
            if short in p["text"] and (m := full.search(p["text"])):
                said = [w for w in stems(m[1]) if w not in ("limit", "ltd", "privat")]
                more.setdefault(stems(short)[0], set()).add(tuple(said))
    if not more:
        return asked
    concepts = [(c, [*same, *more.get(c[0], ())] if len(c) == 1 else same)
                for c, same in asked.concepts]  # fmt: skip
    return dataclasses.replace(asked, concepts=concepts)


def _worth(asked: Asked, held: Sequence[Unit]) -> list[float]:
    """A rare word says more than one that stands in every row."""
    count: Counter[int] = Counter()
    for u in held:
        own = set(u.own)
        for n, (phrase, same) in enumerate(asked.concepts):
            if any(own.issuperset(p) for p in (phrase, *same)):
                count[n] += 1
    return [
        math.log(1 + (len(held) + 1) / (count[n] + 1)) * (1 + 0.3 * (len(c[0]) - 1))
        * (HEAD if asked.is_head(c[0]) else 1.0)
        for n, c in enumerate(asked.concepts)
    ]  # fmt: skip


def _fits(concept: tuple[Phrase, list[Phrase]], u: Unit, alone: bool = False) -> float:
    """How well the row or sentence names it, itself or by what stands above."""
    phrase, same = concept
    names = (phrase, *same)
    own = set(u.own)
    best = 0.0
    for p in names:
        if own.issuperset(p):
            near = beside(p, u.own)
            if p == phrase:
                best = max(best, 1.0 if near else 0.6)
            elif near:
                best = max(best, 0.95 if len(p) > 1 else 0.8)
    if best >= 0.95:
        return best
    if not best and len(phrase) > 1:
        best = 0.5 * sum(w in own for w in phrase) / len(phrase)
    both = u.around | own
    if any(both.issuperset(p) for p in names):
        best = max(best, 0.5)
        if any(filing_units.is_named(p, over) for p in names for over in u.over):
            # Under the heading "Contingent liabilities" its total is the thing itself.
            best = max(best, 0.95 if TOTAL.match(u.label) else 0.8)
            if alone:
                best = max(best, 0.9)
    if u.head and best < 0.9 and columns(names, u):
        best = 0.9
    if best < 0.45 and u.before and any(beside(p, u.before) for p in names):
        best = 0.45
    return best


def _suits(asked: Asked, u: Unit, period: str, common: frozenset[str]) -> float:
    """Whether it is the kind of answer that was asked for."""
    bare = " ".join(u.text.split(" | ")[1:]) if u.row else _ADDRESS.sub(" ", u.text)
    bare = _NO_AMOUNT.sub(" ", bare)
    figure = 1.0 if _LARGE.search(bare) else 0.85 if re.search(r"\d", bare) else 0.0
    score = 1.0
    if asked.figure:
        score *= figure or (0.75 if _NIL.search(u.text) else 0.35)
        score *= 0.6 if _EXPLAINS.search(u.text) else 1.0
        about = f"{u.text} {u.unit} {' '.join(u.head)} {u.group}"
        if asked.share and not _PERCENT.search(about) and "ratio" not in u.own:
            score *= 0.65
        if asked.money and not _MONEY.search(f"{bare} {u.unit}"):
            score *= 0.75
        if not asked.share and u.row and _RATIO.search(u.label):
            score *= 0.75
        if asked.money and u.row and _ASKS_COUNT.search(u.label):
            score *= 0.8
        if _SIDE.match(u.text):
            score *= 0.5
        if not asked.share and not u.row and not _LARGE.search(_ONLY_SHARES.sub(" ", bare)):
            score *= 0.7  # A part of the thing, or how it changed, and not how much it is.
    elif u.row and not figure and not (asked.name or asked.day):
        score *= 0.7
    if asked.name:
        names = _names(asked, u, common)
        score *= 1.0 if names > 1 else 0.95 if names else 0.4
    if asked.day:
        days = [p for _, _, p in words.periods(u.text) if p.kind in ("day", "month")]
        score *= 1.0 if days else 0.4
    if _POLICY.search(u.section) and not asked.name:
        score *= 0.75
    if _SEE.search(u.text):
        score *= 0.6
    if _CHANGE.search(u.label) and not asked.change:
        score *= 0.85 if u.row or asked.share else 0.92
    if asked.total and "total" not in u.own:
        score *= 0.9
    if asked.verbs and not any(v in u.own for v in asked.verbs):
        score *= 0.94
    return score * _short(asked, u) * _of_period(asked, u, period) * _of_group(asked, u)


def _common(pieces: Sequence[dict]) -> frozenset[str]:
    """The words this filing also writes in small letters. A name has one that it never does."""
    return frozenset(
        w for p in pieces for w in re.findall(r"\b[a-z]{2,}\b", _ADDRESS.sub(" ", p["text"]))
    )


def _names(asked: Asked, u: Unit, common: frozenset[str]) -> int:
    """How many names it holds, without the thing itself in capital letters."""
    said = {w for p in asked.phrases for w in p}
    text = re.sub(r"[“\"][^”\"]{0,80}[”\"]", " ", u.text)
    return sum(
        any(
            w not in common and stems(w)[0] not in said and stems(w)[0] not in _GENERIC
            for w in same_words.plain(m[0])
            if len(w) > 2 and w.isalpha()
        )
        for m in _NAME.finditer(text)
    )


def _of_group(asked: Asked, u: Unit) -> float:
    if asked.whole_group is None:
        return 1.0
    about = f"{u.section} {u.text}"
    right, wrong = (_GROUP, _ALONE) if asked.whole_group else (_ALONE, _GROUP)
    return 1.0 if right.search(about) else 0.8 if wrong.search(about) else 0.95


def _is_part(asked: Asked, u: Unit) -> bool:
    """A row of the table with this name."""
    return any(filing_units.is_named(p, over) for p in asked.phrases for over in u.over)


def _short(asked: Asked, u: Unit) -> float:
    """A row that is named exactly so comes before one that also names other things."""
    said = {w for p in asked.phrases for w in p}
    if asked.alone and u.row and _is_part(asked, u):
        return 0.95
    label = [
        w for w in stems(u.label)
        if not w[0].isdigit() and not same_words.is_small(w) and w not in _UNIT_WORDS
    ]  # fmt: skip
    if not label:
        return 1.0 if TOTAL.match(u.label) else 0.8
    part = sum(w in said for w in label) / len(label)
    return 0.7 + 0.3 * part if u.row else 0.8 + 0.2 * min(1.0, 2.5 * part)


def _of_period(asked: Asked, u: Unit, period: str) -> float:
    over = f"{' '.join(u.head)} {u.section}"
    if asked.span and not _SPANS[asked.span].search(over if u.row else u.text):
        return 0.8
    said = {str(p) for _, _, p in words.periods(f"{over} {u.text}")}
    if asked.periods:
        if any(_same_period(p, s) for p in asked.periods for s in said):
            named = u.row and any(_same_period(p, str(s)) for p in asked.periods
                                  for _, _, s in words.periods(u.label))  # fmt: skip
            return 1.2 if named else 1.0  # The row of that month.
        return 0.75 if said else 0.85
    # An offer document has a date and no period of its own.
    if (
        period[:1] in ("F", "Q", "H", "9")
        and said
        and not any(_same_period(period, s) for s in said)
    ):
        return 0.85
    return 1.0


def _same_period(one: str, other: str) -> bool:
    if one == other or (other.isdigit() and one == f"FY{other}"):
        return True
    days = [p.last_day() for p in (words.period(one), words.period(other)) if p]
    return len(days) == 2 and days[0] is not None and days[0] == days[1]


def _once(
    found: list[tuple[float, Unit]], asked: Asked, most: int, held: Sequence[Unit]
) -> list[Hit]:
    """The same row on three pages is one answer that names the other pages."""
    kept: dict[tuple, Hit] = {}
    for score, u in found:
        key = (" ".join(stems(u.label))[:80], tuple(_FIGURE.findall(u.text))[:4])
        if key in kept:
            if u.page and u.page != kept[key].unit.page and u.page not in kept[key].also:
                kept[key].also.append(u.page)
        elif len(kept) < most:
            text = filing_units.shown(u, asked.names)
            kept[key] = Hit(score, u, f"{text} {_reply(u, held)}".strip())
    return list(kept.values())


def _reply(u: Unit, held: Sequence[Unit]) -> str:
    """In the record of a call the answer stands behind the question."""
    if u.row or not u.text.rstrip().endswith("?"):
        return ""
    at = next((n for n, v in enumerate(held) if v is u), len(held))
    said: list[str] = []
    for v in held[at + 1 : at + 5]:
        if v.row or v.text.rstrip().endswith("?") or len(" ".join(said)) > 300:
            break
        said.append(v.text)
    return " ".join(said)

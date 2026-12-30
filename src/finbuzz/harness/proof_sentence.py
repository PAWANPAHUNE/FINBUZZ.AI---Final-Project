"""Reads what a sentence claims with each of its numbers, and compares it with the saved figures.

A number is proven only when company, measure, period, unit, currency, sign and value are all clear
from the words, the saved figures agree on one answer, and no word around it is left over.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import cached_property

from finbuzz.files import finance_words as words
from finbuzz.files import units
from finbuzz.files.finance_words import Period
from finbuzz.harness import numbers, proof_names
from finbuzz.harness import proof_vocabulary as vocabulary
from finbuzz.harness.numbers import Number
from finbuzz.harness.proof_known import WHICH_BASIS, Known, Shelf, settle

Span = tuple[int, int]
_REFERENCE = re.compile(
    r"\b(?:page|p\.|pp\.|row|column|note|section|table|item|step|chapter)\s{0,9}\d{1,6}", re.I
)
_ABOUT = re.compile(
    r"\b(?:about|around|roughly|approximately|approx\.?|nearly|almost|close to|some|करीब|लगभग)"
    r"\s{0,3}$", re.I
)  # fmt: skip
_OVER = re.compile(r"\b(?:more than|over|above|at least|exceeding|exceeded|crossed)\s{0,3}$", re.I)
_UNDER = re.compile(r"\b(?:less than|under|below|at most|up to)\s{0,3}$", re.I)
_LEVEL = re.compile(r"\b(?:to|from|at|was|were|is|stood)\s{0,3}$", re.I)
_COMPARES = re.compile(
    r"\b(?:from|against|compared (?:with|to)|than|versus|vs\.?|unlike|since|until|before|after)"
    r"\s{1,3}(?:(?:in|for|on|at)\s)?(?:the\s)?"
    r"(?:about\s|around\s|nearly\s|some\s|year\s|end\sof\s)?$", re.I
)  # fmt: skip
_COMPARED = re.compile(
    r"\b(?:from|against|compared|than|versus|vs|over|earlier|previous|last|ago|since|until|unlike)"
    r"\b|;", re.I
)  # fmt: skip
_MORE_AFTER = re.compile(
    rf"\s{{0,3}}(?:(?P<rise>{vocabulary.RISE}|more)|(?P<fall>{vocabulary.FALL}|less))\b", re.I
)
_AT_LEAST = re.compile(r"\b(?:at least|crossed|at most|up to)\s{0,3}$", re.I)
_UP_FROM = re.compile(r"\s{0,3}(?:up|down)\s{1,3}(?:from|against|compared)\b", re.I)
_NO_CHANGE = re.compile(r"\b(?:to|into|from|was|were|is|with|and|at|than)\b", re.I)
_BEAT = re.compile(
    r"\b(?:beats?|overtook|outpaced|outgrew|topped|led|trailed|passed|ahead of|behind)\s{1,3}"
    r"(?:\w{1,30}\s)?$", re.I,
)  # fmt: skip
_BASIS = re.compile(r"\b(consolidated|standalone)\b", re.I)
_IT = re.compile(
    r"\b(?:it|this|that|which|the figure)\s{1,3}(?:was|is|stood|rose|fell|grew|had been|came)\b",
    re.I,
)
_ITS = re.compile(r"\b(?:its?|the company)\b", re.I)
_AMOUNT_WORDS = (
    r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|"
    r"fifty|sixty|seventy|eighty|ninety|hundred|thousand|half a|a few|few|several|a"
)
_SPELLED = re.compile(
    rf"\b(?:(?:{_AMOUNT_WORDS})[\s-]{{1,3}}){{1,8}}(?:lakh|crore|million|billion|trillion|"
    r"per ?cent|rupees|dollars)s?\b"
    r"|\b(?:doubled|tripled|trebled|quadrupled|halved|twice|thrice|\w{2,9}fold)\b",
    re.I,
)
_VERSUS = [
    ("year", re.compile(
        r"\b(?:yoy|y-o-y|y/y|year[- ](?:on|over)[- ]year|"
        r"(?:over|from|than|on|compared with) (?:the )?(?:previous|prior|last|preceding) year)\b",
        re.I,
    )),
    ("quarter", re.compile(
        r"\b(?:qoq|q-o-q|q/q|quarter[- ](?:on|over)[- ]quarter|"
        r"sequentially|sequential|"
        r"(?:over|from|than|on) (?:the )?(?:previous|prior|last|preceding) quarter)\b",
        re.I,
    )),
]  # fmt: skip
_OF_A_SPAN = {"annual": "FY", "yearly": "FY", "quarterly": "Q", "monthly": "-", "daily": "-"}
_DIGITS = re.compile(r"\d[\d,.]{0,40}")
_TO = re.compile(r"\bto\s{0,3}$", re.I)
_BORDER = re.compile(r";|\b(?:and|while|whereas|but)\b|,(?!\d)", re.I)
_MOST_NUMBERS = 30
_LARGEST_ROUNDING = Decimal("0.025")
_NEAR_BOUND = Decimal("0.05")
"""More than 5,200 is said of 5,234, not of 9,000."""

NOT_UNDERSTOOD = "the text has words around this number that Finbuzz does not understand"
NOT_SO = "the text does not state this as a fact about the company"
CHANGE = "this is by how much something changed, and that is not a saved figure"
DIRECTION = "the saved figures do not show that it rose or fell like that"
NO_COMPANY = "the text does not say which company"
WHICH_PERIOD = "the text does not say which period"
WHICH_MEASURE = "the text does not say what this number is"
OTHER_VALUE = "the saved figure has another value"
NOWHERE = "no accounts in the file, consolidated or standalone, have this value"
"""The text leaves the accounts open, but it is wrong for each of them."""
IN_NO_PERIOD = "the text names no period, and no period in the file has this value"
ANOTHER = "the text speaks of another organisation here, so it is not clear whose figure this is"
TAKEN_BACK = "the next sentence may say that this is another figure"


@dataclass
class Topic:
    """What the text is speaking of, carried from one sentence to the next."""

    company: str | None = None
    period: Period | None = None
    metric: str = ""
    typed: str | None = None
    """The company in the form. It holds until the text speaks of another organisation."""
    another: bool = False
    """The last sentence with a name had another organisation in it."""


@dataclass(frozen=True)
class Seen:
    """One number of a sentence and what became of it."""

    start: int
    end: int
    why: str = ""
    known: Known | None = None
    count: bool = False
    """Seen, but it is no figure that could be checked: 3 plants, COVID-19."""
    differs: bool = False
    """All of it is clear, and `known` has another value."""
    number: Number | None = None
    metric: str = ""
    period: Period | None = None


@dataclass(frozen=True)
class _Claim:
    company: str | None = None
    """Empty when the text names a company that has no saved figure."""
    metric: str = ""
    at: Span | None = None
    """Where the measure is named."""
    period: Period | None = None
    growth: int = 0
    """1 or -1 when the number says by how many percent it changed."""
    loss: bool = False
    versus: str = ""
    why: str = ""
    """Set when the words are not clear."""


@dataclass
class Sentence:
    text: str
    shelf: Shelf
    topic: Topic
    quotes: list[Span]
    doubted: bool = False
    """The sentence before or after says that this one is not so."""
    before: Sentence | None = field(default=None, repr=False)
    after: Sentence | None = field(default=None, repr=False)
    shown: list[Number] = field(init=False)

    def __post_init__(self) -> None:
        text, years = self.text, self.shelf.year_ends
        self.periods = [x for x in words.periods(text, years) if not self._quoted((x[0], x[1]))]
        self.metrics = [
            x for x in words.measures(text, self.shelf.labels)
            if not _hits((x[0], x[1]), [*self.quotes, *((a, b) for a, b, _ in self.periods)])
        ]  # fmt: skip
        self.versus = [(m.start(), m.end(), n) for n, p in _VERSUS for m in p.finditer(text)]
        dated = [(a, b) for a, b, _ in self.periods]
        measured = [(a, b) for a, b, _ in self.metrics]
        self.companies = [
            (a, b, c)
            for a, b, c in words.companies(
                text, self.shelf.names, [*dated, *measured, *self.quotes]
            )
            if c or len(text[a:b].split()) > 1 or not proof_names.is_plain(text[a:b])
        ]
        self.passed = [*dated, *self.quotes, *(m.span() for m in _REFERENCE.finditer(text))]
        self.shown = [n for n in numbers.find(text) if not _hits((n.start, n.end), self.passed)]
        self.paired = bool(re.search(r"\brespectively\b", text, re.I))
        self.whole = [self._whole(n) for n in self.shown]
        self.known_words = [
            *self.passed, *dated, *measured, *self.whole,
            *((a, b) for a, b, _ in self.companies), *(m.span() for m in _BASIS.finditer(text)),
        ]  # fmt: skip

    # Who is spoken of

    @cached_property
    def _clear(self) -> list[Span]:
        """What is no name: periods, measures and the companies that have figures here."""
        return [
            *((a, b) for a, b, _ in self.periods), *((a, b) for a, b, c in self.companies if c),
            *((a, b) for a, b, name in self.metrics
              if name in words.MEASURES or proof_names.is_a_phrase(self.text[a:b])),
        ]  # fmt: skip

    def names_another(self, *, strict: bool = True) -> bool:
        return any(not c for _, _, c in self.companies) or proof_names.speaks_of_another(
            self.text, self._clear, strict=strict
        )

    @cached_property
    def _names_another(self) -> bool:
        return self.names_another()

    def _whose(self) -> str:
        """Why it is not clear that this sentence speaks of the company, or nothing."""
        if any(c for _, _, c in self.companies):
            return ANOTHER if self.names_another(strict=False) and not self.paired else ""
        # A company that the text itself has named before is not undone by the next sentence.
        near = (self.before, self.after if self.topic.company is None else None)
        beside = any(s is not None and s._names_another for s in near)
        return ANOTHER if self.topic.another or beside or self._names_another else ""

    @cached_property
    def _taken_back(self) -> bool:
        parts = [
            (t, bool(re.search(r"\d", t)), proof_names.speaks_of_another(t, [], strict=False))
            for t in proof_names.tails(self.text)
        ]
        if (s := self.after) is not None:
            figures = [i for i, n in enumerate(s.shown) if not s._is_count(i, n)]
            parts.append((s.text, bool(figures), s.names_another(strict=False)))
        return any(
            proof_names.takes_back(t, has_figure=has, names_another=other)
            for t, has, other in parts
        )

    def _quoted(self, span: Span) -> bool:
        return _hits(span, self.quotes)

    def _whole(self, n: Number) -> Span:
        """With the currency before and after it."""
        before, after = units.money_before(self.text, n.start), units.money_after(self.text, n.end)
        return (before.start() if before else n.start, after.end() if after else n.end)

    # All numbers

    def read(self) -> list[Seen]:
        if len(self.shown) > _MOST_NUMBERS:
            self.topic.company = self.topic.period = None
            why = "the sentence is too long to be checked. Split it"
            return [Seen(n.start, n.end, why) for n in self.shown]
        claims = [self._claim(i, n) for i, n in enumerate(self.shown)]
        found = []
        wrong = self._wrong_way()
        for i, n in enumerate(self.shown):
            if self._is_count(i, n):
                found.append(Seen(n.start, n.end, "this is not a figure of a report", count=True))
                continue
            why, known = self._judge(i, n, claims[i])
            if not why and i in wrong:
                why = DIRECTION
            found.append(Seen(
                n.start, n.end, why, known, differs=why == OTHER_VALUE, number=n,
                metric=claims[i].metric, period=claims[i].period,
            ))  # fmt: skip
        for m in _SPELLED.finditer(self.text):
            if not _hits(m.span(), [*self.quotes, *self.whole]):
                why = "an amount in words cannot be checked. Write it in digits"
                found.append(Seen(m.start(), m.end(), why))
        done = [*self.passed, *self.whole, *((s.start, s.end) for s in found),
                *(m.span() for m in numbers.LIST_MARK.finditer(self.text))]  # fmt: skip
        found += [
            Seen(m.start(), m.start() + len(m[0].rstrip(".,")), "this was not checked", count=True)
            for m in _DIGITS.finditer(self.text) if not _hits(m.span(), done)
        ]  # fmt: skip
        self._remember()
        return found

    def _remember(self) -> None:
        clear = not self._left_over(0, len(self.text))
        named = {c for _, _, c in self.companies}
        if named or self._names_another:
            self.topic.another = len(named) != 1 or "" in named or self._names_another
        if named:
            self.topic.company = named.pop() if len(named) == 1 else None
        elif not clear and not _ITS.search(self.text):
            self.topic.company = None
        dated = {p for _, _, p in self.periods}
        if dated:
            self.topic.period = dated.pop() if len(dated) == 1 else None
        elif not clear:
            self.topic.period = None
        measured = {m for _, _, m in self.metrics}
        self.topic.metric = measured.pop() if len(measured) == 1 else ""

    def _is_count(self, i: int, n: Number) -> bool:
        """Three segments, 6 states: a small count of things."""
        if not n.plain or abs(n.value) > numbers.SMALL or self.whole[i] != (n.start, n.end):
            return False
        if not self.metrics or self._named_right_before(i):
            return not self.metrics
        follows = re.match(r"\s{1,3}([^\W\d_]{1,40})", self.text[n.end : n.end + 50])
        return bool(follows) and not _hits((n.end + 1, n.end + 2), self.known_words) and (
            follows[1].lower() not in vocabulary.NEUTRAL
            and not vocabulary.MOVED.fullmatch(follows[1])
        )  # fmt: skip

    def _named_right_before(self, i: int) -> bool:
        """ "EPS was 9": the number is what the measure is."""
        start = self.whole[i][0]
        ends = [b for _, b, _ in self.metrics if self._before(i) <= b <= start]
        if not ends:
            return False
        gap = vocabulary.WORD.findall(self.text[ends[-1] : start].lower())
        apart = gap and gap[-1] in ("from", "in", "across", "with", "by", "over", "and", "at")
        return not apart and not self._left_over(ends[-1], start)

    def _before(self, i: int) -> int:
        """Where the number before this one ends."""
        return self.shown[i - 1].end if i else 0

    def _after(self, i: int) -> int:
        return self.shown[i + 1].start if i + 1 < len(self.shown) else len(self.text)

    def _pair(self, i: int, mentions: list) -> tuple | None:
        return mentions[i] if self.paired and len(mentions) == len(self.shown) else None

    # One claim

    def _claim(self, i: int, n: Number) -> _Claim:
        at, name, why = self._measure(i, n)
        moved = self._moved(i, n)
        percent = len(n.also) > 1
        if percent and not moved:
            name = words.SHARE_OF.get(name, name)
        claim = _Claim(
            company=self._company(i, n), metric=name, at=at, why=why,
            loss=bool(at and name in words.SIGNED
                      and words.LOSS.search(self.text[at[0] : at[1]])),
        )  # fmt: skip
        if moved and not percent:
            return replace(claim, why=why or CHANGE)
        if moved:
            growth = name if name.endswith("growth") or not name else f"{name} growth"
            when, versus, unclear = self._growth_period(i, n)
            if claim.loss:
                unclear = NOT_UNDERSTOOD  # "The loss grew 8%": is that good or bad?
            return replace(claim, metric=growth, growth=moved, period=when, versus=versus,
                           why=why or unclear)  # fmt: skip
        when, unclear = self._period(i, n)
        return replace(claim, period=when, why=why or unclear)

    def _company(self, i: int, n: Number) -> str | None:
        if pair := self._pair(i, self.companies):
            return pair[2]
        # In "Beta beat Alpha with 500 crore" the one that beat is the one that is spoken of.
        before = [
            c for at, (a, _, c) in enumerate(self.companies)
            if a < n.start and not (at and _BEAT.search(self.text, max(0, a - 60), a))
        ]  # fmt: skip
        after = [c for a, _, c in self.companies if a > n.start]
        if before or after:
            return before[-1] if before else after[0]
        return self.topic.typed if self.topic.company is None else self.topic.company

    def _measure(self, i: int, n: Number) -> tuple[Span | None, str, str]:
        """Where the measure of this number is named, its name, and what is unclear."""
        if pair := self._pair(i, self.metrics):
            return (pair[0], pair[1]), pair[2], ""
        since, until = self._before(i), self._after(i)
        if i and (taken := self._close(i - 1)):
            since = taken[1]
        before = [x for x in self.metrics if x[1] <= n.start and x[0] >= since]
        after = [x for x in self.metrics if n.end <= x[0] < until]
        if close := self._close(i):
            if before and self.text[self.whole[i][1] : close[0]].strip() == "":
                return None, "", WHICH_MEASURE
            return (close[0], close[1]), close[2], ""
        if before:
            for a, b in zip(before, before[1:], strict=False):
                joint = self.text[a[1] : b[0]]
                if a[2] != b[2] and re.fullmatch(r"\W{0,5}(?:and|or|&)?\W{0,5}(?:its\s|the\s)?",
                                                 joint, re.I):  # fmt: skip
                    return None, "", WHICH_MEASURE
            a, b, name = before[-1]
            return (a, b), name, ""
        earlier = [x for x in self.metrics if x[1] <= n.start]
        if earlier:
            a, b, name = earlier[-1]
            return (a, b), name, ""
        if after:
            a, b, name = after[0]
            return (a, b), name, ""
        if not self.metrics and _IT.search(self.text[: n.start]):
            return None, self.topic.metric, ""
        return None, "", ""

    def _close(self, i: int) -> tuple | None:
        """The measure right behind a number: "500 crore of revenue"."""
        end, until = self.whole[i][1], self._after(i)
        return next((x for x in self.metrics if end <= x[0] < until and re.fullmatch(
            r"\s{0,3}(?:growth\s)?(?:(?:of|in)\s{1,3}(?:the\s|total\s|its\s)?)?",
            self.text[end : x[0]], re.I)), None)  # fmt: skip

    def _moved(self, i: int, n: Number) -> int:
        """1 or -1 when the number itself is a change: "rose 8%", "Rs 5 crore more"."""
        tail = self.text[self.whole[i][1] :]
        head = self.text[: self.whole[i][0]]
        after = _MORE_AFTER.match(tail)
        if after and not (len(n.also) == 1 and _UP_FROM.match(tail)):
            return 1 if after["rise"] else -1
        if _LEVEL.search(head):
            return 0
        clause = re.split(r"[;:]|,(?!\d)", head)[-1]
        verbs = list(vocabulary.MOVED.finditer(clause))
        if not verbs:
            return 0
        between = clause[verbs[-1].end() :]
        if re.search(r"\d", _without_periods(between)) or _NO_CHANGE.search(between):
            return 0
        return 1 if verbs[-1]["rise"] else -1

    # Periods

    def _compared_with(self, a: int) -> bool:
        return bool(_COMPARES.search(self.text, max(0, a - 40), a))

    def _period(self, i: int, n: Number) -> tuple[Period | None, str]:
        if pair := self._pair(i, self.periods):
            return pair[2], ""
        if (both := self._from_to()) is not None:
            return both[i], ""
        since = self._before(i)
        attached, gap = self._attached(i)
        if self._compared_with(self.whole[i][0]):
            return (attached[2], "") if attached else (None, WHICH_PERIOD)
        own = [x for x in self.periods if x[1] <= n.start and not self._compared_with(x[0])]
        if attached:  # "500 crore in FY2025, 450 crore in FY2024": each has its own.
            taken = [self._attached(j)[0] for j in range(i)]
            own = [x for x in own if x not in taken]
        near = {x[2] for x in own if x[0] >= since} or {x[2] for x in own}
        if len(near) > 1:
            return None, WHICH_PERIOD
        before = next(iter(near), None)
        if attached and (before is None or before == attached[2]):
            return attached[2], ""
        if attached and "," not in gap:
            return None, WHICH_PERIOD
        if before:
            return before, ""
        # "Profit was 380 crore and revenue 4,812 crore in FY2024."
        later = {x[2] for x in self.periods}
        first = next((x[0] for x in self.periods if x[0] > n.start), 0)
        if len(later) == 1 and first and not _COMPARED.search(self.text, n.end, first):
            return later.pop(), ""
        return self.topic.period, ""

    def _attached(self, i: int) -> tuple[tuple | None, str]:
        """The period that follows a number and belongs to it, and the words between them."""
        n, until = self.shown[i], self._after(i)
        after = next((x for x in self.periods if n.end <= x[0] < until), None)
        gap = self.text[self.whole[i][1] : after[0]] if after else ""
        apart = _COMPARED.search(gap) or vocabulary.MOVED.search(gap) or (
            vocabulary.CONNECTS.search(gap))  # fmt: skip
        return (None if apart else after), gap

    def _from_to(self) -> list[Period] | None:
        """ "Between FY2024 and FY2025 it rose from 450 to 500", or with the periods at the end."""
        if len(self.shown) != 2 or len(self.periods) != 2:
            return None
        a, b = self.shown
        head, between = self.text[: self.whole[0][0]], self.text[a.end : self.whole[1][0]]
        if not re.search(r"\bfrom\s{0,3}$", head, re.I) or not re.fullmatch(
            r"\s{0,3}to\s{0,3}", between, re.I
        ):
            return None
        (_, first_end, first), (second_start, _, second) = self.periods
        together = first_end <= a.start and second_start < a.start or self.periods[0][0] > b.end
        joint = self.text[first_end:second_start]
        if not together or not re.fullmatch(r"\s{0,3}(?:to|and|[-–])\s{0,3}", joint, re.I):
            return None
        return [first, second]

    def _growth_period(self, i: int, n: Number) -> tuple[Period | None, str, str]:
        """The period, what it is compared with, and what is unclear."""
        until = self._after(i)
        said = {name for a, _, name in self.versus if self._before(i) <= a < until}
        # "It grew 8.8% to Rs 5,234 crore in FY2025": the period stands behind the next number.
        if i + 1 < len(self.shown) and re.fullmatch(
            r"\s{0,3}(?:to|at)\s{0,3}", self.text[n.end : self.whole[i + 1][0]], re.I
        ):
            until = self._after(i + 1)
        near = [x for x in self.periods if self._before(i) <= x[0] < until]
        if len({x[2] for x in near}) == 2:
            old, new = sorted({x[2] for x in near}, key=lambda p: (p.year, p.kind))
            step = _step(old, new)
            if not step or said - {step}:
                return None, "", WHICH_PERIOD
            return new, step, ""
        if len(said) > 1 or len(near) > 2:
            return None, "", WHICH_PERIOD
        versus = next(iter(said), "")
        if near:
            if self._compared_with(near[0][0]) or re.search(
                r"\bover\s{1,3}$", self.text[: near[0][0]], re.I
            ):
                return None, "", WHICH_PERIOD
            return near[0][2], versus, ""
        when, why = self._period(i, n)
        return when, versus, why

    # Proof

    def _judge(self, i: int, n: Number, claim: _Claim) -> tuple[str, Known | None]:
        if claim.company == "":
            return "there is no saved figure of this company", None
        if claim.company is None:
            return NO_COMPANY, None
        if why := self._whose():
            return why, None
        if claim.why and claim.why != WHICH_PERIOD:
            return claim.why, None
        if not claim.metric:
            return WHICH_MEASURE, None
        if self.doubted or vocabulary.UNTRUE.search(self.text) or self.text.rstrip().endswith("?"):
            return NOT_SO, None
        if self._taken_back:
            return TAKEN_BACK, None
        found = self.shelf.pick(claim.company, claim.metric)
        if not found:
            return f"there is no saved figure for {claim.metric} of this company", None
        if claim.period is None or claim.why:
            if not self.periods and not claim.growth and self._off_all(i, claim, n, found):
                return IN_NO_PERIOD, None
            return WHICH_PERIOD, None
        known = self._settled(i, found, claim)
        if isinstance(known, str):
            return NOWHERE if known == WHICH_BASIS and self._on_none(i, claim, n) else known, None
        off = _differs(known, claim, n, self._currency(i), self.text)
        if off and off != OTHER_VALUE:
            return off, known
        if why := self._around(i, claim, known):
            return why, known
        if off and known.basis and not self._basis(i):
            return NOWHERE if self._on_none(i, claim, n) else WHICH_BASIS, known
        return off or self._direction(i, claim, known, self._scope(i, claim)[0]), known

    def _settled(self, i: int, found: list[Known], claim: _Claim) -> Known | str:
        when = claim.period
        if when.kind == "calendar" and not any(k.period.strip() == str(when) for k in found):
            return "a year alone does not say which period. Write FY2025 or a day"
        found = self._of_period(found, claim)
        if not found:
            return f"there is no saved figure for {claim.metric} in {when}"
        if claim.growth:
            found = [k for k in found if _versus(k) == _said_versus(claim)]
            if not found:
                return "the text does not say what the growth is compared with"
        return settle(found, self._basis(i))

    def _of_period(self, found: list[Known], claim: _Claim) -> list[Known]:
        return [k for k in found if self.shelf.same_period(k, claim.period, claim.metric)]

    def _on_none(self, i: int, claim: _Claim, n: Number) -> bool:
        """Whether every figure of this measure and period, on any accounts, says otherwise."""
        found = self._of_period(self.shelf.pick(claim.company, claim.metric), claim)
        return bool(found) and not claim.growth and self._off_all(i, claim, n, found)

    def _off_all(self, i: int, claim: _Claim, n: Number, found: list[Known]) -> bool:
        return all(
            _differs(k, claim, n, self._currency(i), self.text) == OTHER_VALUE for k in found
        )

    def _basis(self, i: int) -> str:
        found = _BASIS.findall(self.text[: self.shown[i].start]) or _BASIS.findall(self.text)
        return found[-1].lower() if found else ""

    def _currency(self, i: int) -> str | None:
        """The currency of a number, empty when none is named. None when there are two."""
        start, end = self.whole[i]
        n = self.shown[i]
        before = units.money_before(self.text, n.start)
        own = units.money_before(re.split(r"\d", self.text[n.start : n.end])[0], 9)
        after = units.money_after(self.text, n.end)
        found = {units.currency(m) for m in (before, own, after) if m}
        if start and re.search(r"[A-Za-z]$|[€£¥]\s?$", self.text[:start]):
            return None
        return None if len(found) > 1 else next(iter(found), "")

    def _around(self, i: int, claim: _Claim, known: Known) -> str:
        """Why the words around the number do not allow it, although the figure itself is right."""
        left, right = self._scope(i, claim)
        text = self.text[left:right]
        if any(left <= a < right and c != claim.company for a, _, c in self.companies) and (
            not self.paired
        ):
            return NOT_UNDERSTOOD
        rest = [w.lower() for w in self._left_over(left, right)]
        if known.kind == "per share" and re.search(r"\b(?:per|a|each)\s{1,3}share\b", text, re.I):
            rest = [w for w in rest if w not in ("per", "share", "each")]
        kind = "FY" if claim.period.kind == "FY" else claim.period.kind[0]
        if any(_OF_A_SPAN.get(w, "") != kind for w in rest):
            return NOT_UNDERSTOOD
        if any(left <= a < right for a, _, _ in self.versus) and not claim.growth:
            return NOT_UNDERSTOOD
        if re.search(r"\bbetween\s{0,3}$", self.text[: self.whole[i][0]], re.I) or (
            i and re.search(r"\bbetween\s{0,3}$", self.text[: self.whole[i - 1][0]], re.I)
        ):
            return "a range is not a figure"
        end = re.search(r"[;,.](?!\d)|\b(?:but|while|whereas)\b", self.text[right:])
        clause = self.text[left : right + (end.start() if end else len(self.text))]
        if vocabulary.DENIED.search(clause):
            return "the text says that this is not so"
        return ""

    def _scope(self, i: int, claim: _Claim) -> Span:
        n, until = self.shown[i], self._after(i)
        left = self._before(i)
        if i:
            for m in _BORDER.finditer(self.text, left, n.start):
                if any(m.end() <= a < n.start for a, _, _ in self.metrics):
                    left = m.end()
        else:
            opening = vocabulary.OPENING.match(self.text)
            named = opening and any(a < opening.end() for a, _, _ in [
                *self.metrics, *self.periods, *self.companies])  # fmt: skip
            left = opening.end() if opening and not named else 0
        at = claim.at[1] if claim.at and n.end <= claim.at[0] < until else self.whole[i][1]
        stop = vocabulary.STOP.search(self.text, at, until)
        return left, stop.start() if stop else until

    def _left_over(self, left: int, right: int) -> list[str]:
        """The words that nothing explains."""
        text = list(self.text[left:right])
        for a, b in [*self.known_words, *((a, b) for a, b, _ in self.versus)]:
            for at in range(max(a, left), min(b, right)):
                text[at - left] = " "
        plain = re.sub(r"['’]s?\b", " ", "".join(text))
        return [
            w for w in vocabulary.WORD.findall(plain)
            if w.lower() not in vocabulary.NEUTRAL and not vocabulary.MOVED.fullmatch(w)
        ]  # fmt: skip

    # Directions

    def _wrong_way(self) -> set[int]:
        """The two amounts of "fell from 450 to 500 crore" and "500 crore, down from 450 crore"."""
        wrong = set()
        for i, (a, b) in enumerate(zip(self.shown, self.shown[1:], strict=False)):
            head = self.text[: self.whole[i][0]]
            between = self.text[a.end : self.whole[i + 1][0]]
            if len(a.also) != len(b.also) or ";" in between:
                continue
            own = list(vocabulary.MOVED.finditer(between))
            verbs = own or list(vocabulary.MOVED.finditer(head))
            back = re.search(r"\b(?:from|than)\b[^\d;,]{0,40}$", between, re.I)
            if back:
                old, new = b.value, a.value
                then, now = self._attached(i + 1)[0], self._attached(i)[0]
            elif re.search(r"\bfrom\s{0,3}$", head, re.I) and re.search(
                r"\bto\s{0,3}$", between, re.I
            ):
                old, new = a.value, b.value
                then, now = self._attached(i)[0], self._attached(i + 1)[0]
            else:
                continue
            if then and now and not _is_before(then[2], now[2], self.shelf.year_ends):
                wrong |= {i, i + 1}
            if not verbs or (back and not own and not _TO.search(head)):
                continue
            if new == old or (new > old) != bool(verbs[-1]["rise"]):
                wrong |= {i, i + 1}
        return wrong

    def _direction(self, i: int, claim: _Claim, known: Known, left: int) -> str:
        """ "It rose to 500" needs the figure of the year before."""
        start = self.whole[i][0]
        verbs = list(vocabulary.MOVED.finditer(self.text, left, start))
        between = self.text[self.shown[i].end : self.whole[i + 1][0]] if i + 1 < len(
            self.shown) else ""  # fmt: skip
        if claim.growth or not verbs or re.search(r"\binto\b", self.text[verbs[-1].end() : start]):
            return ""
        if re.search(r"\bfrom\s{0,3}$", between, re.I) or re.search(
            r"\bfrom\s{0,3}$", self.text[:start], re.I
        ):
            return ""  # Both amounts are in the text, and `_wrong_way` has compared them.
        if re.search(r"\bthan\s{0,3}$", self.text[:start], re.I) and not _OVER.search(
            self.text[:start]
        ):
            return NOT_UNDERSTOOD
        when = claim.period
        if when.kind not in ("FY", "Q1", "Q2", "Q3", "Q4", "H1", "H2", "9M"):
            return DIRECTION
        last = replace(when, year=when.year - 1)
        before = settle([
            k for k in self.shelf.pick(claim.company, claim.metric)
            if self.shelf.same_period(k, last, claim.metric)
        ], known.basis)  # fmt: skip
        if isinstance(before, str) or (before.kind, before.currency) != (
            known.kind,
            known.currency,
        ):
            return DIRECTION
        change = known.full - before.full
        change = -change if claim.loss else change
        return "" if change and (change > 0) == bool(verbs[-1]["rise"]) else DIRECTION


def _hits(span: Span, others: list[Span]) -> bool:
    return any(a < span[1] and span[0] < b for a, b in others)


def _without_periods(text: str) -> str:
    for a, b, _ in reversed(list(words.periods(text))):
        text = f"{text[:a]} {text[b:]}"
    return text


def _is_before(old: Period, new: Period, year_ends: int) -> bool:
    ends = old.last_day(year_ends) or old.day, new.last_day(year_ends) or new.day
    return ends[0] < ends[1] if None not in ends else old.year < new.year


def _step(old: Period, new: Period) -> str:
    """Whether these two are one year or one quarter apart."""
    if old.kind == new.kind and new.year - old.year == 1 and old.kind != "calendar":
        return "year"
    order = ["Q1", "Q2", "Q3", "Q4"]
    if old.kind in order and new.kind in order:
        apart = (new.year - old.year) * 4 + order.index(new.kind) - order.index(old.kind)
        return "quarter" if apart == 1 else ""
    return ""


def _versus(k: Known) -> str:
    return k.versus or ("year" if k.period.startswith("FY") else "")


def _said_versus(claim: _Claim) -> str:
    return claim.versus or ("year" if claim.period.kind == "FY" else "")


def _differs(k: Known, claim: _Claim, n: Number, currency: str | None, text: str) -> str:
    percent = len(n.also) > 1
    if percent != (k.kind == "%"):
        return "the saved figure has another unit"
    if n.text.lower().endswith("x") and k.kind != "x":
        return "the saved figure has another unit"
    if currency is None or (currency and currency != k.currency):
        return "the saved figure has another currency" if k.currency or currency is None else (
            "it is not an amount of money")  # fmt: skip
    if not currency and k.currency not in ("", "INR"):
        return "the text does not say the currency"
    shown, step = n.value, n.step
    if len(n.also) > 2:
        shown, step = shown / 100, step / 100
    if (claim.growth < 0 or claim.loss) and shown > 0:
        shown = -shown
    if claim.growth > 0 and k.full < 0:
        return "the saved figure went the other way"
    head = text[max(0, n.start - 40) : n.start]
    if before := units.money_before(head, len(head)):
        head = head[: before.start()]
    return "" if _agrees(shown, k.full, step, head) else OTHER_VALUE


def _agrees(shown: Decimal, value: Decimal, step: Decimal, head: str) -> bool:
    if not value or (shown < 0) != (value < 0):
        return shown == value
    off = (abs(value) - abs(shown)) / abs(value)
    if _OVER.search(head):
        return 0 < off <= _NEAR_BOUND or (not off and bool(_AT_LEAST.search(head)))
    if _UNDER.search(head):
        return -_NEAR_BOUND <= off < 0 or (not off and bool(_AT_LEAST.search(head)))
    if shown == value:
        return True
    if abs(shown - value) * 2 <= step and abs(off) <= _LARGEST_ROUNDING:
        return True
    return bool(_ABOUT.search(head)) and abs(off) <= Decimal("0.01")

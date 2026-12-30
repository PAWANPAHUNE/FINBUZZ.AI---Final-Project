"""Does a figure of an answer belong to the company and the period it is said of?

`numbers` proves that a figure stands somewhere in what the model was given. Here code looks at who
it stands beside: 1,200 crore of Alpha in FY2025 is no proof for Beta, nor for FY2024. Where the
words leave it open, nothing is said against the figure. A quote must stand word for word in what
the model was given.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from finbuzz.files import finance_words as words
from finbuzz.files.finance_words import Period
from finbuzz.harness import numbers, proof_text
from finbuzz.harness.numbers import Number
from finbuzz.harness.proof import find_quote
from finbuzz.harness.proof_names import is_plain, speaks_of_another

NO_QUOTE = "[quote without proof removed]"
_QUOTE = re.compile(r"[\"“”]([^\"“”]{8,1000})[\"“”]")
_SPEAKS = re.compile(
    r"\b(?:says?|said|states?|stated|writes?|wrote|reads?|according|reports?|reported|filings?|"
    r"pages?|quotes?|quoted|notes?|noted|mentions?|mentioned|document|prospectus)\b", re.I
)  # fmt: skip
_SHORTEST = 4
"""Words of a quote."""
_NO_FIRMS = """
emi sip swp stp etf etfs nav pan epf ppf nps fd fds rd gst tds stt ltcg stcg cagr xirr irr pe pb
roe roce roi eps ebitda nifty sensex gdp cpi wpi ipo ipos fpo aum upi kyc ulip elss itr hra lta
usd inr atm rbi sebi nse bse var cvar rsi macd atr sma ema vwap dcf wacc ev emis sips nfo amc
"""
_ABBREVIATIONS = frozenset(_NO_FIRMS.split())
"""Short words in capitals that are no company."""


@dataclass(frozen=True)
class Fact:
    """One figure of a service with its label, and the names of the share it was asked for."""

    text: str
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Known:
    texts: tuple[str, ...] = ()
    """Free words: the question, notes, pages."""
    facts: tuple[Fact, ...] = ()
    free: tuple[str, ...] = ()
    """Results that belong to nobody, such as a sum. A figure that stands here is not judged."""
    slots: tuple[tuple[str, Fact], ...] = ()
    """Places such as {{r3.2}} for figures that no model may see, each with its label."""


@dataclass(frozen=True)
class Wrong:
    number: Number
    theirs: str
    said: str

    def __str__(self) -> str:
        return f"{self.number.text} (this is said of {self.theirs}, not of {self.said})"


@dataclass(frozen=True)
class Quote:
    text: str
    start: int
    end: int

    def __str__(self) -> str:
        return f"{self.text[:80]} (these words are in nothing that you were given)"


@dataclass(frozen=True)
class _Said:
    """One figure in one sentence, with the company and the periods it is said of."""

    number: Number
    whose: tuple[str, ...]
    when: tuple[Period, ...]


def wrong(answer: str, known: Known, *, year_ends: int = words.MARCH) -> list[Wrong]:
    given = [n for f in (*known.facts, *(f for _, f in known.slots)) for n in f.names]
    names = _names([answer, *known.texts], given)
    places = [s for t in known.texts for s in _read(t, names, year_ends)]
    for fact in known.facts:
        places += [_Said(s.number, fact.names, s.when) for s in _read(fact.text, [], year_ends)]
    slots, free = dict(known.slots), [n for t in known.free for n in numbers.find(t)]
    found = []
    for said in _read(answer, names, year_ends, list(slots)):
        if fact := slots.get(said.number.text):
            when = tuple(p for *_, p in words.periods(fact.text, year_ends))
            place = _Said(said.number, fact.names, when)
            if one := _differs(said, [place], given, year_ends):
                found.append(one)
            continue
        bare = numbers.find(re.sub(r"[^\d.,]", "", said.number.text))
        if any(numbers.same(n, k) for n in (said.number, *bare) for k in free):
            continue
        same = [p for p in places if numbers.same(said.number, p.number)]
        if one := _differs(said, same, given, year_ends):
            found.append(one)
    return found


def _differs(
    said: _Said, places: list[_Said], given: Sequence[str], year_ends: int
) -> Wrong | None:
    """Only when every place names somebody, and none of them is the one of the answer."""
    if not places:
        return None
    if said.whose and all(p.whose for p in places):
        mine = [p for p in places if any(alike(a, b) for a in said.whose for b in p.whose)]
        if not mine:
            known = any(alike(a, b) for a in said.whose for b in given)
            if given and not known and all(set(p.whose) <= set(given) for p in places):
                return None  # Perhaps another way to write the same company.
            return Wrong(said.number, places[0].whose[0], said.whose[0])
        places = mine
    if said.when and all(p.when for p in places) and not any(
        _same_time(a, b, year_ends) for p in places for a in said.when for b in p.when
    ):  # fmt: skip
        return Wrong(said.number, str(places[0].when[0]), str(said.when[0]))
    return None


def _same_time(a: Period, b: Period, year_ends: int) -> bool:
    if a == b:
        return True
    if "calendar" in (a.kind, b.kind):  # "In 2025" is loose, so any period of that year will do.
        return a.year == b.year
    # A day or a month may stand for what ends on it. A quarter is never the whole year.
    free = {a.kind, b.kind} & {"day", "month"} or _part(a) == _part(b)
    return bool(free) and (a.day or a.last_day(year_ends)) == (b.day or b.last_day(year_ends))


def _part(period: Period) -> bool:
    return period.kind != "FY"


# What services gave

_SHARE = frozenset({"share", "shares", "company", "symbol", "stock"})
_MOST_CELLS = 5_000


def of_result(answer: Mapping, names: Sequence[str]) -> tuple[list[Fact], list[str]]:
    """The figures of a service's answer with the share each belongs to, and the words of it that
    belong to nobody. In a table of shares each row belongs to its own share."""
    held, free = [], [str(n) for n in answer.get("notes", ())]
    names = tuple(names)
    if names:
        held.append(Fact(str(answer.get("headline", "")), names))
        held += [Fact(_fact(f), names) for f in answer.get("facts", ())]
    else:
        free += [str(answer.get("headline", "")), *map(_fact, answer.get("facts", ()))]
    for table in answer.get("tables", ()):
        columns = [str(c) for c in table["columns"]]
        shares = bool(columns) and columns[0].lower() in _SHARE
        for row in table["rows"]:
            whose = (str(row[0]),) if shares and row else names
            cells = [f"{'' if shares else row[0]} | {c}: {v}"
                     for c, v in zip(columns, row, strict=False) if v is not None]  # fmt: skip
            if whose:
                held += [Fact(cell, whose) for cell in cells]
            else:
                free += cells
            if len(held) + len(free) > _MOST_CELLS:
                return [], [*free, *(f.text for f in held)]  # Too much to compare: nothing is said.
    return held, free


def _fact(fact: Mapping) -> str:
    return f"{fact['label']}: {fact['value']} {fact.get('unit', '')} {fact.get('how', '')}"


# Who a figure is said of


def _read(
    text: str, names: Sequence[str], year_ends: int, slots: Sequence[str] = ()
) -> list[_Said]:
    found, topic = [], ()
    for start, sentence, _ in proof_text.sentences(text):
        even = proof_text.even(sentence)
        times = list(words.periods(even, year_ends))
        firms = _marks(even, names)
        spans = [(a, b) for a, b, _ in times]
        taken = [*spans, *((a, b) for a, b, _ in (*firms, *words.measures(even)))]
        # A name that the rules do not know makes it unsure whose figures these are.
        unsure = speaks_of_another(even, taken, strict=False)
        held = [
            n for n in numbers.find(sentence)
            if not (n.plain and abs(n.value) <= numbers.SMALL)
            and not any(a < n.end and n.start < b for a, b in spans)
        ]  # fmt: skip
        held = sorted([*held, *_slots(sentence, slots)], key=lambda n: n.start)
        whose = _pair(held, firms)
        when = _pair(held, times)
        for n, who, at in zip(held, whose, when, strict=True):
            moved = Number(n.text, start + n.start, start + n.end, n.value, n.step, n.also, n.plain)
            found.append(_Said(moved, () if unsure else tuple(who) or topic, tuple(at)))
        named = tuple(dict.fromkeys(name for *_, name in firms))
        # "It" in the next sentence is the one company of this one.
        topic = named if len(named) == 1 and not unsure else () if named or unsure else topic
    return found


def _slots(sentence: str, slots: Sequence[str]) -> list[Number]:
    nothing = Decimal(0)
    return [
        Number(slot, m.start(), m.end(), nothing, nothing, (), plain=False)
        for slot in slots
        for m in re.finditer(rf"\{{\{{\s*{re.escape(slot[2:-2])}\s*\}}\}}", sentence)
    ]  # fmt: skip


def _pair(held: Sequence[Number], marks: Sequence[tuple]) -> list[tuple]:
    """The mark of each figure where the order of the words settles it, and otherwise all."""
    every = tuple(dict.fromkeys(m[2] for m in marks))
    if len(every) < 2 or not held:
        return [every] * len(held)
    order = sorted([(n.start, "n", n) for n in held] + [(m[0], "m", m[2]) for m in marks],
                   key=lambda x: x[0])  # fmt: skip
    kinds = "".join(k for _, k, _ in order)
    if "mm" in kinds:
        return [every] * len(held)
    if kinds.startswith("m"):  # Alpha made 5 and 6, Beta 7.
        found, now = [], ()
        for _, kind, x in order:
            if kind == "m":
                now = (x,)
            else:
                found.append(now)
        return found
    if "nn" not in kinds and len(held) == len(marks):  # 5 at Alpha and 6 at Beta.
        return [(m[2],) for m in marks]
    return [every] * len(held)


def _marks(text: str, names: Sequence[str]) -> list[tuple[int, int, str]]:
    found: list[tuple[int, int, str]] = []
    for name in sorted(names, key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text):
            if not any(a < m.end() and m.start() < b for a, b, _ in found):
                found.append((m.start(), m.end(), name))
    found.sort()
    # "Alpha Motors (Alpha)" names one company twice.
    return [m for n, m in enumerate(found) if not n or not alike(found[n - 1][2], m[2])
            or re.search(r"\d", text[found[n - 1][1] : m[0]])]  # fmt: skip


def _names(texts: Iterable[str], given: Iterable[str]) -> list[str]:
    """The companies that these texts name. One word that only ever begins a sentence may be a
    plain word, such as Inflation, so it does not count."""
    texts = [proof_text.even(t) for t in texts]
    held = dict.fromkeys(x for n in given if n for x in (n, words.short_name(n)))
    single = []
    for text in texts:
        for _, sentence, _ in proof_text.sentences(text):
            taken = [(a, b) for a, b, _ in (*words.periods(sentence), *words.measures(sentence))]
            for a, b, _ in words.companies(sentence, {}, taken):
                name = words.short_name(sentence[a:b].strip())
                if _is_name(name, texts):
                    held[name] = None
                elif " " not in name and not is_plain(name) and name.isalpha():
                    single.append(name)
    return [*held, *(n for n in dict.fromkeys(single) if any(_short_for(h, n) for h in held))]


def _is_name(name: str, texts: Sequence[str]) -> bool:
    parts = name.split()
    if not parts or all(map(is_plain, parts)) or name.lower() in _ABBREVIATIONS:
        return False
    if len(parts) > 1 or (name.isupper() and len(name) > 1):
        return parts[0].lower() not in _ABBREVIATIONS
    inside = re.compile(rf"[\w,;:)]\s{{1,3}}{re.escape(name)}(?!\w)")
    small = re.compile(rf"(?<!\w){re.escape(name.lower())}(?!\w)")
    return any(inside.search(t) for t in texts) and not any(small.search(t) for t in texts)


def _short_for(symbol: str, name: str) -> bool:
    return symbol.isupper() and len(name) > len(symbol) and alike(symbol, name)


def alike(a: str, b: str) -> bool:
    """One company under two names: "INFY" and "Infosys Limited". Rather too generous, because a
    figure must not be taken out for a way of writing."""
    one, two = sorted((_letters(a), _letters(b)), key=len)
    if not one or one == two or (len(one) > 2 and two.startswith(one)):
        return True
    short = a if len(_letters(a)) <= len(_letters(b)) else b
    if not short.isupper() or " " in short.strip():
        return False
    rest = iter(two)
    return one[0] == two[0] and all(letter in rest for letter in one)


def _letters(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", words.short_name(name).lower())


# Quotes


def misquoted(answer: str, sources: Iterable[str]) -> list[Quote]:
    """Words in quotation marks that somebody is said to have written, and that stand nowhere."""
    pages = {str(n): {1: text} for n, text in enumerate(sources)}
    found = []
    for start, sentence, _ in proof_text.sentences(answer):
        for m in _QUOTE.finditer(sentence):
            if len(m[1].split()) < _SHORTEST or not _SPEAKS.search(_QUOTE.sub(" ", sentence)):
                continue
            if find_quote(m[1], pages)[0]:
                found.append(Quote(m[0], start + m.start(), start + m.end()))
    return found


def withheld(answer: str, some: Iterable[Number | Quote]) -> str:
    """The answer with a visible gap in the place of each. What lies inside another goes once."""
    spans = sorted({(x.start, x.end, isinstance(x, Quote)) for x in some},
                   key=lambda s: (s[0], -s[1]))  # fmt: skip
    kept: list[tuple[int, int, bool]] = []
    for span in spans:
        if not kept or span[0] >= kept[-1][1]:
            kept.append(span)
    for start, end, quote in reversed(kept):
        answer = answer[:start] + (NO_QUOTE if quote else numbers.REMOVED) + answer[end:]
    return answer

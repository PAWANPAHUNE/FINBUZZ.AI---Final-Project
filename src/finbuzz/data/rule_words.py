"""Everyday questions about rules, read word by word: English, Hinglish, short or misspelt.

read("kal market khula hai kya", today) -> words {tomorrow, market, open}, day tomorrow
Nothing is guessed in silence: a corrected spelling and a word nobody knows are both named.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import yaml

from finbuzz.data import spelling, when
from finbuzz.data.when import HINDI_DAYS, MONTHS, WEEKDAYS

FILE = Path(__file__).with_name("rule_topics.yaml")
NEAR = {"today": 0, "aaj": 0, "tomorrow": 1, "kal": 1, "yesterday": -1, "parso": 2,
        "parson": 2}  # fmt: skip
WAS = {"tha", "thi", "was", "were", "gaya", "sold", "bought", "got", "did", "becha", "beche",
       "bech", "liya", "kharida", "kiya", "diya"}  # fmt: skip
"""With these, "kal", "thursday" and "24 december" are days that have gone."""
IF = {"if", "agar", "suppose"}

_MONTH = when.MONTH.replace("(?:jan", "(jan", 1)
_FULL = re.compile(
    r"\b(?:(?:19|20)\d\d-\d{1,2}-\d{1,2}|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\.?,?\s+(?:19|20)\d\d|"
    rf"{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19|20)\d\d)\b",
    re.I,
)
_NO_YEAR = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH}\b|"
                      rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)  # fmt: skip
_TAX_YEAR = re.compile(r"\b(?:(fy|financial year|ay|assessment year)\s*)?(20\d\d)\s?-\s?"
                       r"((?:20)?\d\d)\b(?!-)", re.I)  # fmt: skip
_YEAR = re.compile(r"\b(?:in\s+)?(?:19|20)\d\d\b")
_TWELVE = re.compile(r"\b12\s?(?:l|lac|lacs|lakh|lakhs)\b")
# An amount or a length of time belongs to one case and does not change which rule is meant.
_FIGURE = re.compile(
    r"(?:₹|\brs\.?|\binr)\s?\d[\d,.]*(?:\s?(?:k|l|lac|lacs|lakhs?|cr|crores?)\b)?|"
    r"(?<!\d[.,])\b\d[\d,.]*\s?(?:k|l|lac|lacs|lakhs?|cr|crores?|rs|rupees|inr|months?|mahine|years?|saal|"
    r"days?|din|shares?)\b|\b\d{1,3}(?:,\d{2,3})+\b|\b\d{5,}\b|\b\d+(?:\.\d+)?\s?%"
)
_CLOCK = re.compile(r"\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b")
_NAMED = ("section", "sec", "u/s", "form", "itr", "article", "nifty", "next", "midcap", "sensex",
          "s&p", "rule", "schedule")  # fmt: skip
_NUMBER = re.compile(rf"(?<![\w.+-]){''.join(f'(?<!{w} )' for w in _NAMED)}\d{{1,4}}(?![\w.(+-])")
"""A bare number, such as an age or a quantity. After those words it is a name and stays."""
_ONE = r"(?:1|one|a|ek|12|twelve)\s?(?:years?|saal|months?|mahine)"
_SHORT = re.compile(rf"\b(?:(?:with)?in|before|under|(?:in )?less than)\s+{_ONE}\b|"
                    rf"\b{_ONE}\s+(?:se pehle|ke andar|se kam|ke pehle)\b")  # fmt: skip
_LONG = re.compile(rf"\b(?:after|over|more than|beyond)\s+{_ONE}\b|"
                   rf"\b{_ONE}\s+(?:ke )?(?:baad|se zyada|se jyada)\b")  # fmt: skip
_BOUGHT = (r"(?:bought|buying|purchased?|invested|got|taken|held|holding|since|"
           r"liya|liye|li|kharida|kharide)")  # fmt: skip
_WHEN = (rf"(?:(?:\d{{1,2}}(?:st|nd|rd|th)?\s+)?(?:{_MONTH}\.?\s+)?"
         r"(?:\d{1,2},?\s+)?(?:19|20)\d\d)")  # fmt: skip
_BOUGHT_ON = re.compile(
    rf"\b{_BOUGHT}\s+(?:\w+\s+){{0,3}}?(?:in\s+|on\s+)?{_WHEN}\b(?!\s?-\s?\d)|"
    rf"\b{_WHEN}\s+(?:me|mein|ko)\s+(?:\w+\s+){{0,3}}?{_BOUGHT}\b", re.I)  # fmt: skip
_MONTH_ONLY = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|march|april?|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?!\s+(?:20)?18\b)|\b(?:in|of)\s+(may|mar)\b"
)
"""Not January 2018, which stands for the old shares."""
_NEW_YEAR = re.compile(
    r"\b(?:new year(?:'?s)?(?: (eve)| day)?|naya saal|naye saal)\b(?! (?:19|20)\d\d)"
)
_AMERICAN = (r"(?:markets?|stocks?|shares?|etfs?|holidays?|dividends?|exchanges?|companies|company|"
             r"timings?|hours|funds?)")  # fmt: skip
_US = re.compile(rf"\bus(?= (?:{_AMERICAN}|tax)\b)|(?<=in the )us\b|"
                 rf"\b(?P<said>{_AMERICAN}) us\b(?=\s*(?:\d|$|\?))", re.I)  # fmt: skip
"""In "tell us" and in the Hindi "us din" it is another word."""
_NOT_SOLD = re.compile(
    r"\b(?:do(?:n'?t| not)|did(?:n'?t| not)|have(?:n'?t| not)|not|never|without|bina|nahi|nahin)\s+"
    r"(?!able\b)(?:(?!able\b)\w+\s+){0,2}?(?:sell|selling|sold|bech\w*|redeem\w*)\b|"
    r"\bbech\w*\s+(?:\w+\s+)?(?:nahi|nahin|bina)\b|\bunreali[sz]ed\b"
    r"|\bpaper (?:profits?|gains?)\b"
)
"""Shares that are still held: the rules for a sale say nothing about them."""
_PAID_OUT = re.compile(r"dividend|interest|byaj|buy ?back|able to sell|bechna nahi|can(?:'?t|not)")
_TURNS = re.compile(r"\b(?:do(?:n'?t| not)|not|never|without|nahi|nahin|bina|no|except|besides|"
                    r"last|previous|earlier)\b")  # fmt: skip
_OR_NOT = re.compile(r"\b(?:ya|or) (?:nahi|nahin|not|no)\b|\blast (?:date|day|tarikh)\b|"
                     r"\b(?:not|no|without) tax(?:ed|able)?\b|"
                     r"\bnahi kya\b|\bkyu\w* nahi\b|\bwhy not\b")  # fmt: skip
_RECEIVED = re.compile(r"dividend|buy ?back|interest|byaj|refund|bonus|gift", re.I)
_TOKEN = re.compile(r"[a-z0-9_&+'%()/-]+")


@dataclass
class Read:
    """What a question says, in our own words."""

    words: list[str]
    """Known words, in their order and without repeats."""
    lost: list[str]
    """Words nobody here knows, and those in `others`."""
    others: list[str] = field(default_factory=list)
    """Words for what the rule book does not hold, such as a house or a loan."""
    places: bool = False
    """It names a house, a school or an office, perhaps only where the story happens."""
    day: date | None = None
    """A day the question names without its year or by a word, such as tomorrow or Friday."""
    dated: bool = False
    """The day has a number and a month, so "Tuesday" in the same question is no other day."""
    month: int = 0
    """A month the question names without a day."""
    festival: str = ""
    """A holiday the question names, as the exchange's circular writes it."""
    fixed: dict[str, str] = field(default_factory=dict)
    """How a misspelt word was read."""
    typed: dict[str, str] = field(default_factory=dict)
    """Our word -> how it was typed."""
    figures: bool = False
    """The question holds an amount or a length of time of its own."""
    now: bool = False
    asked: str = ""
    """The question without what `when` has read from it, to look for a day that is written out."""
    moved: bool = False
    """`day` comes from words such as "before 23 July" and goes before any day written out."""
    older: bool = False
    """It asks for the value before the one that holds now."""
    last_year: bool = False
    two: bool = False
    """It names two days, and nothing says which one is meant."""
    turned: list[str] = field(default_factory=list)
    """Words such as "not", which turn a question around and are in no rule."""
    apart: int = 0
    """Days before or after the festival it names."""
    plain: str = ""
    """The question without the words that ask nothing and with its slips put right."""


@cache
def held() -> dict:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


@cache
def _filler() -> frozenset[str]:
    return frozenset(held()["filler"].split())


@cache
def _others() -> frozenset[str]:
    return frozenset(held()["others"].split())


@cache
def _places() -> frozenset[str]:
    return frozenset(held()["places"].split())


@cache
def _phrases() -> tuple[re.Pattern, dict[str, str]]:
    asked = {w for topic in held()["topics"] for ask in topic["asks"] for w in ask.split()}
    also = {w for topic in held()["topics"] for w in topic["with"].split()} - _filler()
    ours = {w: w for w in asked | also}
    ours |= dict.fromkeys(held()["companies"], "equity")
    ours |= {way.lower(): word for word, ways in held()["words"].items() for way in [*ways, word]}
    found = "|".join(re.escape(w) for w in sorted(ours, key=len, reverse=True))
    return re.compile(rf"(?<![\w&])(?:{found})(?![\w&])"), ours


@cache
def _vocabulary() -> dict[str, str]:
    """Every word a misspelt one may stand for -> what it means alone, or itself."""
    days = {*WEEKDAYS, "tomorrow", "yesterday", "today"}
    ours = _phrases()[1]
    ours = {way: word for way, word in ours.items() if way not in held()["companies"]}
    parts = {w for way in ours for w in way.split()} | days | _filler() | _others()
    return {w: "" if w in _filler() else ours.get(w, w) for w in parts if w.isalpha()}


def read(question: str, today: date) -> Read:
    old = _bought_before_2018(question)
    text = _country(without_purchase(question)).lower().replace("’", "'")
    text = _NOT_SOLD.sub(" unsold ", text) if not _PAID_OUT.search(text) else text
    said = when.read(text, today, gone=_gone(set(_TOKEN.findall(text))))
    made = Read([], [], now=bool(re.search(r"\b(?:now|abhi|rn)\b", text)), day=said.day,
                asked=said.text, moved=bool(said.day), older=said.old, two=said.two,
                last_year=said.last_year, dated=bool(said.day))  # fmt: skip
    made.turned = _TURNS.findall(_OR_NOT.sub(" ", said.text))
    text = f" {said.text} "
    text = _FULL.sub(" ", text)
    text = _year_named(text, today, made)
    text = _festival_named(text, made)
    text = _day_named(text, today, made)
    text = _month_named(text, made)
    text = _YEAR.sub(" ", text) if not re.search(r"2018", text) else text
    text = _LONG.sub(" long term ", _SHORT.sub(" short term ", text))
    text = _TWELVE.sub(" lakh12 ", text)
    text, count = _FIGURE.subn(" ", text)
    made.figures = bool(count)
    text, bare = _NUMBER.subn(" ", _CLOCK.sub(" ", text))
    made.figures |= bare > 1
    _take(text, today, made)
    made.words += ["grandfather"] if old and "grandfather" not in made.words else []
    return made


def _bought_before_2018(question: str) -> bool:
    return any(int(year) < 2018 for found in _BOUGHT_ON.finditer(question)
               for year in re.findall(r"\b(?:19|20)\d\d\b", found[0]))  # fmt: skip


def without_purchase(question: str) -> str:
    """ "bought in 2024, what tax now" asks for the rule of now. When it was bought is no day of
    a rule, except for shares older than February 2018, which have a rule of their own."""

    received = bool(_RECEIVED.search(question))

    def cut(found: re.Match) -> str:
        if received and re.search(r"\b(?:got|taken|liya|liye|li)\b", found[0], re.I):
            return found[0]  # "Dividend I got in 2019": a day of the rule.
        return found[0] if "2018" in found[0] else re.sub(rf"\s*{_WHEN}", "", found[0], flags=re.I)

    return _BOUGHT_ON.sub(cut, question)


def _year_named(text: str, today: date, made: Read) -> str:
    """FY 2026-27 is the year that runs. Another one is left in the question for others to ask."""
    for found in _TAX_YEAR.finditer(text):
        kind, first, last = (found[1] or "fy").lower(), int(found[2]), int(found[3]) % 100
        if last != (first + 1) % 100:
            continue
        first -= kind in ("ay", "assessment year")
        if date(first, 4, 1) <= today <= date(first + 1, 3, 31):
            made.day = today
        text = text.replace(found[0], " ")
    return text


def _country(question: str) -> str:
    """The country US, and not the word in "tell us"."""
    if not question.isupper():
        question = re.sub(r"\bU\.?S\.?(?:A\.?)?(?=\W|$)", "usa", question)
    return _US.sub(lambda m: f"{m['said'] or ''} usa ", question)


def _festival_named(text: str, made: Read) -> str:
    text = _NEW_YEAR.sub(lambda m: " 31 december " if m[1] else " 1 january ", text)
    for name, ways in held()["festivals"].items():
        for way in ways:
            if not re.search(rf"\b{re.escape(way)}\b", text):
                continue
            before = (rf"\b(?:(\d{{1,2}}) days? |(?:the )?(?:next )?day )?(before|after) "
                      rf"{re.escape(way)}\b")  # fmt: skip
            after = rf"\b{re.escape(way)} (?:se |ke )?(pehle|pahle|baad|agle din)\b"
            if found := re.search(before, text):
                made.apart = int(found[1] or 1) * (1 if found[2] == "after" else -1)
            elif found := re.search(after, text):
                made.apart = 1 if found[1] in ("baad", "agle din") else -1
            text = text.replace(found[0], " ", 1) if found else text
            text = re.sub(rf"\b{re.escape(way)}(?:'s)?\b", " ", text)
            made.festival = name
    for name, month in held()["us_festivals"].items():
        if name in text:
            made.month, text = month, text.replace(name, " us market holiday ")
    return text


def _day_named(text: str, today: date, made: Read) -> str:
    """The next 1 January, when nobody says the year. The answer writes the day out in full."""
    gone = _gone(set(_TOKEN.findall(text)))
    if (found := _NO_YEAR.search(text)) and not re.match(r"\s+(?:19|20)\d\d", text[found.end() :]):
        number, month = int(found[1] or found[4]), found[2] or found[3]
        if not (day := when.nearest(today, MONTHS.index(month[:3]) + 1, number, back=gone)):
            return text
        made.day = day
        made.dated = True
        return text.replace(found[0], " ", 1)
    return text


def _gone(tokens: set[str]) -> bool:
    return bool(tokens & WAS) and not tokens & IF


def _month_named(text: str, made: Read) -> str:
    if (found := _MONTH_ONLY.search(text)) and not made.month:
        made.month = MONTHS.index((found[1] or found[2])[:3]) + 1
    return _MONTH_ONLY.sub(" ", text)


def _take(text: str, today: date, made: Read) -> None:
    text = _TOKEN.sub(lambda m: _corrected(m[0], made), text)
    tokens = set(_TOKEN.findall(text))
    pattern, ours = _phrases()
    at, left = 0, []
    for found in [*pattern.finditer(text), None]:
        for raw in _TOKEN.findall(text[at : found.start() if found else len(text)]):
            left += _one(raw.strip("'()-/%"), tokens, today, made)
        if found:
            left += _near(found[0], tokens, today, made) or [(found[0], ours[found[0]])]
            at = found.end()
    made.words = list(dict.fromkeys(word for _, word in left if word))
    made.typed = {word: raw for raw, word in reversed(left) if word}
    made.lost, made.others = (list(dict.fromkeys(w)) for w in (made.lost, made.others))
    made.plain = " ".join(raw for raw, _ in left)


@cache
def _spelt(raw: str) -> str:
    return spelling.closest(raw, _vocabulary())


def _corrected(raw: str, made: Read) -> str:
    if raw in held()["sms"]:
        return held()["sms"][raw]
    if raw in _vocabulary() or raw in NEAR or raw in HINDI_DAYS or not (right := _spelt(raw)):
        return raw
    made.fixed[raw] = right
    return right


def _one(raw: str, tokens: set[str], today: date, made: Read) -> list[tuple[str, str]]:
    raw = raw.removesuffix("'s")
    if not raw or raw in _filler():
        return []
    if near := _near(raw, tokens, today, made):
        return near
    made.lost.append(raw)
    made.others += [raw] if raw in _others() else []
    made.places |= raw in _places()
    return [(raw, "")]


def _near(raw: str, tokens: set[str], today: date, made: Read) -> list[tuple[str, str]]:
    """A word for a day: tomorrow, kal, Friday."""
    if made.dated and (raw in NEAR or raw in WEEKDAYS or raw in HINDI_DAYS):
        return [(raw, "day")]
    if raw in NEAR:
        back = raw in ("kal", "parso", "parson") and _gone(tokens)
        made.day = today + timedelta(-NEAR[raw] if back else NEAR[raw])
    elif raw in WEEKDAYS or raw in HINDI_DAYS:
        ahead = WEEKDAYS.index(raw) if raw in WEEKDAYS else HINDI_DAYS[raw]
        ahead = (ahead - today.weekday()) % 7
        made.day = today + timedelta(ahead - 7 if ahead and _gone(tokens) else ahead)
    else:
        return []
    return [(raw, "day")]

"""Broad everyday questions: which rules answer them together, and in one sentence.

find(read("capital gains tax", today)) -> the topic with its five rules
A topic that knows every word answers. With other words it answers only when the question names its
subject and nothing that the rule book lacks, and then the answer says which words were not used.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from functools import cache

from pydantic import BaseModel, ConfigDict, Field

from finbuzz.data.contracts import Rule
from finbuzz.data.rule_words import Read, held

OPEN_WORDS = {"market", "equity", "open", "closed", "holiday", "time", "when", "foreign", "day",
              "trader", "buy", "sell", "fo", "next", "days", "sensex", "year"}  # fmt: skip
"""Of these a question about one day is made: is the exchange open tomorrow?"""


MOST_LOST = 2
"""So many unknown words may stand beside each known one."""


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    asks: list[str]
    known: str = Field(alias="with")
    rules: list[str] = Field(min_length=1)
    says: str = ""
    next: str = ""
    now: bool = False
    late: bool = False
    strict: bool = False
    never: str = ""
    no_days: str = ""

    def words(self) -> set[str]:
        return set(self.known.split()).union(*(ask.split() for ask in self.asks))

    def fit(self, words: set[str], loose: bool = False) -> int:
        """How many words of the question it was made for; 0: it does not answer."""
        if words & set(self.never.split()):
            return 0
        asks = [set(ask.split()) for ask in self.asks]
        known = self.words() | _list("soft")
        apart = {w for w in words if w not in known and not (_implied(w) and _implied(w) <= known)}
        if apart and (not loose or self.strict or apart & (_list("named") | {"tax"})):
            return 0
        meant = words.union(*(_implied(w) for w in words))
        subject = _list("named") | _list("about")
        return max((len(a) for a in asks if a <= meant and (not loose or a & subject)), default=0)

    def unused(self, said: Read) -> list[str]:
        """What the question says and this topic does not take up, as it was typed."""
        known = self.words() | _list("soft") | {"day"}
        words = [w for w in said.words if w not in known and not (
            _implied(w) and _implied(w) <= known)]  # fmt: skip
        return [*said.turned, *(said.typed.get(w, w) for w in words), *said.lost]

    def sentence(self, rules: dict[str, Rule], write: Callable[[Rule], str]) -> str:
        """Empty when a rule it speaks of is not in force on that day."""
        named = set(re.findall(r"\{([^}]+)\}", self.says))
        if not self.says or not named <= rules.keys():
            return ""
        return re.sub(r"\{([^}]+)\}", lambda m: write(rules[m[1]]), self.says)


@cache
def topics() -> list[Topic]:
    return [Topic.model_validate(raw) for raw in held()["topics"]]


@cache
def _list(name: str) -> frozenset[str]:
    return frozenset(held()[name].split())


@cache
def _implied(word: str) -> frozenset[str]:
    return frozenset(held()["implies"].get(word, "").split())


def find(said: Read) -> Topic | None:
    """The topic that knows every word. Else the one whose subject the question names, when it
    names nothing that the rule book does not hold."""
    words = set(said.words) - {"day"}
    if not words or said.others:
        return None
    strict = None if said.lost else _best(words, False)
    if strict or len(said.lost) > MOST_LOST * len(words):
        return strict
    return _best(words, True, least=2 if said.places else 1)


def _best(words: set[str], loose: bool, least: int = 1) -> Topic | None:
    fits = [(topic.fit(words, loose), topic) for topic in topics()]
    best = max(size for size, _ in fits)
    return next(topic for size, topic in fits if size == best) if best >= least else None


def is_sure(said: Read, topic: Topic) -> bool:
    """It knows every word of the question."""
    return not said.lost and bool(topic.fit(set(said.words) - {"day"}))


def not_held(said: Read) -> list[str]:
    """What the question names and the rule book lacks, as it was typed."""
    words = set(said.words)
    lacking = words & (_lacking() | {"borrowed", "withdraw"})
    return said.others or [said.typed.get(w, w) for w in said.words if w in lacking]


@cache
def _lacking() -> frozenset[str]:
    """Named subjects that no topic is about."""
    return _list("named").difference(*(topic.words() for topic in topics()))


def is_vague(said: Read) -> bool:
    """Only words that many rules share, or a word for what no rule is about, such as a price."""
    words = set(said.words)
    return bool(words & _lacking()) or bool(words) and words <= _list("vague")


def about_a_day(said: Read, day: date | None) -> bool:
    """Is it about one day of the exchange, open or closed? Today, when it names no day.
    With unknown words only when the day, the exchange and the question all stand in it."""
    words = set(said.words)
    if said.others or not words <= OPEN_WORDS or {"next", "holiday"} <= words:
        return False
    if said.lost and not (
        (said.festival or said.dated) and words & {"open", "closed", "holiday"}
        and words & {"market", "equity", "foreign"}
    ):  # fmt: skip
        return False
    if {"next", "open"} <= words:
        return True
    if day or said.day or said.festival:
        return bool(words & {"open", "closed", "holiday", "market", "time"})
    return bool(words & {"open", "closed"} and words & {"market", "foreign"}) and not (
        words & {"time", "when", "fo"} or {"open", "closed"} <= words
    )


def names_a_day(said: Read, day: date | None) -> bool:
    """Is it open then? A market whose holidays nobody here has gets no answer to that."""
    words = set(said.words)
    return bool(day or said.day or said.festival or said.month) or bool(
        words & {"open", "closed", "holiday"} and not words & {"time", "when"}
    )


def about_a_period(said: Read) -> bool:
    """Is it about the days of a week, a month or a year: is the market open next week?"""
    words = set(said.words)
    if said.others or not words <= OPEN_WORDS | {"months", "weekly"}:
        return False
    return bool(words & {"open", "closed", "holiday"}) and set(said.lost) <= {"weekend", "weekends"}


def elsewhere(question: str, said: Read) -> str:
    """Where a person finds what the rule book does not hold."""
    words = {*re.findall(r"[a-z0-9-]+", question.lower()), *said.words}
    words |= {"figures"} if said.figures else set()
    for place in held()["elsewhere"]:
        if any(set(needed.split()) <= words for needed in place["when"]):
            return place["look"]
    return ""


def near(said: Read) -> str:
    """The first rule of the topic with most of the words: one whole way to ask, or two words."""
    words = set(said.words) - {"day"}
    asks = [(set(ask.split()), topic) for topic in topics() for ask in topic.asks]
    whole = [(len(ask), topic) for ask, topic in asks
             if ask <= words and ask & (_list("named") | _list("about"))]  # fmt: skip
    if whole:
        best = max(size for size, _ in whole)
        return next(topic.rules[0] for size, topic in whole if size == best)
    left = words - _list("vague")
    best, name = max(((len(left & ask), topic.rules[0]) for ask, topic in asks),
                     key=lambda one: one[0])  # fmt: skip
    return name if best else ""

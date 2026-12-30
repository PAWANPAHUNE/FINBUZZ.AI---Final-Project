"""From each figure of an answer to the turn it came from.

The figures are found again in the saved record, with the same reader of numbers that the check of
an answer uses (harness/numbers.py). A slot that a model placed is known by its place.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property

from finbuzz.gym.results import SLOT
from finbuzz.gym.work import NO_VIEW
from finbuzz.harness import numbers
from finbuzz.services.run import no_figures
from finbuzz.services.words import show
from finbuzz.web.story import places
from finbuzz.web.story.record import Kept, Record, answer
from finbuzz.web.story.shape import Ref

_CITED = re.compile(r"\[((?:h\d+\.)?r\d+[a-z]?(?:\.r\d+)?)\]")
NEAR = 160
"""So many letters after a figure the name of its result may stand: "₹43,391.16 a month [r2]"."""
Known = list[numbers.Number]


@dataclass(frozen=True)
class Place:
    """One place where a figure could come from."""

    proof: str
    turn: str | None
    known: Known
    label: str | None = None
    how: str | None = None
    ref: str = ""
    closed: bool = False

    def holds(self, number: numbers.Number) -> bool:
        return any(numbers.same(number, k) for k in self.known)


@dataclass
class Text:
    where: str
    text: str
    raw: str = ""
    """As the model wrote it, with slots."""
    slots: list[tuple[int, int, str, int]] = field(default_factory=list)


def of_run(rec: Record) -> list[Ref]:
    if not rec.payload or rec.blank:
        return []
    if rec.is_gym:
        return _of_text(rec, "text" if "text" in rec.payload else "headline", _raw(rec))
    if rec.run["kind"] == "ask":
        return _of_text(rec, "text", "")
    return [*_of_headline(rec), *_of_facts(rec)] if rec.run["kind"] in FIXED else []


FIXED = ("service", "workflow")


def _raw(rec: Record) -> str:
    """The last words of the agent that leads. Those of its helpers are not the answer, and
    sometimes code wrote it (gym/work.py), which leaves nothing of the model in it."""
    if any(n.startswith(NO_VIEW) for n in rec.payload.get("notes") or ()):
        return ""
    mine = [s for s in rec.models if not places.is_helpers(s["key"]) and answer(s)]
    return answer(mine[-1]) if mine else ""


def _of_text(rec: Record, where: str, raw: str) -> list[Ref]:
    text = str(rec.payload.get(where) or "")
    placed = list(_slots(rec, text, raw))
    where_from = Sources(rec)
    made = [*(_of_slot(rec, where, text, p) for p in placed),
            *(_found(where, text, n, where_from) for n in numbers.find(text)
              if not any(a < n.end and n.start < b for a, b, *_ in placed))]  # fmt: skip
    return sorted(made, key=lambda r: r.start)


def _slots(rec: Record, text: str, raw: str) -> Iterator[tuple[int, int, str, int]]:
    """Where the value of each slot stands in the finished text, one after the other. The words
    before it help to find it: a figure of the same digits may stand earlier."""
    at, words = 0, SLOT.split(raw)
    for before, ref, number in zip(words[::3], words[1::3], words[2::3], strict=False):
        kept = rec.results.get(("", ref))
        facts = kept.held["answer"]["facts"] if kept else []
        if int(number) >= len(facts):
            continue
        value = show(facts[int(number)]["value"], facts[int(number)]["unit"])
        lead = re.split(r"\d", before)[-1][-12:]
        found = text.find(lead + value, at)
        start = found + len(lead) if found >= 0 else text.find(value, at)
        if start >= 0:
            at = start + len(value)
            yield start, at, ref, int(number)


def _of_slot(rec: Record, where: str, text: str, slot: tuple[int, int, str, int]) -> Ref:
    start, end, ref, number = slot
    kept = rec.results["", ref]
    return _ref(where, text, start, end, _fact(kept, ref, number, show_how=True))


def _found(where: str, text: str, number: numbers.Number, sources: Sources) -> Ref:
    cited = _CITED.search(text, number.end, number.end + NEAR)
    # No check looks at the 3 of "3 reasons", so nothing is claimed about it here either.
    small = number.plain and abs(number.value) <= numbers.SMALL
    held = [] if small else [p for p in sources.all if p.holds(number)]
    if not held:
        return _ref(where, text, number.start, number.end, None)
    # The result that the answer itself names comes first. The order of the rest stays.
    held.sort(key=lambda p: not (cited and p.ref == cited[1]))
    return _ref(where, text, number.start, number.end, *held)


def _ref(where: str, text: str, start: int, end: int, first: Place | None, *more: Place) -> Ref:
    span = {"where": where, "start": _units(text[:start]), "end": _units(text[:end])}
    if first is None:
        return Ref(**span, text=text[start:end], proof="none")
    turns = [p.turn for p in (first, *more) if p.turn]
    return Ref(
        **span, text=None if first.closed else text[start:end], proof=first.proof,
        turns=list(dict.fromkeys(turns)), label=first.label, how=first.how,
    )  # fmt: skip


def _units(text: str) -> int:
    """A browser counts a sign beyond the first 65,536 as two."""
    return len(text.encode("utf-16-le")) // 2


class Sources:
    """Everything a figure of an answer may rest on, the likeliest first."""

    def __init__(self, rec: Record) -> None:
        self._rec = rec

    @cached_property
    def all(self) -> list[Place]:
        rec = self._rec
        mine = {ref: k for (desk, ref), k in rec.results.items() if not desk}
        facts = [_fact(k, ref, n) for ref, k in mine.items()
                 for n in range(len(k.held["answer"]["facts"]))]  # fmt: skip
        told = [Place("service", k.turn, _read(k.held["told"]), ref=ref)
                for ref, k in mine.items() if k.is_open]  # fmt: skip
        shown = [f for f in facts if not f.closed]
        # A model cannot write a figure that it never saw. Only code can have put it there.
        put_in = [f for f in facts if f.closed]
        return [*shown, *_sums(rec), *_yours(rec), *told, *_opened(rec), *put_in]


def _fact(kept: Kept, ref: str, number: int, show_how: bool = False) -> Place:
    fact = kept.held["answer"]["facts"][number]
    is_sum = kept.held["uses"] == "calculate"
    return Place(
        proof="sum" if is_sum else "service", turn=kept.turn, ref=ref, closed=not kept.is_open,
        known=numbers.find(show(fact["value"], fact["unit"])),
        label=fact["label"] if kept.is_open else no_figures(fact["label"]),
        how=(fact.get("how") or None) if kept.is_open else None,
    )  # fmt: skip


def _sums(rec: Record) -> Iterator[Place]:
    for step in rec.steps:
        if step["kind"] != "tool" or places.step(step["key"]):
            continue
        told = step["response"].get("told") or step["response"]
        if step["name"] == "calculate" and "result" in told:
            yield Place("sum", step["key"], _read(told["result"]), how=told.get("expression"))
        elif rec.run["kind"] == "ask" and "error" not in told:
            yield Place("service", step["key"], _read({k: v for k, v in told.items()
                                                       if k != "asked_at"}))  # fmt: skip


def _yours(rec: Record) -> Iterator[Place]:
    """Your task, and the goals and limits you set. A correction of yours is no source."""
    said = rec.given.get("task") or rec.run["title"]
    yield Place("you", None, _read(said))
    for step in rec.steps:
        if step["kind"] == "memory" and step["name"] == "your notes":
            for note in step["response"].get("notes") or ():
                if note["kind"] == "user":
                    yield Place("you", step["key"], _read(note["note"]))


def _opened(rec: Record) -> Iterator[Place]:
    for step in rec.steps:
        told = step["response"].get("told") or {}
        if step["name"] == "open" and "error" not in told and "service" not in told:
            yield Place("read", step["key"], _read(told))


def _read(held: object) -> Known:
    text = held if isinstance(held, str) else json.dumps(held, ensure_ascii=False)
    return numbers.find(re.sub(r"\\[nrt]", " ", SLOT.sub(" ", text)))


def _of_headline(rec: Record) -> Iterator[Ref]:
    """Written by code from its own figures, so each has its proof. The label helps to find it."""
    text = str(rec.payload.get("headline") or "")
    known = list(_own_facts(rec))
    for n in numbers.find(text):
        held = [p for p in known if p.holds(n)]
        # The 1 of "1 kept" could be any of the figures that are 1.
        if n.plain and abs(n.value) <= numbers.SMALL and len(held) != 1:
            held = []
        yield _ref("headline", text, n.start, n.end, *(held or [_whole(rec)]))


def _whole(rec: Record) -> Place:
    leads = rec.workflow and (rec.workflow.headline or rec.workflow.order()[-1])
    closed = rec.closed(rec.run["result"].get("sources") or [])
    return Place("service", f"flow:{leads}" if leads else places.ROOT, [], closed=closed)


def _own_facts(rec: Record) -> Iterator[Place]:
    parts = rec.payload.get("parts") if rec.workflow else [rec.payload]
    for part in parts or ():
        turn = f"flow:{part['step']}" if rec.workflow else places.ROOT
        for fact in part.get("facts") or ():
            if not isinstance(fact["value"], str):
                yield _own(rec, fact, turn)


def _own(rec: Record, fact: dict, turn: str) -> Place:
    closed = rec.closed(rec.run["result"].get("sources") or [])
    return Place(
        "service", turn, numbers.find(show(fact["value"], fact["unit"])), closed=closed,
        label=no_figures(fact["label"]) if closed else fact["label"],
        how=None if closed else fact.get("how") or None,
    )  # fmt: skip


def _of_facts(rec: Record) -> Iterator[Ref]:
    """Each figure of a single service. Those of a workflow stand with the step that made them."""
    for at, fact in enumerate(() if rec.workflow else rec.payload.get("facts") or ()):
        place, text = _own(rec, fact, places.ROOT), show(fact["value"], fact["unit"])
        if not re.search(r"\d", text):
            continue  # Words, such as "as traded".
        yield Ref(where=f"facts.{at}", start=0, end=0, proof="service", turns=[places.ROOT],
                  text=None if place.closed else text,
                  label=place.label, how=place.how)  # fmt: skip

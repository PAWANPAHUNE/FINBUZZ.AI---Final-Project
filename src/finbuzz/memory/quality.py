"""How good the search is, measured on made-up notes with labelled questions.

The notes are saved in a transaction that is always taken back, under a name that keeps your own
notes out of the measurement. `cases/search.json` holds the questions. Their right answers were
fixed before the first run. Half of them ("tune") were used to set the numbers in `search.py`;
only the other half ("final") says how good the search is.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import psycopg

from finbuzz.memory import search, store, vectors
from finbuzz.memory.records import Entity, Link, Space, Where

CASES = Path(__file__).parent / "cases" / "search.json"
OWNER = "search quality"
TOP = 5
MOST_NOTES = 1000
ALL = "all three"
METHODS: dict[str, tuple[str, ...]] = {**{w: (w,) for w in search.WAYS}, ALL: search.WAYS}
_FIRST = ("Arjun", "Bela", "Chandan", "Dhruva", "Ekta", "Falgun", "Gauri", "Hemant", "Indus",
          "Jyoti", "Kiran", "Lotus", "Mayur", "Neem", "Omkar", "Pawan", "Rohini", "Sagar",
          "Tulsi", "Uday")  # fmt: skip
_SECOND = ("Textiles", "Paper Mills", "Tyres", "Hotels", "Chemicals", "Paints", "Pipes")
_NEWS = (
    "{} opened a sales office in Pune and hired {} people for it.",
    "{} paid an interim dividend of ₹{} a share.",
    "{} moved its registered office. Its lease runs for {} years.",
    "{} reported June quarter revenue of ₹{} crore, a little above last year.",
    "{} signed a wage agreement with its workers that lasts {} months.",
    "{} started a second shift at its plant and makes {} tonnes a day.",
    "{} named a new company secretary, its number {} in ten years.",
    "{} won a repeat order worth ₹{} crore from a railway workshop.",
)


@dataclass(frozen=True)
class Score:
    method: str
    kind: str
    """words, meaning, hindi, hinglish, links, or "all" of them."""
    asked: int
    top: float
    """Share of questions with a right note among the first five."""
    mrr: float
    """Mean of one divided by the place of the first right note."""


@dataclass(frozen=True)
class Report:
    scores: list[Score]
    quiet: dict[str, tuple[int, int]]
    """For questions that no note answers: how often nothing came back, or the search said that
    these are only the nearest, and how many there are."""
    doubted: dict[str, tuple[int, int]]
    """For questions with an answer: how often the search said the same, wrongly."""
    notes: list[str]
    held: int


class _Scratch:
    """A database whose every change belongs to one transaction."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    @contextmanager
    def space(self, _: UUID) -> Iterator[psycopg.Connection]:
        yield self._conn


def measure(where: Where, *, split: str = "final", among: int = 0) -> Report:
    """`among` adds made-up news about other companies until there are that many notes."""
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    with where.db.space(where.tenant_id) as conn, conn.transaction(force_rollback=True):
        scratch = Space(_Scratch(conn), where.tenant_id)  # type: ignore[arg-type]
        ids = _save(scratch, cases["passages"], among)
        return _measured(scratch, ids, [q for q in cases["questions"] if q["split"] == split])


def _save(where: Where, passages: Sequence[dict], among: int) -> dict[str, UUID]:
    ids = {}
    for passage in passages:
        links = [Link(Entity(*a), how, Entity(*b)) for a, how, b in passage["links"]]
        ids[passage["id"]] = _note(where, passage["text"], links)
    for text in itertools.islice(others(), max(min(among, MOST_NOTES) - len(ids), 0)):
        _note(where, text)
    vectors.fill(where, "memory")
    return ids


def _note(where: Where, text: str, links: Sequence[Link] = ()) -> UUID:
    return store.remember(
        where, "semantic", text, origin="finbuzz", privacy="public", level="agent", owner=OWNER,
        links=links, fill=False,
    ).id  # fmt: skip


def others() -> Iterator[str]:
    names = [f"{a} {b}" for b in _SECOND for a in _FIRST]
    for number, (news, name) in enumerate(itertools.product(_NEWS, names)):
        yield news.format(name, 3 + number * 7 % 89)


def _measured(where: Where, ids: dict[str, UUID], questions: list[dict]) -> Report:
    scores, quiet, doubted, notes = [], {}, {}, []
    for method, ways in METHODS.items():
        places: dict[str, list[int | None]] = {}
        empty, unsure = [], []
        for question in questions:
            held = search.recall(
                where, question["ask"], reader=OWNER, only_reader=True, ways=ways,
                budget_tokens=100_000,
            )  # fmt: skip
            notes = held.notes or notes
            found = [f.id for f in held.found]
            if not question["wants"]:
                empty.append(not held.close)
                continue
            unsure.append(not held.close)
            wanted = [found.index(ids[w]) + 1 for w in question["wants"] if ids[w] in found]
            places.setdefault(question["kind"], []).append(min(wanted, default=None))
        quiet[method] = (sum(empty), len(empty))
        doubted[method] = (sum(unsure), len(unsure))
        whole = [p for each in places.values() for p in each]
        for kind, of in [("all", whole), *places.items()]:
            got = search.measure(of, TOP)
            scores.append(Score(method, kind, len(of), got["top"], got["mrr"]))
    with where.db.space(where.tenant_id) as conn:
        held = conn.execute("SELECT count(*) AS n FROM memories WHERE owner = %s", (OWNER,))
        return Report(scores, quiet, doubted, notes, held.fetchone()["n"])

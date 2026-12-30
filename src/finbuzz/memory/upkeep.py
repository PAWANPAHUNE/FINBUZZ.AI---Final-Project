"""Keeps the notes tidy: repeats become one, contradictions are named, finished scratch notes go.

Only what says the same in the same words is merged. Everything else is shown to you as a pair,
because a wrong merge would lose a fact without anyone noticing.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg

from finbuzz.memory import embed, graph, store, vectors
from finbuzz.memory.private import LETTERS
from finbuzz.memory.records import Refused, Where, same_words, today

ALIKE = 0.90
"""Two notes this near in meaning are shown as a possible repeat."""
MOST_PAIRS = 100
"""So many of each kind wait for you at once: found by their words, and found by meaning."""
FIGURES = "the figures differ"
OPPOSITE = "one says the opposite of the other"
NOT_JUDGED = "two corrections of one question. Finbuzz cannot tell whether they agree"
REPEAT = "they are close: they may say the same"
ONE_FACT = "they seem to be on one fact, and the figures differ"
SAME_QUESTION = 0.6
"""Two corrections whose questions share this part of their words are about the same thing."""
MOST_WORDS = 2 / 3
"""Two notes that name the same thing and share this part of the words of the shorter one."""
NEAREST = 10
# Only for proposing a pair. Nothing is joined because of these.
_EMPTY = frozenset({"a", "an", "the", "of", "that", "is", "are", "has", "have", "it", "its"})
_LITTLE = _EMPTY | frozenset(re.findall(
    r"\w+", "i my we our for to in on at by from with and or as be was were had will would this "
    "these per each every any all about around nearly now percent rs inr rupee rupees"
))  # fmt: skip
_PERCENT = re.compile(r"\d\s*%|\bper\s?cent\b", re.I)
_DAY_OF = re.compile(
    r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
    r"(?:\s\d{1,2}(?:st|nd|rd|th)?\b)?|\b(?:q[1-4]|h[12]|9m)\b", re.I
)  # fmt: skip
# FY2026, FY26, FY2025-26, 2025-26 and 2026 all end in 26.
_YEAR_OF = re.compile(
    r"\bfy\s?(?:20)?(\d\d)(?:-(?:20)?(\d\d))?\b|(?<![₹$\d.,])\b20(\d\d)(?:-(\d\d))?\b"
    r"(?![.,]\d|\s?(?:%|crore|lakh|rupees|shares))", re.I,
)  # fmt: skip
_CAPITAL = re.compile(rf"(?!\d)[^\W\d_a-z]{LETTERS}*")
_ENDINGS = ("ance", "ing", "ed", "es", "s", "e")
_NOT = frozenset({"not", "no", "never", "without", "cannot", "nahi", "nahin", "नहीं", "मत"})
_YEAR = re.compile(r"^(fy|q[1-4]fy)?(19|20)\d{2}$")
_FIGURE = re.compile(r"\d")
_SIGN = r"[<>=≤≥≠~]+|(?<![\w%])[-−+](?=[\d.₹])"
_WORD = re.compile(rf"{_SIGN}|(?:{LETTERS}|[%₹]|\.(?=\d))+")
_IS_SIGN = re.compile(r"(?:[<>=≤≥≠~]+|[-−+])$")
# A working note goes by itself.
_CURRENT = """
    SELECT * FROM (
        SELECT DISTINCT ON (m.id) m.id, m.type, m.level, m.owner, m.privacy, v.version, v.title,
               v.text, v.cue, v.why, v.origin, v.ai_process, v.true_from, v.true_to,
               v.known_from, m.created_at
        FROM memories m JOIN memory_versions v ON v.memory_id = m.id
        WHERE m.merged_into IS NULL AND m.type <> 'working'
        ORDER BY m.id, v.version DESC) now
    ORDER BY known_from, created_at, id"""

Pair = tuple[UUID, UUID]


@dataclass(frozen=True)
class Report:
    merged: int
    pairs: int
    """Pairs that wait for you."""
    finished: int
    """Working notes of runs that are over. They were deleted."""
    vectors: int
    more: bool
    """There are more pairs than are shown at once. They come when these are settled."""


def tidy(where: Where) -> Report:
    """Safe to do again at any time."""
    finished = _finished(where)
    if finished:
        store.delete(where, finished)
    graph.mention_known(where)
    made = vectors.fill(where, "memory") + vectors.fill(where, "evidence")
    with where.db.space(where.tenant_id) as conn:
        notes = conn.execute(_CURRENT).fetchall()
        gone = _merge(conn, notes)
        left = [n for n in notes if n["id"] not in gone]
        more = _name_pairs(conn, where, left)
        pairs = conn.execute(
            "SELECT count(*) AS n FROM memory_conflicts WHERE status = 'open'"
        ).fetchone()["n"]
    return Report(len(gone), pairs, len(finished), made, more)


def _finished(where: Where) -> list[UUID]:
    with where.db.space(where.tenant_id) as conn:
        return [
            r["id"]
            for r in conn.execute(
                "SELECT m.id FROM memories m JOIN runs r ON r.id = m.run_id "
                "WHERE m.type = 'working' AND r.status IN ('done', 'failed', 'cancelled')"
            )
        ]


def words_of(text: str) -> tuple[str, ...]:
    """Every word, figure and sign, in small letters. For comparing, never for joining."""
    whole = re.sub(r"(?<=\d),(?=\d)", "", unicodedata.normalize("NFC", text)).lower()
    return tuple(_WORD.findall(whole))


def _merge(conn: psycopg.Connection, notes: Sequence[dict]) -> set[UUID]:
    """The note that was known first stays, so a question about an earlier day still finds it.

    A note with a history of its own is never merged away: its earlier wording would be lost.
    Neither is a correction, because it carries a test case, nor a note with a change from Obsidian
    that waits for you.
    """
    waiting = {
        r["memory_id"]
        for r in conn.execute("SELECT memory_id FROM vault_changes WHERE status = 'waiting'")
    }
    groups = defaultdict(list)
    for note in notes:
        said = (same_words(note[k]) for k in ("title", "text", "cue", "why"))
        same = ("type", "level", "owner", "privacy", "origin", "ai_process", "true_from", "true_to")
        groups[(*said, *(note[k] for k in same))].append(note)
    gone: set[UUID] = set()
    for kept, *repeats in groups.values():
        for note in repeats:
            if note["version"] == 1 and note["type"] != "reflective" and note["id"] not in waiting:
                conn.execute(
                    "UPDATE memories SET merged_into = %s WHERE id = %s", (kept["id"], note["id"])
                )
                gone.add(note["id"])
    return gone


def _name_pairs(conn: psycopg.Connection, where: Where, notes: Sequence[dict]) -> bool:
    """Writes down the pairs to look at. True when there are more than were written."""
    held = {n["id"]: n for n in notes}
    version = {n["id"]: n["version"] for n in notes}
    settled = {
        (r["first_id"], r["second_id"])
        for r in conn.execute("SELECT * FROM memory_conflicts WHERE status <> 'open'")
        if (r["first_version"], r["second_version"])
        == (version.get(r["first_id"]), version.get(r["second_id"]))
    }
    # Each kind has its own room, and what you settled takes none.
    told = _first((p for p in _told(notes) if p[0] not in settled), MOST_PAIRS + 1)
    near = _first((p for p in _alike(conn, held) if p[0] not in settled), MOST_PAIRS + 1)
    # Found again each time, so a pair goes when one of its notes is corrected.
    conn.execute("DELETE FROM memory_conflicts WHERE status = 'open'")
    for (first, second), why in {**_first(near, MOST_PAIRS), **_first(told, MOST_PAIRS)}.items():
        conn.execute(
            "INSERT INTO memory_conflicts (tenant_id, first_id, second_id, first_version, "
            "second_version, why) VALUES (%s, %s, %s, %s, %s, %s)",
            (where.tenant_id, first, second, version[first], version[second], why),
        )
    return max(len(told), len(near)) > MOST_PAIRS


def _first(pairs: Iterable[tuple[Pair, str]] | dict[Pair, str], most: int) -> dict[Pair, str]:
    found = pairs.items() if isinstance(pairs, dict) else pairs
    return dict(itertools.islice(found, most))


def _told(notes: Sequence[dict]) -> Iterable[tuple[Pair, str]]:
    """Pairs whose words show that they belong together."""
    shapes = defaultdict(list)
    for note in notes:
        if note["type"] != "reflective":
            own = "" if note["title"] == store.short(note["text"]) else same_words(note["title"])
            shapes[(own, _shape(note["text"]))].append(note)
    corrections = [n for n in notes if n["type"] == "reflective"]
    for alike in (corrections, *shapes.values()):
        for a, b in itertools.combinations(alike, 2):
            if why := disagree(a, b):
                yield _in_order(a["id"], b["id"]), why
    for a, b in _on_one_thing(notes):
        if disagree(a, b) == ONE_FACT:
            yield _in_order(a["id"], b["id"]), ONE_FACT


def _alike(conn: psycopg.Connection, held: dict[UUID, dict]) -> Iterable[tuple[Pair, str]]:
    """Pairs that are near in meaning, nearest first. Those that disagree are found by `_told`."""
    for a, b in _near(conn):
        if a not in held or b not in held or not _same_figures(held[a], held[b]):
            continue
        if disagree(held[a], held[b]) in ("", REPEAT):
            yield (a, b), REPEAT


def disagree(a: dict, b: dict) -> str:
    """Why these two should be looked at together, or nothing. Two corrections are compared when
    they answer the same question, other notes when only figures, signs or a "not" differ."""
    mine, other = words_of(a["text"]), words_of(b["text"])
    if not _at_one_time(a, b):
        return ""
    if a["type"] == b["type"] == "reflective":
        if not _one_question(a["cue"] or a["title"], b["cue"] or b["title"]):
            return ""
    elif _shape(a["text"]) != _shape(b["text"]):
        return ONE_FACT if _one_fact(_about(a), _about(b)) else ""
    elif same_words(a["text"]) == same_words(b["text"]):
        return ""
    if _turns(mine) != _turns(other):
        return OPPOSITE
    if _figures(mine) != _figures(other):
        return FIGURES
    if a["type"] != "reflective":
        return REPEAT
    unclear = not _figures(mine) and same_words(a["text"]) != same_words(b["text"])
    return NOT_JUDGED if unclear else ""


@dataclass(frozen=True)
class _About:
    """What a note is on, without its small words."""

    words: frozenset[str]
    names: frozenset[str]
    figures: frozenset[str]
    when: frozenset[str]
    percent: bool


def _about(note: dict) -> _About:
    text = note["text"]
    if note["title"] != store.short(text):
        text = f"{note['title']}. {text}"
    when = {m[m.lastindex] for m in _YEAR_OF.finditer(text)}
    when |= {" ".join(m[0].lower().split()) for m in _DAY_OF.finditer(text)}
    rest = _DAY_OF.sub(" ", _YEAR_OF.sub(" ", text))
    words = [w.strip("%₹") for w in words_of(rest)]
    named = [m[0].lower() for m in _CAPITAL.finditer(rest) if m[0].lower() not in _LITTLE]
    # The first word has a capital in any case, so it is a name only when there is no other.
    first = words_of(rest)[:1]
    named = [n for n in named if (n,) != first] or named
    return _About(
        words=frozenset(_stem(w) for w in words if w.isalpha() and w not in _LITTLE),
        names=frozenset(_stem(n) for n in named),
        figures=frozenset(w for w in words if _FIGURE.search(w)),
        when=frozenset(when), percent=bool(_PERCENT.search(rest)),
    )  # fmt: skip


def _stem(word: str) -> str:
    end = next((e for e in _ENDINGS if word.endswith(e) and len(word) - len(e) > 3), "")
    return word.removesuffix(end)


def _one_fact(a: _About, b: _About) -> bool:
    """Other words for one thing, with other figures: "guided for 3 to 5 percent" and "expects 1 to
    2 percent". Only proposed, so it may be wrong, but not for another name, time or measure."""
    if a.figures <= b.figures or b.figures <= a.figures or a.percent != b.percent:
        return False
    if a.when and b.when and a.when != b.when:
        return False
    if a.names - b.words and b.names - a.words:
        return False
    shared = a.words & b.words
    needed = MOST_WORDS if shared & (a.names | b.names) else 1
    return len(shared) >= max(2, needed * min(len(a.words), len(b.words)))


def _on_one_thing(notes: Sequence[dict]) -> Iterable[tuple[dict, dict]]:
    """Pairs worth a look: they share a name, or neither has one."""
    about = {n["id"]: _about(n) for n in notes if n["type"] != "reflective"}
    names = {n for a in about.values() for n in a.names}
    groups = defaultdict(list)
    for note in notes:
        if (a := about.get(note["id"])) and a.figures:
            for name in (a.words & names) or {""}:
                groups[name].append(note)
    seen = set()
    for group in groups.values():
        for one, other in itertools.combinations(group, 2):
            pair = _in_order(one["id"], other["id"])
            if pair not in seen and _one_fact(about[one["id"]], about[other["id"]]):
                seen.add(pair)
                yield one, other


def _one_question(one: str, other: str) -> bool:
    a, b = (set(_shape(q)) for q in (one, other))
    return len(a & b) >= SAME_QUESTION * len(a | b)


def _turns(words: Iterable[str]) -> list[str]:
    """What turns a sentence round: "not", < and >, and a sign before a figure."""
    return sorted(w for w in words if w in _NOT or _IS_SIGN.match(w))


def _figures(words: Iterable[str]) -> set[str]:
    return {w for w in words if _FIGURE.search(w)}


def _shape(text: str) -> tuple[str, ...]:
    """The sentence without its figures, its signs and "not". A year is part of what it is about."""
    words = (w for w in words_of(text) if not (w in _NOT or w in _EMPTY or _IS_SIGN.match(w)))
    return tuple("#" if _FIGURE.search(w) and not _YEAR.match(w) else w for w in words)


def _at_one_time(a: dict, b: dict) -> bool:
    """A chairman until March and another one from April do not contradict each other."""
    apart = (a["true_to"] and b["true_from"] and a["true_to"] < b["true_from"]) or (
        b["true_to"] and a["true_from"] and b["true_to"] < a["true_from"]
    )
    return not apart


def _same_figures(a: dict, b: dict) -> bool:
    return _figures(words_of(a["text"])) == _figures(words_of(b["text"]))


def _near(conn: psycopg.Connection) -> list[Pair]:
    """The nearest notes of each note, through the vector index. It can miss one: that is why
    pairs found here are only proposed."""
    if (model := embed.embedder()) is None:
        return []
    row = conn.execute(
        "SELECT vector_dims(vector) AS n FROM memory_vectors WHERE model = %s LIMIT 1", (model.id,)
    ).fetchone()
    if row is None:
        return []
    size = f"vector({int(row['n'])})"
    # Without these, PostgreSQL may sort all notes once for each note while its counts are old.
    conn.execute("SET LOCAL enable_seqscan = off")
    conn.execute("SET LOCAL enable_sort = off")
    rows = conn.execute(
        f"""WITH now AS MATERIALIZED (
               SELECT DISTINCT ON (v.memory_id) v.memory_id, v.version FROM memory_versions v
               JOIN memories m ON m.id = v.memory_id WHERE m.merged_into IS NULL
               ORDER BY v.memory_id, v.version DESC),
           mine AS MATERIALIZED (
               SELECT x.memory_id, x.vector::{size} AS vector FROM memory_vectors x
               JOIN now USING (memory_id, version) WHERE x.model = %(model)s AND x.part = 0)
           SELECT a.memory_id AS first, b.memory_id AS second, b.far
           FROM mine a CROSS JOIN LATERAL (
               SELECT x.memory_id, x.version, x.vector::{size} <=> a.vector AS far
               FROM memory_vectors x
               WHERE x.model = %(model)s AND x.part = 0 AND vector_dims(x.vector) = {int(row["n"])}
               ORDER BY x.vector::{size} <=> a.vector LIMIT %(most)s) b
           JOIN now n ON n.memory_id = b.memory_id AND n.version = b.version
           WHERE b.memory_id <> a.memory_id AND b.far <= %(far)s""",
        {"model": model.id, "most": NEAREST, "far": 1 - ALIKE},
    ).fetchall()
    conn.execute("SET LOCAL enable_seqscan = on")
    conn.execute("SET LOCAL enable_sort = on")
    nearest = {_in_order(r["first"], r["second"]): r["far"] for r in rows}
    return sorted(nearest, key=lambda pair: (nearest[pair], pair))


def _in_order(a: UUID, b: UUID) -> Pair:
    return (a, b) if a < b else (b, a)


_SEEN = """
    CROSS JOIN LATERAL (SELECT version, text FROM memory_versions WHERE memory_id = c.{0}_id
        AND known_from <= %(day)s ORDER BY version DESC LIMIT 1) {0}"""


def pairs(
    where: Where, among: Iterable[UUID] | None = None, known_on: date | None = None
) -> list[dict]:
    """The open pairs, or only those between the notes in `among`. A pair is shown only while both
    notes say what they said when it was found, so an earlier day never shows a later wording."""
    ids = None if among is None else list(among)
    with where.db.space(where.tenant_id) as conn:
        return conn.execute(
            "SELECT c.first_id, c.second_id, c.why, first.text AS first, second.text AS second "
            f"FROM memory_conflicts c {_SEEN.format('first')} {_SEEN.format('second')} "
            "WHERE c.status = 'open' AND first.version = c.first_version "
            "AND second.version = c.second_version AND (%(ids)s::uuid[] IS NULL "
            " OR (c.first_id = ANY(%(ids)s) AND c.second_id = ANY(%(ids)s))) "
            "ORDER BY c.at, c.first_id, c.second_id",
            {"ids": ids, "day": known_on or today()},
        ).fetchall()


def both_right(where: Where, first: UUID, second: UUID) -> None:
    """You looked at the pair and both may stay, as they are now. It is not shown again until one
    of them changes."""
    pair = _in_order(first, second)
    with where.db.space(where.tenant_id) as conn:
        done = conn.execute(
            "DELETE FROM memory_conflicts WHERE first_id = %s AND second_id = %s RETURNING why",
            pair,
        ).fetchone()
        if done:
            conn.execute(
                "INSERT INTO memory_conflicts (tenant_id, first_id, second_id, first_version, "
                "second_version, why, status) SELECT %s, %s, %s, max(version) FILTER "
                "(WHERE memory_id = %s), max(version) FILTER (WHERE memory_id = %s), %s, "
                "'both_right' FROM memory_versions WHERE memory_id = ANY(%s)",
                (where.tenant_id, *pair, *pair, done["why"], list(pair)),
            )
    if not done:
        raise Refused("there is no such pair of notes")

"""Finds notes and evidence.

First the filters: what this reader may see, and what was known on the day. Then three searches,
by words, by meaning and by links. Their lists are merged by rank, and the best results are
cut to the room there is. The numbers used here were set on the "tune" half of
`cases/search.json`; `memory.quality` measures them on the other half.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

import psycopg

from finbuzz.core.contracts import SourceRef
from finbuzz.memory import embed, graph, store, vectors
from finbuzz.memory.records import LABELS, Found, Label, Where, same_words, today, tokens

WAYS = ("words", "meaning", "links")
MOST_FROM_EACH = 50
MOST_READ = 40
RANK_ROOM = 60
"""The usual constant of reciprocal rank fusion: how little one first place may count."""
LEAST_NEAR = 0.30
LEAST_COVERED = 0.5
"""The part of the question's rare words that a text must hold to count as found by words."""
CLOSE = 0.46
"""Below this, and with too few shared words and no link, a result is only the nearest there is.
Right answers in other words are often below it too. So they are shown, and the reader is told."""
LEAST_COVERED_ALONE = 0.25
"""The same, when there is no search by meaning to find the rest."""
ASKED_FOR_A_LINK = 2
"""How much the search by links counts when the question names a kind of link."""
FEW = 200
"""With fewer notes than this, a word's rarity says little. It counts as if there were more."""
_PRIVATE_TYPES = ("working",)
Key = tuple[UUID, int]


@dataclass(frozen=True)
class Recall:
    found: list[Found]
    left_out: list[Found]
    """Also fitting, but there was no room. Open them by `ref`."""
    notes: list[str]
    """What the reader must know about this search, such as a missing model."""
    close: bool = False
    """Whether anything found is close to the question. If not, these are only the nearest."""

    @property
    def tokens(self) -> int:
        return sum(cost(f) for f in self.found)


def cost(found: Found) -> int:
    return tokens(f"{found.title} {found.text}") + 20


_VISIBLE = {
    "memory": """
        visible AS NOT MATERIALIZED (
            SELECT v.memory_id AS id, v.version AS part, v.words, m.type
            FROM memory_versions v JOIN memories m ON m.id = v.memory_id
            WHERE m.merged_into IS NULL AND m.privacy = ANY(%(labels)s)
              AND (NOT %(for_model)s OR v.ai_process)
              AND (m.owner = %(reader)s OR NOT %(only_reader)s
                   AND (m.owner = '' OR %(reader)s = ''))
              AND (%(types)s::text[] IS NULL AND NOT m.type = ANY(%(hidden)s)
                   OR m.type = ANY(%(types)s))
              AND (%(origins)s::text[] IS NULL OR v.origin = ANY(%(origins)s))
              AND v.known_from <= %(day)s
              AND NOT EXISTS (SELECT 1 FROM memory_versions n WHERE n.memory_id = v.memory_id
                              AND n.version > v.version AND n.known_from <= %(day)s))""",
    "evidence": """
        visible AS NOT MATERIALIZED (
            SELECT c.document_id AS id, c.number AS part, c.words, d.kind AS type
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE d.privacy = ANY(%(labels)s) AND (NOT %(for_model)s OR d.ai_process)
              AND (%(types)s::text[] IS NULL OR d.kind = ANY(%(types)s))
              AND (%(symbols)s::text[] IS NULL OR d.symbol = ANY(%(symbols)s))
              AND d.known_from <= %(day)s)""",
}
# BM25: a rare word counts more than a common one, a long text less than a short one.
_WORDS = """
    asked AS (SELECT lex, plainto_tsquery('simple', lex) AS q
              FROM unnest(tsvector_to_array(search_words(%(question)s))) lex),
    size AS (SELECT greatest(count(*), %(few)s)::float AS n,
                    greatest(avg(length(words)), 1) AS usual FROM visible),
    hits AS (SELECT v.id, v.part, length(v.words) AS long, a.lex,
                    count(*) OVER (PARTITION BY a.lex) AS df
             FROM visible v JOIN asked a ON v.words @@ a.q),
    rare AS (SELECT a.lex, ln(1 + (n - coalesce(max(h.df), 0) + 0.5)
                                / (coalesce(max(h.df), 0) + 0.5)) AS worth
             FROM asked a CROSS JOIN size LEFT JOIN hits h USING (lex) GROUP BY a.lex, n)
    SELECT id, part,
           sum(worth * 2.2 / (1 + 1.2 * (0.25 + 0.75 * long / usual)))::float AS score,
           (sum(worth) / (SELECT sum(worth) FROM rare))::float AS covered
    FROM hits JOIN rare USING (lex) CROSS JOIN size
    GROUP BY id, part ORDER BY score DESC, id, part LIMIT %(most)s"""
_MEANING = """
    SELECT v.id, v.part, max(1 - (x.vector <=> %(vector)s::vector))::float AS score
    FROM visible v JOIN {table} x ON x.{id} = v.id AND x.{part} = v.part AND x.model = %(model)s
    GROUP BY v.id, v.part ORDER BY score DESC, v.id, v.part LIMIT %(most)s"""
_VECTORS = {
    "memory": {"table": "memory_vectors", "id": "memory_id", "part": "version"},
    "evidence": {"table": "chunk_vectors", "id": "document_id", "part": "number"},
}
_TIED = """
    SELECT v.id, v.part, t.entity_id FROM visible v JOIN mentions t ON t.{id} = v.id
    WHERE t.entity_id = ANY(%(entities)s) AND t.known_from <= %(day)s"""
_READ = {
    "memory": """
        SELECT 'memory' AS kind, v.memory_id AS id, v.version AS part, m.type, v.title, v.text,
               v.status, v.origin, v.source, v.page, '' AS section, m.privacy, v.ai_process,
               v.true_from, v.true_to, v.known_from, v.confidence, v.why,
               (SELECT count(*) FILTER (WHERE helpful) FROM memory_uses u
                WHERE u.memory_id = v.memory_id) AS helped,
               (SELECT max(at)::date FROM memory_uses u
                WHERE u.memory_id = v.memory_id AND u.how = 'asked') AS last_used
        FROM memory_versions v JOIN memories m ON m.id = v.memory_id
        JOIN unnest(%s::uuid[], %s::int[]) AS k (id, part)
          ON k.id = v.memory_id AND k.part = v.version""",
    "evidence": """
        SELECT 'evidence' AS kind, c.document_id AS id, c.number AS part, d.kind AS type, d.title,
               c.text, '' AS status, 'outside' AS origin, d.source,
               coalesce(c.page::text, '') AS page, c.section, d.privacy, d.ai_process,
               NULL::date AS true_from, NULL::date AS true_to, d.known_from,
               NULL::real AS confidence, '' AS why, 0 AS helped, NULL::date AS last_used
        FROM chunks c JOIN documents d ON d.id = c.document_id
        JOIN unnest(%s::uuid[], %s::int[]) AS k (id, part)
          ON k.id = c.document_id AND k.part = c.number""",
}


def recall(
    where: Where, query: str, known_on: date | None = None, types: Sequence[str] | None = None,
    budget_tokens: int = 1500, for_model: bool = True, *, kind: str = "memory",
    origins: Sequence[str] | None = None, symbols: Sequence[str] | None = None,
    privacy: Label = "personal", reader: str = "", only_reader: bool = False,
    ways: Sequence[str] = WAYS,
    least_near: float = LEAST_NEAR,
) -> Recall:  # fmt: skip
    """What memory knows about `query`.

    `known_on` hides everything the public, or you, could not know on that day. `for_model`
    leaves out holdings and whatever its source does not let a hosted model read; `privacy` is
    then the label of the run. `reader` is the name of an agent that sees only its own notes and
    the shared ones, or only its own with `only_reader`. `ways` is for measuring one search alone.
    """
    day = known_on or today()
    labels = [x for x in LABELS if x != "holdings"] if for_model else list(LABELS)
    if for_model:
        labels = [x for x in labels if LABELS.index(x) <= LABELS.index(privacy)]
    given: dict[str, Any] = {
        "question": query, "day": day, "labels": labels, "for_model": for_model,
        "reader": reader, "only_reader": only_reader,
        "types": list(types) if types else None, "hidden": list(_PRIVATE_TYPES),
        "origins": list(origins) if origins else None,
        "symbols": list(symbols) if symbols else None, "most": MOST_FROM_EACH, "few": FEW,
    }  # fmt: skip
    notes: list[str] = []
    if not _holds_any(where, kind):
        return Recall([], [], [])
    vector = _vector(where, kind, query, notes) if "meaning" in ways else None
    with where.db.space(where.tenant_id) as conn:
        conn.execute(vectors.WHOLE)
        lists: dict[str, dict[Key, int]] = {}
        worth: dict[str, float] = {}
        close: set[Key] = set()
        if "words" in ways:
            least = LEAST_COVERED if vector or "meaning" not in ways else LEAST_COVERED_ALONE
            lists["words"], held = _by_words(conn, kind, given, least)
            close |= held
        if vector:
            lists["meaning"], near = _by_meaning(conn, kind, given, vector, least_near)
            close |= near
        if "links" in ways:
            lists["links"], asked = _by_links(conn, kind, given)
            worth["links"] = ASKED_FOR_A_LINK if asked else 1
            close |= set(lists["links"])
        merged = merge(lists, worth)[:MOST_READ]
        rows = _read(conn, kind, [key for key, _, _ in merged])
        ranked = _ranked(merged, rows, day, close, now=known_on is None)
        # Whoever calls this may save what it gets. So the run is known when a note is deleted.
        column = "memory_id" if kind == "memory" else "document_id"
        store.used(conn, where, {f.id for f in ranked}, "shown", column)
    kept, left = _fit(ranked, budget_tokens)
    return Recall(kept, left, notes, any(f.close for f in ranked))


def _holds_any(where: Where, kind: str) -> bool:
    """With nothing saved there is no reason to load the model."""
    table = "memories" if kind == "memory" else "documents"
    with where.db.space(where.tenant_id) as conn:
        return conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table}) AS any").fetchone()["any"]


def _vector(where: Where, kind: str, query: str, notes: list[str]) -> tuple[str, str] | None:
    model = embed.embedder()
    if model is None:
        notes.append(embed.MISSING)
        return None
    vectors.fill(where, kind, most=vectors.AT_ONCE)
    return model.id, vectors.literal(model.question(query))


def _one_by_one(keys: list[Key]) -> dict[Key, int]:
    return {key: place for place, key in enumerate(keys, start=1)}


def _by_words(
    conn: psycopg.Connection, kind: str, given: dict, least: float
) -> tuple[dict[Key, int], set[Key]]:  # fmt: skip
    """The place of each, and those that hold enough of the question to be close to it."""
    rows = conn.execute(f"WITH {_VISIBLE[kind]}, {_WORDS}", given).fetchall()
    kept = _one_by_one([(r["id"], r["part"]) for r in rows if r["covered"] >= least])
    return kept, {(r["id"], r["part"]) for r in rows if r["covered"] >= LEAST_COVERED}


def _by_meaning(
    conn: psycopg.Connection, kind: str, given: dict, vector: tuple[str, str], least: float
) -> tuple[dict[Key, int], set[Key]]:
    """The place of each, and those that are close to the question."""
    model, asked = vector
    rows = conn.execute(
        f"WITH {_VISIBLE[kind]} {_MEANING.format(**_VECTORS[kind])}",
        {**given, "model": model, "vector": asked},
    ).fetchall()
    kept = _one_by_one([(r["id"], r["part"]) for r in rows if r["score"] >= least])
    return kept, {(r["id"], r["part"]) for r in rows if r["score"] >= CLOSE}


def _by_links(conn: psycopg.Connection, kind: str, given: dict) -> tuple[dict[Key, int], bool]:
    """Notes on what the question names and on what is linked to that, and whether the question
    asks for a link. Notes that are equally near share one place: links say nothing between them."""
    names, proofs = graph.near(conn, given["question"], given["day"], given["labels"])
    if not names:
        return {}, False
    rows = conn.execute(
        f"WITH {_VISIBLE[kind]} {_TIED.format(**_VECTORS[kind])}",
        {**given, "entities": list(names)},
    ).fetchall()
    best: dict[Key, graph.Place] = {}
    for row in rows:
        place = min(names[row["entity_id"]], proofs.get(row["id"], names[row["entity_id"]]))
        key = (row["id"], row["part"])
        best[key] = min(best.get(key, place), place)
    order = sorted(best.values())
    places = {key: order.index(place) + 1 for key, place in best.items()}
    kept = {key: place for key, place in places.items() if place <= MOST_FROM_EACH}
    return kept, any(not place[0] for place in best.values())


def merge(
    lists: dict[str, dict[Key, int]], worth: dict[str, float] | None = None
) -> list[tuple[Key, float, tuple[str, ...]]]:
    """Reciprocal rank fusion: a place near the top of several lists beats one first place."""
    scores: dict[Key, float] = {}
    ways: dict[Key, tuple[str, ...]] = {}
    for way, keys in lists.items():
        for key, place in keys.items():
            scores[key] = scores.get(key, 0) + (worth or {}).get(way, 1) / (RANK_ROOM + place)
            ways[key] = (*ways.get(key, ()), way)
    order = sorted(scores, key=lambda k: (-scores[k], -len(ways[k]), str(k[0]), k[1]))
    return [(k, scores[k], ways[k]) for k in order]


def _read(conn: psycopg.Connection, kind: str, keys: list[Key]) -> dict[Key, dict]:
    rows = conn.execute(_READ[kind], ([k[0] for k in keys], [k[1] for k in keys])).fetchall()
    return {(r["id"], r["part"]): r for r in rows}


_QUALITY = {"checked": 1.0, "user_stated": 1.0, "model_view": 0.4, "": 0.8}
_LASTING = ("user", "procedural", "reflective")
HALF_LIFE_DAYS = 730
UNUSED_DAYS = 180
FADED = 0.9
ENDED = 0.8


def _weight(row: dict, day: date, now: bool) -> float:
    """At most a tenth up or down, so that what fits the question stays first."""
    age = max((day - row["known_from"]).days, 0)
    fresh = 1.0 if row["type"] in _LASTING else 0.5 ** (age / HALF_LIFE_DAYS)
    weight = 0.95 + 0.05 * _QUALITY[row["status"]] + 0.03 * fresh
    if row["true_to"] and row["true_to"] < day:
        weight *= ENDED
    if now:
        weight += 0.02 * min(row["helped"], 3) / 3
        unused = (day - (row["last_used"] or row["known_from"])).days > UNUSED_DAYS
        if unused and row["status"] == "model_view":
            weight *= FADED
    return weight


def _ranked(
    merged: list, rows: dict[Key, dict], day: date, close: set[Key], now: bool
) -> list[Found]:
    found = []
    for key, score, ways in merged:
        if (row := rows.get(key)) is None:
            continue
        weight = _weight(row, day, now)
        row = {k: v for k, v in row.items() if k not in ("helped", "last_used")}
        row["source"] = SourceRef.model_validate(row["source"])
        found.append(Found(**row, by=ways, score=score * weight, close=key in close))
    first: dict[str, Found] = {}
    for one in sorted(found, key=lambda f: -f.score):
        first.setdefault(same_words(one.text), one)
    return list(first.values())


def _fit(ranked: list[Found], budget: int) -> tuple[list[Found], list[Found]]:
    """The best that fit. A long one that does not fit may be followed by a short one that does."""
    kept, left, room = [], [], budget
    for one in ranked:
        if cost(one) <= room:
            kept.append(one)
            room -= cost(one)
        else:
            left.append(one)
    return kept, left


def measure(places: Sequence[int | None], top: int = 5) -> dict[str, float]:
    """Share of questions whose right note was among the first `top`, and the mean of 1/place."""
    if not places:
        return {"top": math.nan, "mrr": math.nan}
    return {
        "top": sum(1 for p in places if p and p <= top) / len(places),
        "mrr": sum(1 / p for p in places if p) / len(places),
    }

"""Vectors of notes and pieces. They can always be made again from the text."""

from __future__ import annotations

import re

import psycopg

from finbuzz.memory import embed
from finbuzz.memory.records import Where, tokens

AT_ONCE = 64
WHOLE = "SET LOCAL enable_nestloop = off"
"""For queries that look at every note. PostgreSQL counts rows only now and then. While it still
believes that there are few, it would compare each note with each other one."""
_SENTENCE = re.compile(r"(?<=[.!?।\n])\s+")
_MISSING = {
    "memory": """
        SELECT v.memory_id AS id, v.version AS part, concat_ws('. ', nullif(v.cue, ''),
            CASE WHEN NOT starts_with(v.text, rtrim(v.title, '…')) THEN v.title END, v.text
        ) AS text FROM memory_versions v WHERE NOT EXISTS (SELECT 1 FROM memory_vectors x
            WHERE x.memory_id = v.memory_id AND x.version = v.version AND x.model = %s)
        ORDER BY v.received_at DESC LIMIT %s""",
    "evidence": """
        SELECT c.document_id AS id, c.number AS part, c.heading || '. ' || c.text AS text
        FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunk_vectors x
            WHERE x.document_id = c.document_id AND x.number = c.number AND x.model = %s)
        LIMIT %s""",
}
# The text may be deleted while its vector is being made. Then nothing is saved.
_SAVE = {
    "memory": """
        INSERT INTO memory_vectors (tenant_id, memory_id, version, model, part, vector)
        SELECT tenant_id, memory_id, version, %s, %s, %s::vector FROM memory_versions
        WHERE memory_id = %s AND version = %s ON CONFLICT DO NOTHING""",
    "evidence": """
        INSERT INTO chunk_vectors (tenant_id, document_id, number, model, part, vector)
        SELECT tenant_id, document_id, number, %s, %s, %s::vector FROM chunks
        WHERE document_id = %s AND number = %s ON CONFLICT DO NOTHING""",
}


def fill(where: Where, kind: str, most: int | None = None) -> int:
    """Makes the vectors that are missing: for new text, or for all after a change of model."""
    model = embed.embedder()
    if model is None:
        return 0
    done = 0
    while most is None or done < most:
        with where.db.space(where.tenant_id) as conn:
            conn.execute(WHOLE)
            rows = conn.execute(_MISSING[kind], (model.id, AT_ONCE)).fetchall()
        if not rows:
            break
        parts = [(r, n, p) for r in rows for n, p in enumerate(split(r["text"]))]
        made = model.texts([p for _, _, p in parts])
        with where.db.space(where.tenant_id) as conn:
            _save(conn, kind, model.id, parts, made)
        done += len(rows)
    return done


def _save(conn: psycopg.Connection, kind: str, model: str, parts: list, made: list) -> None:
    for (row, number, _), vector in zip(parts, made, strict=True):
        conn.execute(_SAVE[kind], (model, number, literal(vector), row["id"], row["part"]))


def literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"


def split(text: str, most: int = embed.PART_TOKENS) -> list[str]:
    """Whole sentences up to the length the model can read. A longer sentence is cut by words."""
    parts: list[str] = []
    now = ""
    for piece in _pieces(text, most):
        if now and tokens(f"{now} {piece}") > most:
            parts.append(now)
            now = piece
        else:
            now = f"{now} {piece}".strip()
    return [*parts, now] if now else parts


def _pieces(text: str, most: int) -> list[str]:
    found = []
    for sentence in _SENTENCE.split(text.strip()):
        found += [sentence] if tokens(sentence) <= most else sentence.split()
    return [p for p in found if p]

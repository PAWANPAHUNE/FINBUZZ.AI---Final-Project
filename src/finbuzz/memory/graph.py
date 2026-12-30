"""Companies, people, funds and the dated links between them.

Plain tables and recursive queries. Used for relationship questions only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from uuid import UUID, uuid4

import psycopg

from finbuzz.memory.private import LETTERS
from finbuzz.memory.records import LABELS, Entity, Link, Refused, Where, today

MOST_STEPS = 2
_NAMES = "SELECT id, kind, name FROM entities"
_EARLIEST = (
    "ON CONFLICT (tenant_id, entity_id, memory_id, document_id) DO UPDATE "
    "SET known_from = least(mentions.known_from, excluded.known_from)"
)
_PIECES = """(SELECT c.tenant_id, c.document_id, d.title, c.text, d.known_from FROM chunks c
    JOIN documents d ON d.id = c.document_id) held"""


def attach(
    conn: psycopg.Connection, tenant_id: UUID, to: dict[str, UUID], text: str,
    about: Iterable[Entity] = (), links: Iterable[Link] = (), *, known_from: date,
) -> None:  # fmt: skip
    """Ties a note or document (`to`) to what it is about. Known names in the text count too.
    `known_from` is the day on which this wording was known."""
    [(column, target)] = to.items()
    links = tuple(links)
    ends = [e for link in links for e in (link.first, link.second)]
    named = {e: _entity(conn, tenant_id, e) for e in dict.fromkeys([*about, *ends])}
    known = conn.execute(_NAMES).fetchall()
    for entity_id in {*named.values(), *(e["id"] for e in named_in(text, known))}:
        conn.execute(
            f"INSERT INTO mentions (tenant_id, entity_id, {column}, known_from) "
            f"VALUES (%s, %s, %s, %s) {_EARLIEST}",
            (tenant_id, entity_id, target, known_from),
        )
    for link in links:
        conn.execute(
            f"INSERT INTO entity_links (tenant_id, id, from_id, relation, to_id, {column}, "
            "known_from) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, uuid4(), named[link.first], link.relation.strip().lower(),
             named[link.second], target, known_from),
        )  # fmt: skip


def end_links(conn: psycopg.Connection, note_id: UUID, version: int) -> None:
    """The text that stated them was corrected after this version."""
    conn.execute(
        "UPDATE entity_links SET last_version = %s WHERE memory_id = %s AND last_version IS NULL",
        (version, note_id),
    )


def links_of_notes(conn: psycopg.Connection) -> list[dict]:
    """Every link that a note states, with its names and dates, as known today."""
    return conn.execute(
        f"WITH {_LINKS} SELECT l.memory_id, a.name AS first, l.relation, b.name AS second, "
        "l.true_to FROM seen_links l JOIN entities a ON a.id = l.from_id "
        "JOIN entities b ON b.id = l.to_id WHERE l.memory_id IS NOT NULL ORDER BY a.name, b.name",
        {"day": today(), "labels": list(LABELS)},
    ).fetchall()


def _entity(conn: psycopg.Connection, tenant_id: UUID, entity: Entity) -> UUID:
    name = " ".join(entity.name.split())
    if len(name) < 2:
        raise Refused("a name needs at least 2 letters")
    conn.execute(
        "INSERT INTO entities (tenant_id, id, kind, name) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT DO NOTHING",
        (tenant_id, uuid4(), entity.kind, name),
    )
    return conn.execute(
        "SELECT id FROM entities WHERE kind = %s AND lower(name) = lower(%s)", (entity.kind, name)
    ).fetchone()["id"]


def named_in(text: str, entities: Iterable[dict]) -> list[dict]:
    lower = text.lower()
    return [
        e
        for e in entities
        if e["name"].lower() in lower
        and re.search(rf"(?<!{LETTERS}){re.escape(e['name'].lower())}(?!{LETTERS})", lower)
    ]


def mention_known(where: Where) -> None:
    """Ties older notes to names that were learned later."""
    with where.db.space(where.tenant_id) as conn:
        for entity in conn.execute(_NAMES).fetchall():
            pattern = rf"(^|\W){re.escape(entity['name'].lower())}(\W|$)"
            for table, column in (
                ("memory_versions", "memory_id"),
                (_PIECES, "document_id"),
            ):
                conn.execute(
                    f"INSERT INTO mentions (tenant_id, entity_id, {column}, known_from) "
                    f"SELECT tenant_id, %s::uuid, {column}, min(known_from) FROM {table} "
                    "WHERE lower(title || ' ' || text) ~ %s "
                    f"GROUP BY tenant_id, {column} {_EARLIEST}",
                    (entity["id"], pattern),
                )


# Links this reader may see and that were known on the day, with the dates that the note behind each
# link gave on that day. An end that was learned or changed later is not shown.
_LINKS = """
    seen_links AS (
        SELECT l.from_id, l.relation, l.to_id, l.memory_id, l.document_id, v.true_from,
               least(v.true_to, ended.day) AS true_to
        FROM entity_links l LEFT JOIN memories m ON m.id = l.memory_id
        LEFT JOIN documents d ON d.id = l.document_id
        LEFT JOIN LATERAL (SELECT true_from, true_to FROM memory_versions
            WHERE memory_id = l.memory_id AND known_from <= %(day)s
              AND version <= coalesce(l.last_version, version)
            ORDER BY version DESC LIMIT 1) v ON true
        LEFT JOIN LATERAL (SELECT min(known_from) AS day FROM memory_versions
            WHERE memory_id = l.memory_id AND known_from <= %(day)s
              AND version > l.last_version) ended ON true
        WHERE l.known_from <= %(day)s AND coalesce(m.privacy, d.privacy) = ANY(%(labels)s))"""
_WALK = f"""
    WITH RECURSIVE {_LINKS},
    both_ways AS (SELECT from_id AS a, relation, to_id AS b, coalesce(memory_id, document_id)
                      AS proof FROM seen_links
                  UNION ALL SELECT to_id, relation, from_id, coalesce(memory_id, document_id)
                      FROM seen_links),
    walk (id, steps, relations, path, proof) AS (
        SELECT start, 0, ARRAY[]::text[], ARRAY[start], NULL::uuid
        FROM unnest(%(start)s::uuid[]) start
        UNION ALL
        SELECT w.b, walk.steps + 1, walk.relations || w.relation, walk.path || w.b, w.proof
        FROM walk JOIN both_ways w ON w.a = walk.id
        WHERE walk.steps < %(steps)s AND NOT w.b = ANY(walk.path))
    SELECT id, steps, relations, proof FROM walk"""
Place = tuple[bool, bool, int]
"""Smaller is nearer to what was asked. Its first part is False for a link the question names."""


def near(
    conn: psycopg.Connection, question: str, day: date, labels: list[str]
) -> tuple[dict[UUID, Place], dict[UUID, Place]]:
    """The names in the question and what is linked to them, and the notes that prove the links.

    "Who else does the promoter of X control?" is about the far end of that link, not about X, so
    when the question names a kind of link, what lies at its far end comes first.
    """
    start = [e["id"] for e in named_in(question, conn.execute(_NAMES).fetchall())]
    if not start:
        return {}, {}
    rows = conn.execute(
        _WALK, {"start": start, "steps": MOST_STEPS, "day": day, "labels": labels}
    ).fetchall()
    names: dict[UUID, Place] = {}
    proofs: dict[UUID, Place] = {}
    for row in rows:
        asked = any(_asks_for(question, r) for r in row["relations"])
        far = -row["steps"] if asked else row["steps"]
        for found, key, only_named in ((names, row["id"], True), (proofs, row["proof"], False)):
            place = (not asked, only_named, far)
            if key is not None:
                found[key] = min(found.get(key, place), place)
    return names, proofs


def _asks_for(question: str, relation: str) -> bool:
    """A question about a "manager" asks for the link "manages": the first letters are enough."""
    words = re.findall(r"\w{4,}", question.lower())
    return any(w[:4] == r[:4] for r in re.findall(r"\w{4,}", relation) for w in words)


def around(
    where: Where, name: str = "", *, known_on: date | None = None, steps: int = MOST_STEPS,
    from_notes: bool = False,
) -> dict:  # fmt: skip
    """The map around one name, or all of it: entities, and links that each name their proof.

    `from_notes`: only links that stand in a note, not those that code read in a filing."""
    given = {"day": known_on or today(), "labels": list(LABELS), "steps": steps}
    with where.db.space(where.tenant_id) as conn:
        every = conn.execute(_NAMES).fetchall()
        rows = conn.execute(
            f"WITH {_LINKS} SELECT * FROM seen_links "
            f"{'WHERE memory_id IS NOT NULL' if from_notes else ''} ORDER BY relation",
            given,
        ).fetchall()
        kept = {r[end] for r in rows for end in ("from_id", "to_id")}
        if name:
            start = [e["id"] for e in every if name.strip().lower() in e["name"].lower()]
            kept = {r["id"] for r in conn.execute(_WALK, {**given, "start": start})}
            rows = [r for r in rows if r["from_id"] in kept and r["to_id"] in kept]
    return {"entities": [e for e in every if e["id"] in kept], "links": rows}

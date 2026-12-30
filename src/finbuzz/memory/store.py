"""Writes notes, corrects them by adding a version, and deletes them with everything they left."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4, uuid5

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import storable
from finbuzz.core.secrets import redact
from finbuzz.memory import graph, vectors
from finbuzz.memory.private import label_for
from finbuzz.memory.records import (
    MOST_TEXT,
    STATUS,
    Entity,
    Label,
    Level,
    Link,
    Origin,
    Refused,
    Type,
    Where,
    run_of,
    same_words,
    strictest_label,
    today,
    yours,
)

LONGEST_TITLE = 80
LEAST_QUOTE = 12
"""A shorter line, such as "Buy", may stand in an answer for another reason."""
_QUOTE = re.compile(r"\s*\n[\s>*•-]*|(?<=[.!?।])\s+")
KEEP = object()
BARRED = {
    "outside": ("user", "procedural", "reflective"), "model": ("user", "procedural"),
    "finbuzz": ("user",),
}  # fmt: skip
# From the least to the most.
_TRUST = ("outside", "model", "you", "finbuzz")
_WHO = {"you": "you", "finbuzz": "Finbuzz", "model": "a model", "outside": "text from outside"}
_NOW = """
    SELECT v.memory_id AS id, v.version, m.privacy, v.origin, v.known_from
    FROM memory_versions v JOIN memories m ON m.id = v.memory_id
    WHERE v.memory_id = %s ORDER BY v.version DESC LIMIT 1"""


@dataclass(frozen=True)
class Saved:
    id: UUID
    version: int
    privacy: Label
    origin: Origin
    known_from: date
    new: bool = True


def remember(
    where: Where, type: Type, text: str, *, origin: Origin, title: str = "", cue: str = "",
    why: str = "", source: SourceRef | None = None, page: str = "",
    confidence: float | None = None, privacy: Label = "personal", level: Level = "you",
    owner: str = "", true_from: date | None = None, true_to: date | None = None,
    published_on: date | None = None, about: Iterable[Entity] = (), links: Iterable[Link] = (),
    from_memories: Sequence[UUID] = (), from_documents: Sequence[UUID] = (),
    own_words_on: Sequence[UUID] = (), key: str | None = None, fill: bool = True,
) -> Saved:  # fmt: skip
    """Saves one note.

    `origin` says who speaks and decides the status. Text from outside is not a note: store it
    with `evidence.add`. What a model concludes from evidence becomes "outside" by itself.
    `own_words_on` are notes that you changed into this one: it takes over their rights and
    privacy, but it stays when they are deleted. `key` names the note, so that a run that is done
    again does not save it twice. With many notes at once, `fill=False` leaves the vectors to the
    next search or to one call of `vectors.fill`.
    """
    text, title, cue, why = (storable(t).strip() for t in (text, title, cue, why))
    source = source or yours()
    _check_text(text, title, cue, why)
    _check_dates(published_on, true_from, true_to)
    if not source.rights.store:
        raise Refused(f"the terms of {source.provider} do not allow storing this")
    note_id = uuid5(where.tenant_id, key) if key else uuid4()
    with where.db.space(where.tenant_id) as conn:
        if old := conn.execute(_NOW, (note_id,)).fetchone():
            return Saved(**old, new=False)
        parents = _parents(conn, [*from_memories, *own_words_on], from_documents)
        from_outside = any(p["origin"] == "outside" for p in parents)
        if origin == "model" and from_outside:
            origin = "outside"
        barred = BARRED.get(origin, ()) + (BARRED["outside"] if from_outside else ())
        if type in barred and origin != "you":
            who = _WHO["outside" if from_outside else origin]
            raise Refused(f"a {type} note must come from you, not from {who}")
        # A summary cannot have been known before what it sums up.
        if published_on and parents:
            published_on = max(published_on, *(p["known_from"] for p in parents))
        label = strictest_label(
            [label_for(f"{title}\n{text}\n{cue}\n{why}", privacy), *(p["privacy"] for p in parents)]
        )
        conn.execute(
            "INSERT INTO memories (tenant_id, id, type, level, owner, privacy, run_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (where.tenant_id, note_id, type, level, owner, label, run_of(where)),
        )
        given = {
            "title": title or short(text), "text": text, "cue": cue, "origin": origin,
            "source": source, "page": page, "confidence": confidence, "true_from": true_from,
            "true_to": true_to, "published_on": published_on, "why": why,
            "ai_process": source.rights.ai_process and all(p["ai_process"] for p in parents),
        }  # fmt: skip
        known_from = _add_version(conn, where.tenant_id, note_id, 1, given)
        _made_from(conn, where.tenant_id, note_id, from_memories, from_documents)
        _made_from(conn, where.tenant_id, note_id, own_words_on, (), own_words=True)
        graph.attach(
            conn, where.tenant_id, {"memory_id": note_id}, f"{title} {text}", about, links,
            known_from=known_from,
        )  # fmt: skip
        used(conn, where, [note_id], "written")
    if fill:
        vectors.fill(where, "memory", most=1)
    return Saved(note_id, 1, label, origin, known_from)


def _parents(
    conn: psycopg.Connection, memories: Sequence[UUID], documents: Sequence[UUID]
) -> list[dict]:
    """What a note is made from passes on its privacy, its rights and the mark "outside"."""
    if not memories and not documents:
        return []
    found = conn.execute(
        "SELECT DISTINCT ON (m.id) m.privacy, v.origin, v.ai_process, v.known_from FROM memories m "
        "JOIN memory_versions v ON v.memory_id = m.id WHERE m.id = ANY(%s) "
        "ORDER BY m.id, v.version DESC",
        (list(memories),),
    ).fetchall()
    found += conn.execute(
        "SELECT privacy, 'outside' AS origin, ai_process, known_from FROM documents "
        "WHERE id = ANY(%s)",
        (list(documents),),
    ).fetchall()
    if len(found) != len(set(memories)) + len(set(documents)):
        raise Refused("a note this one is based on does not exist any more")
    return found


def _made_from(
    conn: psycopg.Connection, tenant_id: UUID, note_id: UUID, memories: Sequence[UUID],
    documents: Sequence[UUID], own_words: bool = False,
) -> None:  # fmt: skip
    for parents, column in ((memories, "from_memory"), (documents, "from_document")):
        for parent in parents:
            conn.execute(
                f"INSERT INTO memory_origins (tenant_id, memory_id, {column}, own_words) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (tenant_id, note_id, parent, own_words),
            )


def _add_version(
    conn: psycopg.Connection, tenant_id: UUID, note_id: UUID, version: int, given: dict
) -> date:
    row = {
        **given, "tenant_id": tenant_id, "memory_id": note_id, "version": version,
        "status": STATUS[given["origin"]], "source": Jsonb(given["source"].model_dump(mode="json")),
    }  # fmt: skip
    return conn.execute(
        f"INSERT INTO memory_versions ({', '.join(row)}) VALUES "
        f"({', '.join(['%s'] * len(row))}) RETURNING known_from",
        tuple(row.values()),
    ).fetchone()["known_from"]


def _check_text(text: str, title: str, *others: str) -> None:
    if not text:
        raise Refused("the note is empty")
    if len(text) > MOST_TEXT:
        raise Refused(f"a note may have at most {MOST_TEXT:,} characters. Save it as a source")
    if any(redact(t) != t for t in (text, title, *others)):
        raise Refused("this holds a key or a password. Take it out first")


def _check_dates(published_on: date | None, true_from: date | None, true_to: date | None) -> None:
    if published_on and published_on > today():
        raise Refused("the date of publishing lies in the future")
    if true_from and true_to and true_to < true_from:
        raise Refused("the end date is before the start date")


def short(text: str) -> str:
    first = text.strip().splitlines()[0]
    return first if len(first) <= LONGEST_TITLE else first[: LONGEST_TITLE - 1].rstrip() + "…"


def kept_id(conn: psycopg.Connection, note_id: UUID) -> UUID:
    """The note that this one was joined to, or the note itself."""
    row = conn.execute(
        "WITH RECURSIVE way (id, into_id, step) AS ("
        " SELECT id, merged_into, 0 FROM memories WHERE id = %s UNION ALL"
        " SELECT m.id, m.merged_into, step + 1 FROM way JOIN memories m ON m.id = way.into_id)"
        " SELECT id FROM way ORDER BY step DESC LIMIT 1",
        (note_id,),
    ).fetchone()
    return row["id"] if row else note_id


def correct(
    where: Where, note_id: UUID, *, why: str, origin: Origin = "you", text: str | None = None,
    title: str | None = None, true_from: date | None | object = KEEP,
    true_to: date | None | object = KEEP, published_on: date | None = None,
    source: SourceRef | None = None, privacy: Label | None = None,
) -> Saved:  # fmt: skip
    """Adds a version. The old one stays, and is what a question about an earlier day still sees.

    The new version counts as known from today, unless `published_on` says when it came out.
    A repeat is hidden behind the note it was joined to, so that one is corrected.
    """
    text, title, why = (storable(t).strip() if t else t for t in (text, title, why))
    with where.db.space(where.tenant_id) as conn:
        note_id = kept_id(conn, note_id)
        held = conn.execute(
            "SELECT type, privacy FROM memories WHERE id = %s FOR UPDATE", (note_id,)
        ).fetchone()
        if held is None:
            raise Refused("there is no such note")
        if held["type"] in BARRED.get(origin, ()):
            raise Refused(f"a {held['type']} note can be changed by you only")
        old = conn.execute(
            "SELECT * FROM memory_versions WHERE memory_id = %s ORDER BY version DESC LIMIT 1",
            (note_id,),
        ).fetchone()
        same_text = same_words(text or old["text"]) == same_words(old["text"])
        if same_text or origin == "model":
            # A new date or name does not make another's words yours, nor a checked fact of yours.
            origin = min(origin, old["origin"], key=_TRUST.index)
            source = source or (SourceRef.model_validate(old["source"]) if same_text else None)
        own_title = old["title"] != short(old["text"])
        new = {
            "title": title or (old["title"] if own_title or not text else short(text)),
            "text": text or old["text"], "cue": old["cue"], "origin": origin,
            "source": source or _source_after(origin, old), "ai_process": old["ai_process"],
            "page": old["page"], "confidence": None,
            "true_from": old["true_from"] if true_from is KEEP else true_from,
            "true_to": old["true_to"] if true_to is KEEP else true_to,
            "published_on": published_on, "why": why,
        }  # fmt: skip
        if _says_the_same(old, new) and privacy in (None, held["privacy"]):
            return Saved(**conn.execute(_NOW, (note_id,)).fetchone(), new=False)
        _check_text(new["text"], new["title"], why)
        _check_dates(published_on, new["true_from"], new["true_to"])
        words = f"{new['title']} {new['text']}"
        label = label_for(f"{words}\n{old['cue']}\n{why}", privacy or held["privacy"])
        if label != held["privacy"]:
            conn.execute("UPDATE memories SET privacy = %s WHERE id = %s", (label, note_id))
        known_from = _add_version(conn, where.tenant_id, note_id, old["version"] + 1, new)
        graph.attach(conn, where.tenant_id, {"memory_id": note_id}, words, known_from=known_from)
        if not same_text:
            graph.end_links(conn, note_id, old["version"])
        used(conn, where, [note_id], "written")
    vectors.fill(where, "memory", most=1)
    return Saved(note_id, old["version"] + 1, label, origin, known_from)


def _source_after(origin: Origin, old: dict) -> SourceRef:
    """Your words now, but still with the rights of the text they began as."""
    source = SourceRef.model_validate(old["source"])
    if origin != "you":
        return source
    return yours("your correction").model_copy(update={"rights": source.rights})


def _says_the_same(old: dict, new: dict) -> bool:
    """A run that was stopped and goes on must not add the same version twice."""
    fields = ("title", "text", "origin", "true_from", "true_to", "published_on", "why")
    return all(old[f] == new[f] for f in fields)


def used(
    conn: psycopg.Connection, where: Where, ids: Iterable[UUID], how: str,
    column: str = "memory_id",
) -> None:  # fmt: skip
    if (run_id := run_of(where)) is None:
        return
    for one in ids:
        conn.execute(
            f"INSERT INTO memory_uses (tenant_id, run_id, {column}, how) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (where.tenant_id, run_id, one, how),
        )


def versions(where: Where, note_id: UUID) -> list[dict]:
    """The whole history, newest first. Empty when there is no such note."""
    with where.db.space(where.tenant_id) as conn:
        return conn.execute(
            "SELECT m.type, m.level, m.owner, m.privacy, m.merged_into, v.version, v.title, "
            "v.text, v.status, v.origin, v.source, v.page, v.true_from, v.true_to, "
            "v.published_on, v.received_at, v.known_from, v.why FROM memory_versions v "
            "JOIN memories m ON m.id = v.memory_id WHERE m.id = %s ORDER BY v.version DESC",
            (note_id,),
        ).fetchall()


def find_id(where: Where, start: str, table: str = "memories") -> UUID:
    """A note (or, with "documents", a source) by the first characters of its id."""
    start = start.strip().lower()
    if len(start) < 6 or not set(start) <= set("0123456789abcdef-"):
        raise Refused("give at least the first 6 characters of the id, as search shows it")
    with where.db.space(where.tenant_id) as conn:
        rows = conn.execute(
            f"SELECT id FROM {table} WHERE starts_with(id::text, %s) LIMIT 2", (start,)
        ).fetchall()
    if len(rows) != 1:
        what = "change" if table == "vault_changes" else "note"
        raise Refused(f"several {what}s start like this" if rows else f"there is no such {what}")
    return rows[0]["id"]


@dataclass(frozen=True)
class Gone:
    notes: list[UUID]
    """The note, its merged repeats and everything that was worked out from it."""
    documents: list[UUID]
    files: list[str]
    runs: int
    kept_files: list[str]
    """Files of yours in the Obsidian folder that hold a part of it and were left alone."""
    lines: list[str]
    """Your own lines from the top of files that went. They wait for your choice."""
    edits: int
    """Changes from Obsidian that waited for your choice and went with the note."""
    copies: list[UUID]
    """Notes that you wrote starting from this one. They stay and can hold the same words."""


_MADE_FROM = """
    WITH RECURSIVE gone (id) AS (
        SELECT id FROM (SELECT id FROM memories WHERE id = ANY(%(notes)s) UNION
            SELECT memory_id FROM memory_origins WHERE from_document = ANY(%(documents)s)) first
        UNION SELECT o.memory_id FROM gone JOIN memory_origins o ON o.from_memory = gone.id
            WHERE %(copies)s OR NOT o.own_words)
    SELECT id FROM gone"""


def with_children(
    conn: psycopg.Connection, notes: Iterable[UUID], documents: Iterable[UUID] = (), *,
    copies: bool = False,
) -> list[UUID]:  # fmt: skip
    """The notes, everything that was worked out from them, and their joined repeats. A repeat
    that says something else than any version of the note is not one of them. `copies` adds the
    notes that you wrote starting from one of these."""
    given = {"notes": list(notes), "documents": list(documents), "copies": copies}
    ids = {r["id"] for r in conn.execute(_MADE_FROM, given)}
    said = defaultdict(set)
    for row in conn.execute(
        "SELECT m.id, m.merged_into, v.text FROM memories m JOIN memory_versions v "
        "ON v.memory_id = m.id WHERE m.id = ANY(%(ids)s) OR m.merged_into = ANY(%(ids)s)",
        {"ids": list(ids)},
    ):
        said[(row["id"], row["merged_into"])].add(same_words(row["text"]))
    kept = {note: words for (note, _), words in said.items()}
    repeats = {
        note for (note, into), words in said.items()
        if into in ids and note not in ids and words <= kept[into]
    }  # fmt: skip
    if not repeats:
        return sorted(ids)
    return with_children(conn, ids | repeats, given["documents"], copies=copies)


def delete(where: Where, notes: Sequence[UUID] = (), documents: Sequence[UUID] = ()) -> Gone:
    """Removes notes or sources from every place: search, vectors, links, notes made from them,
    saved runs, export files and the Obsidian folder. It cannot be undone."""
    from finbuzz.memory import export, sync

    documents = list(documents)
    with where.db.space(where.tenant_id) as conn:
        for note in map(str, notes):
            if (into := str(kept_id(conn, note))) != note:
                raise Refused(
                    f"this note was joined to {into[:8]}, which says the same: delete that one"
                )
        ids = with_children(conn, notes, documents)
        copies = set(with_children(conn, ids, documents, copies=True)) - set(ids)
    # Your own lines are saved before anything goes, in a step of their own.
    lines = sync.save_lines(where, ids)
    with where.db.space(where.tenant_id) as conn:
        texts = _texts(conn, ids, documents)
        whole = [t for t in texts if len(t) >= LEAST_QUOTE]
        # Files first: if one cannot be removed, the note stays and the user is told.
        files, kept_files = sync.forget(conn, ids, whole)
        edits = conn.execute(
            "SELECT count(*) AS n FROM vault_changes WHERE memory_id = ANY(%s) AND kind = 'edited'",
            (ids,),
        ).fetchone()["n"]
        export.forget(where.tenant_id, [*ids, *documents])
        runs = conn.execute(
            "SELECT auth.forget_in_runs(%s, %s, %s) AS n",
            (ids, documents, texts),
        ).fetchone()["n"]
        conn.execute("DELETE FROM memories WHERE id = ANY(%s)", (ids,))
        conn.execute("DELETE FROM documents WHERE id = ANY(%s)", (documents,))
        conn.execute(
            "DELETE FROM entities e WHERE NOT EXISTS "
            "(SELECT 1 FROM mentions WHERE entity_id = e.id) AND NOT EXISTS "
            "(SELECT 1 FROM entity_links WHERE e.id IN (from_id, to_id))"
        )
    return Gone(ids, documents, files, runs, kept_files, lines, edits, sorted(copies))


def _texts(conn: psycopg.Connection, ids: list[UUID], documents: list[UUID]) -> list[str]:
    """Every wording in which a saved run can hold the note, longest first: whole, or one line or
    sentence of it that is long enough to be a quote."""
    rows = conn.execute(
        "SELECT unnest(ARRAY[title, text, why]) AS t FROM memory_versions "
        "WHERE memory_id = ANY(%(ids)s) UNION "
        "SELECT unnest(ARRAY[title, text]) FROM vault_changes "
        "WHERE coalesce(memory_id, copy_of) = ANY(%(ids)s) UNION "
        "SELECT text FROM chunks WHERE document_id = ANY(%(documents)s) UNION "
        "SELECT title FROM documents WHERE id = ANY(%(documents)s)",
        {"ids": ids, "documents": documents},
    ).fetchall()
    found = set()
    whole = {r["t"] for r in rows if r["t"]}
    for text in whole | {q for t in whole for q in _QUOTE.split(t) if len(q) >= LEAST_QUOTE}:
        # As it is, on one line, and inside a text that is itself JSON.
        for form in (text, " ".join(text.split())):
            found |= {form, json.dumps(form)[1:-1], json.dumps(form, ensure_ascii=False)[1:-1]}
    return sorted(found, key=len, reverse=True)

"""Your notes and texts as one JSON file on this computer, as far as they may leave Finbuzz."""

from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from uuid import UUID

import psycopg

from finbuzz.memory import store
from finbuzz.memory.outlet import COPIED, Outlet
from finbuzz.memory.places import places
from finbuzz.memory.records import INDIA, Where

_TABLES = {
    "notes": "SELECT * FROM memories ORDER BY created_at, id",
    "versions": """SELECT memory_id, version, title, text, cue, status, origin, source, ai_process,
        page, confidence, true_from, true_to, published_on, received_at, known_from, why
        FROM memory_versions ORDER BY memory_id, version""",
    "made_from": "SELECT memory_id, from_memory, from_document FROM memory_origins",
    "sources": "SELECT * FROM documents ORDER BY received_at, id",
    "pieces": """SELECT document_id, number, section, page, text FROM chunks
        ORDER BY document_id, number""",
    "names": "SELECT id, kind, name FROM entities ORDER BY name",
    "mentions": "SELECT entity_id, memory_id, document_id FROM mentions",
    "links": "SELECT * FROM entity_links ORDER BY known_from, id",
    "uses": "SELECT run_id, memory_id, document_id, how, helpful, at FROM memory_uses ORDER BY at",
    "corrected_answers": "SELECT * FROM own_cases ORDER BY at",
    "conflicts": "SELECT first_id, second_id, why, status, at FROM memory_conflicts",
}


def _folder(tenant_id: UUID) -> Path:
    return places().exports / str(tenant_id)


def write(where: Where) -> tuple[Path, dict[str, int]]:
    """Returns the file and how many rows of each kind it holds. Vectors are left out: they are
    made from the text and can be made again. So is what may not leave by `outlet`, with everything
    that was made from it: `held_back` counts those notes and texts, `held_wordings` the earlier
    versions of notes that did go."""
    with where.db.space(where.tenant_id) as conn:
        held = {name: conn.execute(sql).fetchall() for name, sql in _TABLES.items()}
        outlet = Outlet.load(conn)
        notes, sources, versions = _held_back(conn, held, outlet)
    for rows in held.values():
        for row in rows:
            row.pop("tenant_id", None)
    kept = _without(held, {*notes, *sources})
    wordings = [v for v in kept["versions"] if (v["memory_id"], v["version"]) not in versions]
    earlier = len(kept["versions"]) - len(wordings)
    kept = _only_named({**kept, "versions": wordings})
    kept["corrected_answers"] = [
        c for c in kept["corrected_answers"]
        if not outlet.why_held(
            title=c["question"], text=f"{c['wrong_answer']}\n{c['right_answer']}",
            kind="reflective", privacy="personal", source={"provider": "you", "dataset": ""},
            yours=True, let_go=False,
        )
    ]  # fmt: skip
    now = datetime.now(INDIA)
    file = _folder(where.tenant_id) / f"memory-{now:%Y-%m-%d-%H%M%S}.json"
    _save(file, {"format": "finbuzz-memory-1", "made_at": now.isoformat(), **kept})
    counts = {name: len(rows) for name, rows in kept.items()}
    return file, {
        **counts, "held_back": len(notes) + len(sources), "held_wordings": earlier
    }  # fmt: skip


def _held_back(
    conn: psycopg.Connection, held: dict[str, list], outlet: Outlet
) -> tuple[set[UUID], set[UUID], set[tuple[UUID, int]]]:
    """Notes, texts and single versions that stay. A note goes when its last version may."""
    of_note = {n["id"]: n for n in held["notes"]}
    versions, last = set(), {}
    for v in held["versions"]:
        note = {**of_note[v["memory_id"]], **v}
        stays = bool(outlet.note(note, v["cue"], v["why"]))
        last[v["memory_id"]] = stays
        if stays:
            versions.add((v["memory_id"], v["version"]))
    pieces = defaultdict(list)
    for p in held["pieces"]:
        pieces[p["document_id"]] += [p["section"], p["text"]]
    sources = {
        s["id"] for s in held["sources"]
        if outlet.why_held(
            title=f"{s['title']} {s['period']} {s['link']}", text="\n".join(pieces[s["id"]]),
            kind=COPIED, privacy=s["privacy"], source=s["source"], yours=False,
            let_go=s["may_leave"],
        )
    }  # fmt: skip
    notes = store.with_children(conn, {i for i, stays in last.items() if stays}, sources)
    return set(notes), sources, versions


def _only_named(whole: dict[str, list]) -> dict[str, list]:
    """Without names and links that no text in the file holds: nobody looked at those."""
    said = "\n".join(
        str(r[c])
        for table, columns in (("versions", ("title", "text")), ("sources", ("title",)),
                               ("pieces", ("text",)))
        for r in whole[table] for c in columns
    ).lower()  # fmt: skip
    gone = [r["id"] for r in whole["names"] if r["name"].lower() not in said]
    kept = _without(whole, gone)
    links = [r for r in kept["links"] if r["relation"].lower() in said]
    return _without({**kept, "links": links}, ())


def _without(whole: dict[str, list], gone: Iterable[UUID]) -> dict[str, list]:
    """Without every row that belongs to one of these, and without names that nothing names now."""
    ids = {str(i) for i in gone}
    kept = {
        name: [r for r in rows if not ids & {str(v) for v in r.values() if _is_id(v)}]
        for name, rows in whole.items()
    }
    tied = {str(v) for t in ("mentions", "links") for r in kept[t] for v in r.values() if _is_id(v)}
    kept["names"] = [r for r in kept["names"] if str(r["id"]) in tied]
    return kept


def _is_id(value: object) -> bool:
    return isinstance(value, UUID) or (isinstance(value, str) and len(value) == 36)


def _save(file: Path, whole: dict) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.parent.chmod(0o700)
    # A temporary file made this way can be read by this account only.
    handle, name = tempfile.mkstemp(dir=file.parent, prefix="writing-")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(whole, out, ensure_ascii=False, indent=1, default=str)
    os.replace(name, file)


def forget(tenant_id: UUID, ids: Iterable[UUID]) -> int:
    """Takes deleted notes out of earlier export files. Returns how many files changed."""
    gone, changed = set(ids), 0
    for file in sorted(_folder(tenant_id).glob("memory-*.json")):
        whole = json.loads(file.read_text(encoding="utf-8"))
        rows = {name: held for name, held in whole.items() if isinstance(held, list)}
        kept = {**whole, **_without(rows, gone)}
        if kept != whole:
            _save(file, kept)
            changed += 1
    return changed

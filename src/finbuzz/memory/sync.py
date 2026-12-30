"""Keeps the notes and the Obsidian folder in step, without ever losing a person's words.

Finbuzz writes its notes into the folder. What you change there comes back as a proposal, and it
becomes a note, as your statement, only when you accept it. A file is rewritten or deleted only
while it is exactly what the last sync saw, and only when nothing in it waits for your choice.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal
from uuid import UUID, uuid5

import psycopg

from finbuzz.core.secrets import redact
from finbuzz.memory import graph, store, vault
from finbuzz.memory.outlet import Outlet, is_never, let_note
from finbuzz.memory.private import why_private
from finbuzz.memory.records import MOST_TEXT, Refused, Where

Choice = Literal["use_mine", "keep_finbuzz", "keep_both"]
LONGEST_TITLE = 200
EMPTY = "its text is empty. To delete the note, remove the file"
KEY = "it seems to hold a key or a password"
LONG = f"a note may have at most {MOST_TEXT:,} characters"
COPY = "it is a copy of a note, with nothing new in it"
TOP = "the lines that Finbuzz writes at its top cannot be changed there"
CHOOSE = "the note became private, but the file holds changes of yours. Choose first"
LEAST_PASTED = 40
"""A text this long, found whole inside another one, was copied from it."""
MOVING = "it changed during the sync, or another file has its name"
_CURRENT = """
    SELECT DISTINCT ON (m.id) m.id, m.type, m.privacy, m.open_version, v.version, v.title, v.text,
           v.status, v.origin, v.source, v.known_from, v.true_from, v.true_to,
           bool_or(v.origin <> 'you') OVER (PARTITION BY m.id) AS by_others
    FROM memories m JOIN memory_versions v ON v.memory_id = m.id
    WHERE m.merged_into IS NULL AND m.type <> 'working' ORDER BY m.id, v.version DESC"""
_WRITTEN = """
    SELECT v.*, v.memory_id AS id, m.type, EXISTS (SELECT 1 FROM memory_versions o
        WHERE o.memory_id = v.memory_id AND o.origin <> 'you') AS by_others
    FROM memory_versions v JOIN memories m ON m.id = v.memory_id
    WHERE v.memory_id = %s AND v.version = %s"""


@dataclass
class Report:
    written: int = 0
    same: int = 0
    held: list[tuple[UUID, str, str]] = field(default_factory=list)
    """Notes that are kept out of the folder: the id, the title and why."""
    skipped: dict[str, str] = field(default_factory=dict)
    """Files that were left alone, and why."""
    taken_back: list[dict] = field(default_factory=list)
    """Proposals that went because you undid the change in the file. This is their last copy."""
    lines_gone: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Lines you had added at the top of a file that had to go, because its note is private. They
    wait for your choice."""

    @property
    def held_back(self) -> int:
        return len(self.held)


@dataclass
class _Folder:
    """The files as they are now, and the notes they belong to."""

    files: dict[str, str]
    unread: dict[str, vault.Unread]
    pages: dict[str, vault.Page]

    @classmethod
    def read(cls) -> _Folder:
        files, unread = vault.read_all()
        return cls(files, unread, {n: vault.read_page(t, n) for n, t in files.items()})

    def find(self, held: dict) -> str | None:
        """You may rename or move a note. The id inside the file says which one it is, and its
        last place counts only for a file without an id."""
        own = [n for n, p in self.pages.items() if p.note_id == held["memory_id"]]
        if held["file"] in own:
            return held["file"]
        if own:
            return next((n for n in own if vault.digest(self.files[n]) == held["hash"]), own[0])
        there = self.pages.get(held["file"])
        return held["file"] if there and there.note_id is None else None

    def hides(self, held: dict) -> bool:
        """A file that cannot be read may be the missing one."""
        ids = {u.note_id for u in self.unread.values()}
        return held["memory_id"] in ids or held["file"] in self.unread


def let_through(where: Where, note_id: UUID, *, go: bool = True) -> None:
    """You looked at this version of the note and it may go to Obsidian and into exports."""
    with where.db.space(where.tenant_id) as conn:
        note = _current(conn, store.kept_id(conn, note_id))
    if note is None:
        raise Refused("there is no such note")
    let_note(where, note, go=go)


def _current(conn: psycopg.Connection, note_id: UUID) -> dict | None:
    return next((n for n in conn.execute(_CURRENT) if n["id"] == note_id), None)


def sync(where: Where) -> Report:
    report = Report()
    folder = _Folder.read()
    report.skipped = {name: unread.why for name, unread in folder.unread.items()}
    with where.db.space(where.tenant_id) as conn:
        notes = {n["id"]: n for n in conn.execute(_CURRENT)}
        known = {k["memory_id"]: k for k in conn.execute("SELECT * FROM vault_files")}
        outlet, lines = Outlet.load(conn), _links(conn, notes.values())
    private = {n["id"]: why for n in notes.values() if (why := outlet.note(n))}
    with where.db.space(where.tenant_id) as conn:
        _adopt(conn, where, folder, notes, known, private, lines)
        places = {i: folder.find(k) for i, k in known.items()}
        for note_id, held in list(known.items()):
            file = places[note_id]
            if note_id not in notes:
                _leave_repeat(conn, held, folder, file)
                del known[note_id]
                places.pop(note_id)
            elif file is None:
                if not folder.hides(held):
                    _missing(conn, where, held, note_id in private)
            else:
                # The file may have been written just before a stop, with links not yet noted down.
                held = {**held, "below": _both(held["below"], lines.get(note_id, []))}
                known[note_id] = _look(conn, where, notes[note_id], held, folder, file, report)
        _new_files(conn, where, folder, known, set(places.values()), report)
        open_changes = conn.execute(
            "SELECT memory_id, kind FROM vault_changes WHERE memory_id IS NOT NULL"
        ).fetchall()
    waiting = {c["memory_id"] for c in open_changes}
    for note in notes.values():
        held, file = known.get(note["id"]), places.get(note["id"])
        if why := private.get(note["id"]):
            report.held.append((note["id"], note["title"], why))
            if held and file:
                _keep_out(where, held, folder, file, note["id"] in waiting, report)
        elif note["id"] in waiting:
            continue
        elif held and held["version"] == note["version"]:
            report.same += 1
        elif held and file is None:
            continue
        elif write(where, note, held, lines.get(note["id"], []), folder.pages.get(file or "")):
            report.written += 1
        else:
            name = file or vault.file_name(note["title"], note["id"])
            report.skipped.setdefault(name, MOVING)
    return report


def _adopt(
    conn: psycopg.Connection, where: Where, folder: _Folder, notes: dict, known: dict,
    private: dict, lines: dict,
) -> None:  # fmt: skip
    """A file was written just before a stop, so only the entry about it is missing."""
    for name, page in folder.pages.items():
        note = notes.get(page.note_id)
        if note and page.note_id not in known and page.note_id not in private:
            known[note["id"]] = _remember(
                conn, where, note["id"], name, "", note["version"], lines.get(note["id"], [])
            )


def _leave_repeat(conn: psycopg.Connection, held: dict, folder: _Folder, file: str | None) -> None:
    """The note was joined to another one. Its file goes, unless you changed it: then it is
    offered like any new file."""
    conn.execute("DELETE FROM vault_files WHERE memory_id = %s", (held["memory_id"],))
    if file and not folder.pages[file].top and not vault.remove({file: held["hash"]}):
        folder.files.pop(file)
        folder.pages.pop(file)


def _missing(conn: psycopg.Connection, where: Where, held: dict, private: bool) -> None:
    if private:
        # It had to go anyway.
        conn.execute("DELETE FROM vault_files WHERE memory_id = %s", (held["memory_id"],))
        return
    empty = vault.Page(held["memory_id"], "", "")
    _propose(conn, where, "removed", held["file"], held["hash"], empty, held["memory_id"],
             held["version"])  # fmt: skip


def _look(
    conn: psycopg.Connection, where: Where, note: dict, held: dict, folder: _Folder, file: str,
    report: Report,
) -> dict:  # fmt: skip
    """Compares the file of a note with what Finbuzz wrote there."""
    note_id, text = note["id"], folder.files[file]
    now = vault.digest(text)
    conn.execute("DELETE FROM vault_changes WHERE memory_id = %s AND kind = 'removed'", (note_id,))
    page = folder.pages[file] = vault.read_page(text, file, held["below"])
    was = conn.execute(_WRITTEN, (note_id, held["version"])).fetchone()
    if now == held["hash"] or _same(page, was) or _same(page, note):
        # At most the lines at the top were changed.
        if now != held["seen"]:
            # What waited was undone by you, not by Finbuzz writing its version again.
            report.taken_back += conn.execute(
                "DELETE FROM vault_changes WHERE memory_id = %s RETURNING *", (note_id,)
            ).fetchall()
        ours = [vault.read_page(vault.page(n, [])).ours for n in (was, note)]
        if now != held["hash"] and page.ours not in ours:
            report.skipped[file] = TOP
        return _remember(conn, where, note_id, file, now, held["version"], held["below"])
    if note["by_others"]:
        page = replace(page, title=vault.as_it_was(page.title),
                       text=vault.as_it_was(page.text))  # fmt: skip
    page = _whole(page)
    if why := _cannot_take(page, text):
        report.skipped[file] = why
    else:
        _propose(conn, where, "edited", file, now, page, note_id, held["version"])
    return _remember(
        conn, where, note_id, file, held["hash"], held["version"], held["below"], seen=now
    )


def _new_files(
    conn: psycopg.Connection, where: Where, folder: _Folder, known: dict, taken: set, report: Report
) -> None:
    ids = {r["id"] for r in conn.execute("SELECT id FROM memories")}
    for name, page in folder.pages.items():
        if name in taken:
            continue
        text, first = folder.files[name], page.note_id if page.note_id in ids else None
        held = known.get(first)
        if held:
            page = vault.read_page(text, name, held["below"])
        page = _whole(page)
        if why := _cannot_take(page, text):
            report.skipped[name] = why
        elif held and _same(page, conn.execute(_WRITTEN, (first, held["version"])).fetchone()):
            report.skipped[name] = COPY
        else:
            _propose(conn, where, "new", name, vault.digest(text), page, None, None, first)


def _both(one: Iterable[str], other: Iterable[str]) -> list[str]:
    return list(dict.fromkeys([*one, *other]))


def _whole(page: vault.Page) -> vault.Page:
    """A title that is too long for a note goes into the text, so that no word of it is lost."""
    if len(page.title) <= LONGEST_TITLE:
        return page
    text = f"{page.title}\n\n{page.text}".strip()
    return replace(page, title=page.title[: LONGEST_TITLE - 1] + "…", text=text)


def _cannot_take(page: vault.Page, text: str) -> str:
    if not page.text:
        return EMPTY
    if len(page.text) > MOST_TEXT:
        return LONG
    return KEY if redact(text) != text else ""


def _same(page: vault.Page, note: dict) -> bool:
    """Compared as written, because a file may differ from the note in harmless ways."""
    written = vault.read_page(vault.page(note, []))
    return (page.title, page.text) == (written.title, written.text)


def _remember(
    conn: psycopg.Connection, where: Where, note_id: UUID, file: str, now: str, version: int,
    below: Iterable[str], seen: str | None = None,
) -> dict:  # fmt: skip
    return conn.execute(
        "INSERT INTO vault_files (tenant_id, memory_id, file, hash, seen, version, below) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, memory_id) DO UPDATE "
        "SET file = excluded.file, hash = excluded.hash, seen = excluded.seen, "
        "version = excluded.version, below = excluded.below, at = now() RETURNING *",
        (where.tenant_id, note_id, file, now, seen or now, version, list(below)),
    ).fetchone()


def _propose(
    conn: psycopg.Connection, where: Where, kind: str, file: str, now: str, page: vault.Page,
    note_id: UUID | None, base: int | None, copy_of: UUID | None = None,
) -> None:  # fmt: skip
    """Each wording is one row until you decide. One that you refused does not come back."""
    conn.execute(
        "INSERT INTO vault_changes (tenant_id, id, kind, memory_id, copy_of, file, hash, title, "
        "text, base_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, id) DO UPDATE SET file = excluded.file",
        (where.tenant_id, uuid5(where.tenant_id, f"{kind}:{note_id}:{now}:{base}"), kind, note_id,
         copy_of, file, now, page.title, page.text, base),
    )  # fmt: skip


def write(
    where: Where, note: dict, held: dict | None, lines: list[str], page: vault.Page | None
) -> bool:
    """`page` is the file as it is now. Your own lines at its top are carried along."""
    text = vault.page(note, lines, page.top if page else ())
    file = held["file"] if held else vault.file_name(note["title"], note["id"])
    if not vault.write(file, text, held["hash"] if held else None):
        return False
    with where.db.space(where.tenant_id) as conn:
        _remember(conn, where, note["id"], file, vault.digest(text), note["version"], lines)
    return True


def _keep_out(
    where: Where, held: dict, folder: _Folder, file: str, waiting: bool, report: Report
) -> None:
    """A note became private: its file goes, unless words of yours in it wait for your choice."""
    if waiting or vault.digest(folder.files[file]) != held["hash"]:
        report.skipped.setdefault(file, CHOOSE)
        return
    if why := _take_out(where, held["memory_id"], file, held["hash"], folder.pages[file]):
        report.skipped[file] = why
    elif top := folder.pages[file].top:
        report.lines_gone[file] = top


def _take_out(where: Where, note_id: UUID, file: str, now: str, page: vault.Page) -> str:
    """Removes a file from the folder, but first saves your own lines at its top, because they are
    nowhere else. Returns why it stayed, or nothing."""
    with where.db.space(where.tenant_id) as conn:
        if not _keep_lines(conn, where, file, now, page):
            return KEY
    if vault.remove({file: now}):
        return MOVING
    with where.db.space(where.tenant_id) as conn:
        conn.execute("DELETE FROM vault_files WHERE memory_id = %s", (note_id,))
    return ""


def _keep_lines(
    conn: psycopg.Connection, where: Where, file: str, now: str, page: vault.Page
) -> bool:
    text = "\n".join(page.top).strip()
    if redact(text) != text:
        return False
    if text:
        title = f"Your lines from the top of {file}"[:LONGEST_TITLE]
        _propose(conn, where, "lines", file, now, vault.Page(None, title, text), None, None)
    return True


def save_lines(where: Where, ids: list[UUID]) -> list[str]:
    """Before a delete: your own lines at the top of the files that will go."""
    folder, found = _Folder.read(), []
    with where.db.space(where.tenant_id) as conn:
        for held in conn.execute("SELECT * FROM vault_files WHERE memory_id = ANY(%s)", (ids,)):
            file = folder.find(held)
            if file and vault.digest(folder.files[file]) == held["hash"]:
                if not _keep_lines(conn, where, file, held["hash"], folder.pages[file]):
                    raise Refused(f"the lines you wrote at the top of {file}: {KEY}. Take it out")
                found += folder.pages[file].top
    return found


def forget(
    conn: psycopg.Connection, ids: list[UUID], texts: Iterable[str]
) -> tuple[list[str], list[str]]:
    """For a delete: removes the files of these notes and exact copies of them. Returns the files
    that went, and the files and waiting changes that stay because they hold words of yours too.
    `save_lines` comes first."""
    folder = _Folder.read()
    known = {
        k["memory_id"]: k
        for k in conn.execute("SELECT * FROM vault_files WHERE memory_id = ANY(%s)", (ids,))
    }
    places = {folder.find(k): k for k in known.values()}
    versions: dict[UUID, list[dict]] = {}
    for row in conn.execute(
        "SELECT v.*, v.memory_id AS id, m.type, true AS by_others FROM memory_versions v "
        "JOIN memories m ON m.id = v.memory_id WHERE v.memory_id = ANY(%s)", (ids,)
    ):  # fmt: skip
        versions.setdefault(row["id"], []).extend([row, {**row, "by_others": False}])
    go, stay = {}, [n for n, u in folder.unread.items() if u.note_id in ids]
    for name, page in folder.pages.items():
        now, held = vault.digest(folder.files[name]), places.get(name)
        below = known[page.note_id]["below"] if page.note_id in known else ()
        same = vault.read_page(folder.files[name], name, below)
        if (held and held["hash"] == now) or (
            page.note_id in versions
            and not page.top
            and any(_same(same, v) for v in versions[page.note_id])
        ):
            go[name] = now
        elif held or page.note_id in versions or any(t in page.text for t in texts):
            stay.append(name)
    stay += vault.remove(go)
    # What you pasted into a file of your own can be proposed again, so the copy here can go.
    for row in conn.execute("SELECT id, file, hash, text FROM vault_changes WHERE kind = 'new'"):
        if any(t in row["text"] for t in texts):
            if any(vault.digest(t) == row["hash"] for t in folder.files.values()):
                conn.execute("DELETE FROM vault_changes WHERE id = %s", (row["id"],))
            elif row["file"] not in stay:
                stay.append(row["file"])
    return [n for n in go if n not in stay], sorted(stay)


def _links(conn: psycopg.Connection, notes: Iterable[dict]) -> dict[UUID, list[str]]:
    """Names as [[links]], for each note. A name that its text does not hold stays out: nobody
    looked at it when the text was let through."""
    said = {n["id"]: f"{n['title']} {n['text']}".lower() for n in notes}
    found: dict[UUID, list[str]] = {}
    for row in conn.execute(
        "SELECT t.memory_id, e.name FROM mentions t JOIN entities e ON e.id = t.entity_id "
        "WHERE t.memory_id IS NOT NULL ORDER BY e.name"
    ):
        if row["name"].lower() in said.get(row["memory_id"], ""):
            found.setdefault(row["memory_id"], []).append(f"- [[{_plain(row['name'])}]]")
    for row in graph.links_of_notes(conn):
        text = said.get(row["memory_id"], "")
        named = row["first"].lower() in text and row["second"].lower() in text
        if not named or why_private(row["relation"]):
            continue
        # Until when it held is one of the note's own dates.
        until = f" (until {row['true_to']})" if row["true_to"] else ""
        ends = f"[[{_plain(row['first'])}]] {_plain(row['relation'])} [[{_plain(row['second'])}]]"
        found.setdefault(row["memory_id"], []).append(f"- {ends}{until}")
    return found


def _plain(name: str) -> str:
    return " ".join(name.translate(str.maketrans("[]|#^\n", "      ")).split())


def waiting(where: Where) -> list[dict]:
    """What waits for your choice. `both` says that Finbuzz's note changed too, `earlier` that the
    file holds a later wording, which waits as well."""
    with where.db.space(where.tenant_id) as conn:
        return conn.execute(
            "SELECT c.*, v.title AS now_title, v.text AS now_text, v.version AS now_version, "
            "v.version > c.base_version AS both, c.kind <> 'removed' AND c.at < max(c.at) "
            "FILTER (WHERE c.kind <> 'removed') OVER (PARTITION BY coalesce(c.memory_id::text, "
            "c.file)) AS earlier FROM vault_changes c LEFT JOIN LATERAL "
            "(SELECT title, text, version FROM memory_versions WHERE memory_id = c.memory_id "
            " ORDER BY version DESC LIMIT 1) v ON true WHERE c.status = 'waiting' "
            "ORDER BY c.at, c.kind = 'removed', c.id"
        ).fetchall()


def decide(where: Where, change_id: UUID, choice: Choice) -> str:
    """Does what you chose. Returns one sentence about it."""
    held = waiting(where)
    change = next((c for c in held if c["id"] == change_id), None)
    if change is None:
        raise Refused("this change was already decided, or the file changed again. Sync first")
    folder = _Folder.read()
    others = [c for c in held if c["memory_id"] == change["memory_id"] and c is not change]
    _check(where, change, others, folder)
    said, note_id = _act(where, change, choice)
    with where.db.space(where.tenant_id) as conn:
        conn.execute("DELETE FROM vault_changes WHERE id = %s", (change_id,))
        if choice == "keep_finbuzz" and change["kind"] == "new":
            # Only the fingerprint stays, so that it is not proposed again. The text is not ours.
            conn.execute(
                "INSERT INTO vault_changes (tenant_id, id, kind, file, hash, status) "
                "VALUES (%s, %s, 'new', %s, %s, 'refused')",
                (where.tenant_id, change_id, change["file"], change["hash"]),
            )
        if choice == "keep_finbuzz" and change["kind"] == "removed":
            conn.execute("DELETE FROM vault_files WHERE memory_id = %s", (change["memory_id"],))
    return said + (_write_again(where, note_id, change, folder) if note_id else "")


def _check(where: Where, change: dict, others: list[dict], folder: _Folder) -> None:
    """The folder may have changed since the sync that made this proposal."""
    if change["kind"] in ("new", "lines"):
        return
    with where.db.space(where.tenant_id) as conn:
        held = conn.execute(
            "SELECT * FROM vault_files WHERE memory_id = %s", (change["memory_id"],)
        ).fetchone()
    file = folder.find(held) if held else None
    if change["kind"] == "removed":
        if others:
            raise Refused("an edit of this note still waits. Decide about the edit first")
        if file or (held and folder.hides(held)):
            raise Refused("a file with this note is in the folder again. Sync first")
    elif file and vault.digest(folder.files[file]) == held["hash"] != held["seen"]:
        raise Refused("you undid this change in the file. Sync first")


def _act(where: Where, change: dict, choice: Choice) -> tuple[str, UUID | None]:
    kind, note_id = change["kind"], change["memory_id"]
    if choice == "keep_finbuzz":
        if kind == "lines":
            return "These lines are dropped.", None
        if kind == "new":
            return "The file stays in your folder and is not a note in Finbuzz.", None
        return "Finbuzz keeps its version and writes it back into the folder.", note_id
    if kind == "removed":
        if choice == "keep_both":
            raise Refused("the file is gone, so there is only one version")
        store.delete(where, [note_id])
        return "The note is deleted everywhere.", None
    if kind in ("new", "lines") or choice == "keep_both":
        type_ = store.versions(where, note_id)[0]["type"] if note_id else "semantic"
        made = store.remember(
            where, type_, change["text"], title=change["title"], origin="you",
            own_words_on=_began_as(where, change), key=f"vault:{change['id']}",
        )  # fmt: skip
        _stays_open(where, made.id)
        return "Your text is saved as a note of its own.", note_id or made.id
    done = store.correct(
        where, note_id, text=change["text"], title=change["title"], why="changed in Obsidian"
    )
    _stays_open(where, done.id)
    return "Your text is now the note. The earlier version is kept in its history.", note_id


def _began_as(where: Where, change: dict) -> list[UUID]:
    """The notes whose text this one holds: the one it was changed from, the one its file was a copy
    of, and any that was pasted. Their rights and privacy go with their words."""
    with where.db.space(where.tenant_id) as conn:
        found = conn.execute(
            "SELECT DISTINCT memory_id FROM memory_versions WHERE memory_id = ANY(%s) "
            "OR length(text) >= %s AND strpos(%s, text) > 0",
            ([i for i in (change["memory_id"], change["copy_of"]) if i], LEAST_PASTED,
             change["text"]),
        ).fetchall()  # fmt: skip
    return [r["memory_id"] for r in found]


def _stays_open(where: Where, note_id: UUID) -> None:
    """You typed these words into the folder yourself, so they may stay there."""
    with where.db.space(where.tenant_id) as conn:
        note = _current(conn, note_id)
    if note and not is_never(note):
        let_note(where, note)


def _write_again(where: Where, note_id: UUID, change: dict, folder: _Folder) -> str:
    """Brings the file in line with the note, if the file still is what you decided about."""
    with where.db.space(where.tenant_id) as conn:
        note, outlet = _current(conn, note_id), Outlet.load(conn)
        lines = _links(conn, [note] if note else []).get(note_id, [])
    now = next((n for n, t in folder.files.items() if vault.digest(t) == change["hash"]), None)
    if note is None or (now is None and change["kind"] != "removed"):
        return ""
    if outlet.note(note):
        page = folder.pages[now] if now else vault.Page(None, "", "")
        if why := _take_out(where, note_id, now or change["file"], change["hash"], page):
            return f" It is private, but its file is still in the folder: {why}."
        return " It is private, so its file was taken out of the folder." + (
            " Your own lines at its top wait for your choice." if page.top else ""
        )
    file = {"file": now, "hash": change["hash"]} if now else None
    write(where, note, file, lines, folder.pages.get(now or ""))
    return ""

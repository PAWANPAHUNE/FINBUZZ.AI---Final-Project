"""Decides what may leave Finbuzz: for the Obsidian folder and for exports, the same way.

By itself only three things may: general rules and preferences, terms explained, and a fact about a
public company that comes with its source. Everything else waits for your word, for one version of
one note or for a whole kind of notes. Holdings, account numbers and keys never leave.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from uuid import UUID

import psycopg

from finbuzz.core.secrets import redact
from finbuzz.memory.harmless import is_harmless
from finbuzz.memory.private import holds_account, speaks_of_you, why_private
from finbuzz.memory.records import Refused, Where

NEVER = "it is marked as holdings, or it holds an account number or a key"
UNSURE = "it is no plain rule, explained term or public fact with a source"
DOUBTFUL = "it may name your own money: {words}"
COPIED = "copied text"
"""The kind of every text that is not a note."""


@dataclass(frozen=True)
class Outlet:
    names: tuple[str, ...]
    """Companies, funds and people that Finbuzz knows."""
    kinds: frozenset[str]
    """What you let through as a whole."""

    @classmethod
    def load(cls, conn: psycopg.Connection) -> Outlet:
        names = conn.execute(
            "SELECT name FROM entities WHERE kind IN ('company', 'fund', 'person')"
        )
        kinds = conn.execute("SELECT kind FROM open_kinds")
        return cls(tuple(r["name"] for r in names), frozenset(r["kind"] for r in kinds))

    def why_held(self, *, title: str, text: str, kind: str, privacy: str, source: Mapping,
                 yours: bool, let_go: bool) -> str:  # fmt: skip
        """Why this stays in Finbuzz, or nothing. `yours` says that you wrote it, `let_go` that you
        looked at exactly this and let it through."""
        from_where = f"{source['provider']} {source['dataset']}"
        whole = f"{title}\n{text}\n{from_where}"
        if privacy == "holdings" or holds_account(whole) or redact(whole) != whole:
            return NEVER
        if let_go or is_harmless(title, text):
            return ""
        if privacy == "public" and source["provider"] != "you" and not yours:
            found = speaks_of_you(whole)
        else:
            found = why_private(f"{title}\n{text}", self.names)
            if not found and kind not in self.kinds:
                return UNSURE
        return DOUBTFUL.format(words=", ".join(f"“{w}”" for w in found)) if found else ""

    def note(self, note: Mapping, *more: str) -> str:
        return self.why_held(
            title=note["title"], text="\n".join(t for t in (note["text"], *more) if t),
            kind=note["type"], privacy=note["privacy"], source=note["source"],
            yours=note["origin"] == "you", let_go=note["open_version"] == note["version"],
        )  # fmt: skip


def is_never(note: Mapping) -> bool:
    return bool(Outlet((), frozenset()).note({**note, "open_version": note["version"]}))


def let_note(where: Where, note: Mapping, *, go: bool = True) -> None:
    """You looked at this version of the note. It may go, or it has to stay after all."""
    if go and is_never(note):
        raise Refused(f"this note never goes to Obsidian: {NEVER}")
    with where.db.space(where.tenant_id) as conn:
        conn.execute(
            "UPDATE memories SET open_version = %s WHERE id = %s",
            (note["version"] if go else None, note["id"]),
        )


def let_text(where: Where, document_id: UUID, *, go: bool = True) -> None:
    """The same for a copied text. It goes into exports only."""
    with where.db.space(where.tenant_id) as conn:
        conn.execute("UPDATE documents SET may_leave = %s WHERE id = %s", (go, document_id))


def let_kinds(where: Where, kinds: Iterable[str], *, go: bool = True) -> None:
    """The same for every note of a kind, now and later. Only what is recognised as private still
    waits for a word of its own, and that misses many wordings."""
    with where.db.space(where.tenant_id) as conn:
        for kind in kinds:
            if go:
                conn.execute(
                    "INSERT INTO open_kinds (tenant_id, kind) VALUES (%s, %s) "
                    "ON CONFLICT DO NOTHING",
                    (where.tenant_id, kind),
                )
            else:
                conn.execute("DELETE FROM open_kinds WHERE kind = %s", (kind,))

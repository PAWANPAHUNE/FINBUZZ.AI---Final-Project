"""All skills one user has: the originals with their overlay for India, and the user's own.

held = library.Library(db, tenant_id)
held.lines()                 # name to one line, only what may be used
held.read("position-sizer")  # the text and its versions
"""

from __future__ import annotations

import difflib
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from finbuzz.core.db import Database
from finbuzz.skills import india
from finbuzz.upstream import source

ORIGINAL = "original@314ee8b3"


class Tampered(RuntimeError):
    """A saved skill is not the one that was released."""


@dataclass(frozen=True)
class Skill:
    name: str
    line: str
    body: str
    version: str
    """For example original@314ee8b3 + india-1a2b3c4d, or 3."""
    origin: str
    overlay: str = ""
    files: Mapping[str, str] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """What an agent reads. The part for India comes first: it overrides the original."""
        if not self.overlay:
            return self.body
        return f"FOR INDIA (this goes before the original)\n{self.overlay}\n\nORIGINAL\n{self.body}"

    def difference(self) -> str:
        """The overlay as a change to the original, line by line."""
        return "\n".join(
            difflib.unified_diff(
                self.body.splitlines(), self.text.splitlines(), "original", "for India",
                lineterm="", n=1,
            )
        )  # fmt: skip


def fingerprint(line: str, body: str, files: Mapping[str, str]) -> str:
    held = json.dumps([line, body, dict(sorted(files.items()))], ensure_ascii=False)
    return hashlib.sha256(held.encode()).hexdigest()


class Library:
    def __init__(self, db: Database, tenant_id: UUID) -> None:
        self._db, self._tenant = db, tenant_id
        with db.space(tenant_id) as conn:
            rows = conn.execute(
                "SELECT s.* FROM skills s JOIN skills_in_use u USING (tenant_id, name, version) "
                "WHERE s.state = 'released' ORDER BY name"
            ).fetchall()
        self._own = {r["name"]: r for r in rows}
        for row in rows:
            if fingerprint(row["line"], row["body"], row["files"]) != row["hash"]:
                raise Tampered(f"the skill {row['name']} is not the one you released")

    def lines(self) -> dict[str, str]:
        """Every skill that may be used. What is in quarantine is not here."""
        own = {n: r["line"] for n, r in self._own.items() if r["origin"] != "overlay"}
        return {n: held["line"] for n, held in source._index().items()} | own

    def about(self, name: str) -> tuple[str, ...]:
        """Longer descriptions, for the search only."""
        if name not in source.names():
            return ()
        return tuple(t for t in (source.skill(name).description, india.purpose(name)) if t)

    def read(self, name: str) -> Skill | None:
        row = self._own.get(name)
        if row and row["origin"] != "overlay":
            return Skill(
                name, row["line"], row["body"], str(row["version"]), row["origin"],
                files=row["files"],
            )  # fmt: skip
        if name not in source.names():
            return None
        built_in = india.overlay(name)
        text = row["body"] if row else built_in.text if built_in else ""
        which = f"yours-{row['version']}" if row else built_in.version if built_in else "none"
        return Skill(
            name, source._index()[name]["line"], source.skill(name).body,
            f"{ORIGINAL} + {which}", "original", overlay=text,
        )  # fmt: skip

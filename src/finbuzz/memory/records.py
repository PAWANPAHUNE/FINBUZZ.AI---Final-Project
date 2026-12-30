"""What a note is, who may see it, and the few helpers every part of memory shares."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.core.db import Database

Type = Literal[
    "working", "episodic", "semantic", "procedural", "user", "reflective", "improvement",
    "temporal",
]  # fmt: skip
Level = Literal["you", "agent", "workflow", "organisation"]
Label = Literal["public", "personal", "holdings"]
Origin = Literal["you", "finbuzz", "model", "outside"]
"""`finbuzz` is for what code has worked out or checked, never for sentences copied from outside."""
EntityKind = Literal["company", "person", "fund", "sector", "event", "thesis", "lesson"]
STATUS: dict[str, str] = {
    "you": "user_stated", "finbuzz": "checked", "model": "model_view", "outside": "model_view",
}  # fmt: skip
LABELS: tuple[Label, ...] = ("public", "personal", "holdings")
INDIA = ZoneInfo("Asia/Kolkata")
MOST_TEXT = 8000
OWN = Rights(store=True, display_owner=True, ai_process=True, derive=True)


class Refused(ValueError):
    """This may not be stored or done. The text is shown to the user."""


class Where(Protocol):
    """Whose memory: a `Run`, a service's `Context`, or a `Space`."""

    db: Database
    tenant_id: UUID


@dataclass(frozen=True)
class Space:
    """For code that is not inside a run."""

    db: Database
    tenant_id: UUID


@dataclass(frozen=True)
class Entity:
    kind: EntityKind
    name: str


@dataclass(frozen=True)
class Link:
    """`first` stands in this relation to `second`: a person is "promoter of" a company."""

    first: Entity
    relation: str
    second: Entity


@dataclass(frozen=True)
class Found:
    """One note or one piece of evidence, with everything needed to judge and cite it."""

    kind: Literal["memory", "evidence"]
    id: UUID
    part: int
    """The version of a note, or the number of a piece."""
    type: str
    title: str
    text: str
    status: str
    origin: Origin
    source: SourceRef
    page: str
    section: str
    privacy: Label
    ai_process: bool
    true_from: date | None
    true_to: date | None
    known_from: date
    confidence: float | None
    why: str = ""
    by: tuple[str, ...] = ()
    """Which searches found it: words, meaning, links."""
    score: float = 0.0
    close: bool = True
    """False when it is only among the nearest there are."""

    def holds_on(self, day: date) -> bool:
        """An end date is the last day on which it was true."""
        return (self.true_from or day) <= day <= (self.true_to or day)

    @property
    def ref(self) -> str:
        return f"{self.kind}:{self.id}:{self.part}"


def run_of(where: Any) -> UUID | None:
    """The run this happens in, so that every note knows which runs held it."""
    held = getattr(where, "run", where)
    return held.id if hasattr(held, "row") else None


def today() -> date:
    return datetime.now(INDIA).date()


def tokens(text: str) -> int:
    """A careful guess. Indian scripts need far more tokens for each letter than English."""
    plain = sum(c.isascii() for c in text)
    return int(plain / 3.5 + (len(text) - plain) / 1.5) + 1


def strictest_label(labels: Iterable[Label]) -> Label:
    return max(labels, key=LABELS.index)


def yours(what: str = "your note") -> SourceRef:
    return SourceRef(
        provider="you", dataset=what, retrieved_at=datetime.now(UTC), licence_id="own", rights=OWN
    )


def same_words(text: str) -> str:
    """Two notes are the same only when this is: spaces and the last full stop do not count.
    A sign, a letter in another size or a single mark can turn a sentence round, so they do."""
    return " ".join(unicodedata.normalize("NFC", text).split()).rstrip(" .।")

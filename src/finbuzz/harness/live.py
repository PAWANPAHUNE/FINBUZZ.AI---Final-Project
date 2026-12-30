"""Tells an open page that a run went on. The database carries the word; nothing is stored here."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import psycopg

from finbuzz.core.db import Database, storable
from finbuzz.core.secrets import redact

STEPS, TEXT = "run_steps", "run_text"
MOST_BYTES = 4000
"""PostgreSQL carries less than 8,000 bytes in one message."""


def step(conn: psycopg.Connection, run_id: UUID) -> None:
    """In the transaction that saves the step, so nobody hears of a step that is not there."""
    conn.execute("SELECT pg_notify(%s, %s)", (STEPS, str(run_id)))


def say(db: Database, run_id: UUID, text: str) -> None:
    """The next words of a model, as they come. They are not checked and not kept: only the page of
    a founder shows them, marked as such, until the saved step takes their place."""
    with db.shared() as conn:
        # Numbered, because PostgreSQL drops the second of two equal messages of one transaction.
        for number, piece in enumerate(_pieces(redact(str(storable(text))))):
            conn.execute("SELECT pg_notify(%s, %s)", (TEXT, f"{run_id} {number} {piece}"))


def heard(message: str) -> tuple[str, str]:
    """The run and the words of one message of either kind."""
    run_id, _, rest = message.partition(" ")
    return run_id, rest.partition(" ")[2]


def _pieces(text: str) -> Iterator[str]:
    """No sign is cut in two."""
    held = text.encode()
    while held:
        piece = held[:MOST_BYTES].decode(errors="ignore")
        yield piece
        held = held[len(piece.encode()) :]

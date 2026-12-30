"""Apply migrations/*.sql in order, each once, each all or nothing."""

from __future__ import annotations

import hashlib
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[3] / "migrations"
_LOCK = 7_310_441


class MigrationChanged(RuntimeError):
    """A migration that already ran was edited or removed. Add a new file instead."""


def migrate(url: str, folder: Path = MIGRATIONS) -> list[str]:
    """Returns the names applied now."""
    applied = []
    with psycopg.connect(url) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, sha256 text NOT NULL, at timestamptz NOT NULL DEFAULT now())"
        )
        conn.commit()
        done = dict(conn.execute("SELECT name, sha256 FROM schema_migrations").fetchall())
        files = sorted(folder.glob("*.sql"))
        if gone := done.keys() - {f.name for f in files} or (not files and {"every file"}):
            raise MigrationChanged(f"missing from {folder}: {', '.join(sorted(gone))}")
        for file in files:
            text = file.read_text(encoding="utf-8")
            digest = hashlib.sha256(text.encode()).hexdigest()
            if done.get(file.name, digest) != digest:
                raise MigrationChanged(f"{file.name} was edited after it ran")
            if file.name in done:
                continue
            conn.execute(text)
            conn.execute(
                "INSERT INTO schema_migrations (name, sha256) VALUES (%s, %s)", (file.name, digest)
            )
            conn.commit()
            applied.append(file.name)
    return applied

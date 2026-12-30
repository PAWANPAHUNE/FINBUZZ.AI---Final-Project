"""Make or update the database. Safe to run again."""

from __future__ import annotations

import psycopg
from psycopg import sql

from finbuzz.core.cluster import APP, FETCHER, WORKER
from finbuzz.core.config import Settings
from finbuzz.core.migrate import migrate


def _make_database(admin: psycopg.Connection, name: str, owner: str | None = None) -> None:
    if admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
        return
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    if owner:
        admin.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(name), sql.Identifier(owner)
            )
        )


def _need_vectors(admin: psycopg.Connection) -> None:
    held = admin.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone()
    if held is None:
        raise RuntimeError(
            "memory needs the pgvector extension for PostgreSQL 17; docs/setup.md says how"
        )


def prepare(settings: Settings) -> list[str]:
    """Starts the server if needed. Returns the names of the migrations applied now."""
    cluster = settings.cluster
    cluster.start()
    cluster.add_passwords()
    with psycopg.connect(cluster.url("finbuzz_owner", "postgres"), autocommit=True) as admin:
        _need_vectors(admin)
        _make_database(admin, settings.finbuzz_database)
        applied = migrate(settings.owner_url)
        for role in (APP, WORKER, FETCHER):
            admin.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(cluster.passwords[role])
                )
            )
        _make_database(admin, f"{settings.finbuzz_database}_jobs", owner=WORKER)
    return applied

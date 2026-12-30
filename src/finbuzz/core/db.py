"""Database access as the limited app user. Tenant data is reachable only through `space`."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

POOL_SIZE = 16
OPEN_TIMEOUT_SECONDS = 20  # A busy Mac may need more than 5 to answer the first call.


class UnsafeRole(RuntimeError):
    """The app is connected as a user that row-level security does not bind."""


class Database:
    def __init__(self, url: str) -> None:
        self._pool = ConnectionPool(
            url, min_size=1, max_size=POOL_SIZE, open=False, kwargs={"row_factory": dict_row}
        )
        self._tables: dict[str, frozenset[int]] = {}

    def open(self) -> None:
        self._pool.open(wait=True, timeout=OPEN_TIMEOUT_SECONDS)
        with self._pool.connection() as conn:
            role = conn.execute(
                "SELECT rolsuper OR rolbypassrls AS unsafe "
                "FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
        if role["unsafe"]:
            self.close()
            raise UnsafeRole("the app must not run as a database superuser")

    def close(self) -> None:
        self._pool.close()

    @contextmanager
    def shared(self) -> Iterator[psycopg.Connection]:
        """No user's space: sign-in functions only."""
        with self._pool.connection() as conn:
            yield conn

    @contextmanager
    def space(self, tenant_id: UUID) -> Iterator[psycopg.Connection]:
        """One transaction that can see and change only this tenant's rows."""
        with self._pool.connection() as conn, conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
            yield conn

    def tables_with(self, conn: psycopg.Connection, trigger: str) -> frozenset[int]:
        """Ids of the tables that have this trigger. Only a migration changes them. It asks on the
        connection of the caller: with a second one, callers at the same moment could take all of
        the pool and wait for each other."""
        if trigger not in self._tables:
            rows = conn.execute(
                "SELECT tgrelid::bigint AS id FROM pg_trigger WHERE tgname = %s", (trigger,)
            ).fetchall()
            self._tables[trigger] = frozenset(r["id"] for r in rows)
        return self._tables[trigger]


def storable(value: object) -> object:
    """Without the characters that a database text cannot hold."""
    if isinstance(value, str):
        return value.replace("\0", "").encode("utf-8", "replace").decode()
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    return [storable(v) for v in value] if isinstance(value, (list, tuple)) else value

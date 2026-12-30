"""The rule of a source travels with what was read from it, also through your own tables.

A file marked "stays on this computer" is taken into the journal, and weeks later a question lists
the journal: its rows must still be closed to every model. So each row keeps the sources it was made
from (`made_from`, written by a trigger), and whoever reads the row through `Context.space` gets
them back as sources of the run. What may reach a model is then decided where it always is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import Database
from finbuzz.files import store

COLUMN, TRIGGER = "made_from", "keep_made_from"
_SAYS_NOTHING = frozenset({"id", "key", "thesis_id", "trip_id", "day", "version"})
"""Columns that may be read without their sources."""


def worth_keeping(ref: SourceRef) -> bool:
    """Closed to models now, or a file, whose owner may close it later."""
    return not ref.rights.ai_process or store.is_file(ref)


def saved(sources: Iterable[SourceRef]) -> list[dict]:
    """In the form that is kept with a row, or inside one of its JSON values under `made_from`.

    What counts is the rule and not each fetch: prices read every evening for a year are one source,
    with the time of the newest. Otherwise every row would name all evenings before it."""
    kept: dict[tuple, SourceRef] = {}
    for one in sources:
        if not worth_keeping(one):
            continue
        key = (one.provider, one.dataset, one.licence_id, one.rights)
        if key not in kept or kept[key].retrieved_at < one.retrieved_at:
            kept[key] = one.model_copy(update={"hash": ""})
    return [s.model_dump(mode="json") for s in kept.values()]


@contextmanager
def follow(
    db: Database, conn: psycopg.Connection, hear: Callable[[SourceRef], object],
    made_from: Iterable[SourceRef],
) -> Iterator[None]:  # fmt: skip
    """`hear` gets the sources of every row read. Rows written now keep `made_from`."""
    tables, usual = db.tables_with(conn, TRIGGER), conn.row_factory
    if kept := saved(made_from):
        _name(conn, kept)
    conn.row_factory = lambda cursor: _reader(cursor, tables, hear)
    try:
        yield
    finally:
        conn.row_factory = usual


def add(conn: psycopg.Connection, rows: Iterable[dict]) -> None:
    """What is written from now on in this transaction also rests on these rows."""
    if more := [s for row in rows for s in row[COLUMN]]:
        [held] = conn.execute("SELECT made_from_now() AS held").fetchone().values()
        _name(conn, saved(map(SourceRef.model_validate, [*held, *more])))


def now(conn: psycopg.Connection, sources: Iterable[SourceRef]) -> list[SourceRef]:
    """The same sources with the rule that each file has now."""
    asked = Jsonb([s.model_dump(mode="json") for s in sources])
    [held] = conn.execute("SELECT rule_now(%s::jsonb) AS held", (asked,)).fetchone().values()
    return [SourceRef.model_validate(s) for s in held]


def _name(conn: psycopg.Connection, kept: list[dict]) -> None:
    # Whoever closes a file waits until this is finished, and then closes these rows as well.
    conn.execute("SELECT pg_advisory_xact_lock_shared(rule_of_files())")
    conn.execute(
        "SELECT set_config('app.made_from', rule_now(%s::jsonb)::text, true)", (Jsonb(kept),)
    )


def _reader(
    cursor: psycopg.Cursor, tables: frozenset[int], hear: Callable[[SourceRef], object]
) -> Callable[[Any], dict]:
    _with_sources(cursor, tables)
    make = dict_row(cursor)

    def read(values: Any) -> dict:
        row = make(values)
        for name, value in row.items():
            found = value.get(COLUMN) if isinstance(value, dict) else (
                value if name.startswith(COLUMN) else None
            )  # fmt: skip
            for one in found or ():
                hear(SourceRef.model_validate(one))
        return row

    return read


def _with_sources(cursor: psycopg.Cursor, tables: frozenset[int]) -> None:
    """A query that takes values of a table and leaves their sources behind is a fault."""
    if (result := cursor.pgresult) is None:
        return
    columns = [(result.ftable(n), (result.fname(n) or b"").decode()) for n in range(result.nfields)]
    told = {table for table, name in columns if name.startswith(COLUMN)}
    lost = {n for table, n in columns if table in tables - told and n not in _SAYS_NOTHING}
    if lost:
        raise RuntimeError(f"{', '.join(sorted(lost))} were read without {COLUMN}")

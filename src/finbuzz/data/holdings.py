"""What the market tables hold: which data, from whom, for which days, and when it came."""

from __future__ import annotations

from datetime import date, datetime
from typing import NamedTuple

import psycopg


class Held(NamedTuple):
    what: str
    source: str
    names: int
    """How many shares, series or lists."""
    rows: int
    first: date | None
    last: date | None
    received: datetime | None
    """When the newest row came."""


# Table, condition, the column that names a thing, the column with its day, and where another
# column says how far the row reaches, that one.
_KINDS = {
    "Prices": ("prices", "replaced_at IS NULL", "market || symbol", "day"),
    "Splits and dividends": ("actions", "replaced_at IS NULL", "market || symbol", "ex_day"),
    "Futures and options": ("contracts", "true", "symbol", "day"),
    "Index members": ("members", "true", "index_name", "since",
                      "coalesce(until, known_to)"),
    "Fund flows": ("figures", "subject LIKE ANY(ARRAY['in.fii%%', 'in.dii%%', 'in.fpi%%'])",
                   "subject", "period_end"),
    "Company figures": ("figures", "market <> ''", "market || subject", "period_end"),
    "Economic series": ("figures", "market = '' AND NOT "
                        "subject LIKE ANY(ARRAY['in.fii%%', 'in.dii%%', 'in.fpi%%'])",
                        "subject", "period_end"),
    "Headlines": ("news", "true", "id", "published_at::date"),
    "Company dates": ("events", "true", "market || symbol", "day"),
}  # fmt: skip
ABOUT = {
    "prices": "symbol = %(name)s", "actions": "symbol = %(name)s", "contracts": "symbol = %(name)s",
    "members": "index_name = %(name)s OR symbol = %(name)s", "figures": "subject = %(name)s",
    "news": "%(name)s = ANY(symbols)", "events": "symbol = %(name)s",
}  # fmt: skip


def held(conn: psycopg.Connection, name: str | None = None) -> list[Held]:
    """All of it, or only what is about one share, fund, index or series."""
    found = []
    for what, (table, where, names, day, *reach) in _KINDS.items():
        about = f"AND ({ABOUT[table]})" if name else ""
        rows = conn.execute(
            f"SELECT source, count(DISTINCT {names}) AS names, count(*) AS rows, "
            f"min({day}) AS first, max({reach[0] if reach else day}) AS last, "
            "max(received_at) AS received "
            f"FROM market.{table} WHERE ({where}) {about} GROUP BY source ORDER BY source",
            {"name": name},
        )
        found += [Held(what=what, **r) for r in rows]
    return found + _old_days(conn, name)


def _old_days(conn: psycopg.Connection, name: str | None) -> list[Held]:
    """The archive of old days has millions of rows, so it is counted by its files and shares."""
    rows = conn.execute(
        "SELECT 1 AS names, count(*) AS rows, min(o.day) AS first, max(o.day) AS last, "
        "(SELECT max(at) FROM market.old_files WHERE status = 'read') AS received "
        "FROM market.papers p JOIN market.old_prices o ON o.paper = p.id WHERE p.symbol = %(name)s"
        if name else
        "SELECT (SELECT count(DISTINCT symbol) FROM market.papers) AS names, sum(rows)::bigint "
        "AS rows, min(day) AS first, max(day) AS last, max(at) AS received "
        "FROM market.old_files WHERE (what, status) = ('prices', 'read')",
        {"name": name},
    )  # fmt: skip
    return [Held("Prices of old days", "nse_files", **r) for r in rows if r["rows"]]


def files(conn: psycopg.Connection, since: datetime | None = None) -> list[dict]:
    """The files that were read or refused, newest first."""
    return conn.execute(
        "SELECT name, kind, status, reason, first_day, last_day, rows, at FROM market.files "
        "WHERE %s::timestamptz IS NULL OR at >= %s ORDER BY at DESC, name LIMIT 500",
        (since, since),
    ).fetchall()


def daily_runs(conn: psycopg.Connection) -> list[dict]:
    return conn.execute("SELECT day, at, asked FROM market.daily ORDER BY day DESC").fetchall()


def answered(conn: psycopg.Connection, since: datetime) -> set[str]:
    """Datasets that a source answered lately, also when it had nothing new."""
    rows = conn.execute("SELECT dataset FROM market.answered(%s) AS dataset", (since,))
    return {r["dataset"] for r in rows}

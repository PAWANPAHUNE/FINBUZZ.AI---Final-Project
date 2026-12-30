"""A stand-in for an outside service (broker, notifier, data vendor) that the job calls."""

import os
import sqlite3
import time

DB = os.environ.get("E2_EFFECTS_DB", "effects.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=10, isolation_level=None)
    conn.execute("CREATE TABLE IF NOT EXISTS attempts (key TEXT, at REAL)")
    conn.execute("CREATE TABLE IF NOT EXISTS effects (key TEXT PRIMARY KEY, at REAL)")
    return conn


def apply(key: str, fail_times: int = 0) -> str:
    """Record an attempt, fail the first `fail_times` calls, then apply once per key."""
    with _connect() as conn:
        conn.execute("INSERT INTO attempts VALUES (?, ?)", (key, time.time()))
        if count("attempts", key) <= fail_times:
            raise ConnectionError(f"provider unavailable for {key}")
        conn.execute("INSERT OR IGNORE INTO effects VALUES (?, ?)", (key, time.time()))
    return key


def count(table: str, key: str) -> int:
    if table not in ("attempts", "effects"):
        raise ValueError(table)
    with _connect() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE key = ?", (key,)).fetchone()[0]

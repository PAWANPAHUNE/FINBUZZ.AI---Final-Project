"""Saved strategies, every try of one, and the period that is held back.

Every function takes an open connection in the person's own space. Each may run twice for the same
step and changes nothing the second time.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.data.registry import sources
from finbuzz.quant.spec import Strategy, digest_of, plain
from finbuzz.quant.spec import build as build_strategy
from finbuzz.services import kit
from finbuzz.services.kit import CannotDo, Context

MadeBy = Literal["you", "designer", "import", "pivot", "tune"]
Kind = Literal["test", "walk", "tune", "contest", "holdout", "forward", "study"]
HELD_BACK = 0.2
"""The last part of the first period that was asked for."""
LEAST_DAYS = 50
"""A shorter period leaves too few days to hold back."""
SHARPE = "sharpe_day"
"""The key of `summary` with the Sharpe ratio of one day, not of a year: mean / spread of the daily
returns. None when it cannot be worked out. finance.stats.deflated_sharpe needs its spread."""
OURS = ("own", "finbuzz-notes")
"""What you typed, and the rule book and calendar of Finbuzz: no prices, so nobody's leave."""
USES = {"derive": "to test rules with it", "paper_trading": "for practice trades"}


def _wait_in_line(conn: psycopg.Connection) -> None:
    """Two programs that save at once go one after the other until the end of their transaction,
    so "newest" and "first" are clear. One line for everything here: with two of them each program
    could wait for the other. Keep these transactions short."""
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('quant:' || current_tenant()::text, 0))"
    )


# Strategies


def save_version(
    conn: psycopg.Connection, name: str, strategy: Strategy, made_by: MadeBy,
    parent_id: UUID | None = None, note: str = "",
) -> dict:  # fmt: skip
    """The saved version, with the `name` of its strategy. The same rules under the same name are
    the same version. A name that was dropped comes back with all its versions."""
    if not (name := name.strip()) or len(name) > 120:
        raise CannotDo("give the strategy a name of at most 120 characters")
    _wait_in_line(conn)
    held = (
        _named(conn, name)
        or conn.execute(
            "INSERT INTO strategies (tenant_id, name) VALUES (current_tenant(), %s) RETURNING *",
            (name,),
        ).fetchone()
    )
    if held["is_gone"]:
        conn.execute("UPDATE strategies SET is_gone = false WHERE id = %s", (held["id"],))
    spec = plain(strategy)
    row = conn.execute(
        "SELECT * FROM strategy_versions WHERE strategy_id = %s AND digest = %s",
        (held["id"], digest_of(spec)),
    ).fetchone() or conn.execute(
        "INSERT INTO strategy_versions (tenant_id, strategy_id, version, spec, digest, made_by, "
        "parent_id, note) SELECT current_tenant(), %(id)s, COALESCE(max(version), 0) + 1, "
        "%(spec)s, %(digest)s, %(made_by)s, %(parent)s, %(note)s FROM strategy_versions "
        "WHERE strategy_id = %(id)s RETURNING *",
        {"id": held["id"], "spec": Jsonb(spec), "digest": digest_of(spec), "made_by": made_by,
         "parent": parent_id, "note": note},
    ).fetchone()  # fmt: skip
    return {**row, "name": held["name"]}


def _named(conn: psycopg.Connection, name: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM strategies WHERE lower(name) = lower(%s)", (name.strip(),)
    ).fetchone()


def read_version(conn: psycopg.Connection, version_id: UUID) -> tuple[dict, Strategy]:
    row = conn.execute(
        "SELECT v.*, s.name, s.made_from AS made_from_name FROM strategy_versions v "
        "JOIN strategies s ON s.id = v.strategy_id "
        "WHERE v.id = %s",
        (version_id,),
    ).fetchone()
    if row is None:
        raise CannotDo("there is no such version of a strategy", "not_found", "missing")
    if digest_of(row["spec"]) != row["digest"]:
        raise RuntimeError(f"version {version_id} is not what was saved")
    return row, build_strategy(row["spec"])


def versions(conn: psycopg.Connection, name: str) -> list[dict]:
    """Oldest first, also of a strategy that was dropped. An unknown name is refused."""
    if (held := _named(conn, name)) is None:
        raise CannotDo(f"you have no strategy called {name[:120]}", "not_found", "missing")
    rows = conn.execute(
        "SELECT * FROM strategy_versions WHERE strategy_id = %s ORDER BY version", (held["id"],)
    )
    return [{**row, "name": held["name"]} for row in rows]


def names(conn: psycopg.Connection) -> list[dict]:
    """The strategies that were not dropped, each with its newest version, newest first."""
    return conn.execute(
        "SELECT s.id, s.name, v.id AS version_id, v.version, v.made_by, v.at, "
        "v.spec ->> 'title' AS title, v.spec ->> 'market' AS market, v.made_from, "
        "s.made_from AS made_from_name FROM strategies s "
        "JOIN LATERAL (SELECT * FROM strategy_versions WHERE strategy_id = s.id "
        "ORDER BY version DESC LIMIT 1) v ON true WHERE NOT s.is_gone ORDER BY v.at DESC, s.name"
    ).fetchall()


def drop(conn: psycopg.Connection, name: str) -> dict:
    """Takes it off the list. Its versions and its tries stay and still count."""
    if (held := _named(conn, name)) is None:
        raise CannotDo(f"you have no strategy called {name[:120]}", "not_found", "missing")
    return conn.execute(
        "UPDATE strategies SET is_gone = true WHERE id = %s RETURNING *", (held["id"],)
    ).fetchone()


# Tries


def count_try(
    conn: psycopg.Connection, key: str, version_id: UUID | None, kind: Kind,
    params: Mapping[str, Any], start: date, end: date, summary: Mapping[str, Any],
    returns_file: str | None, run_id: UUID | None, family: str | None = None,
) -> dict:  # fmt: skip
    """Records one evaluation. Every one counts, also a bad one and one that was stopped.

    `start` and `end` are the days whose results were seen, so a period that was held back is not
    in them. `summary` must hold SHARPE, except in a study. Without a `family` a try belongs to
    the `id` in its strategy file, and a study to "study".
    """
    summary = kit.plain(dict(summary))
    if kind != "study" and SHARPE not in summary:
        raise ValueError(f"the summary of a try needs {SHARPE}, or None there if it is not known")
    if (ratio := summary.get(SHARPE)) is not None and not isinstance(ratio, (int, float)):
        raise ValueError(f"{SHARPE} is a number or None")
    if family is None:
        family = "study"
        if version_id is not None:
            family = read_version(conn, version_id)[0]["spec"]["id"]
    _wait_in_line(conn)
    row = conn.execute(
        "INSERT INTO quant_tries (tenant_id, key, version_id, family, kind, params, start_day, "
        "end_day, summary, returns_file, run_id) VALUES "
        "(current_tenant(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, key) DO NOTHING RETURNING *",
        (key, version_id, family, kind, Jsonb(kit.plain(dict(params))), start, end,
         Jsonb(summary), returns_file, run_id),
    ).fetchone()  # fmt: skip
    return row or conn.execute("SELECT * FROM quant_tries WHERE key = %s", (key,)).fetchone()


def tries(conn: psycopg.Connection, family: str | None = None) -> int:
    """How often anything was tried: in the whole space, or in one family."""
    return conn.execute(
        "SELECT count(*) AS n FROM quant_tries WHERE %(f)s::text IS NULL OR family = %(f)s",
        {"f": family},
    ).fetchone()["n"]


def spread_of_tries(conn: psycopg.Connection, family: str | None = None) -> float:
    """The standard deviation of the daily Sharpe ratios of all tries that have one. ValueError when
    fewer than two do: then nobody can say how much of a result is luck."""
    row = conn.execute(
        "SELECT count(*) AS n, stddev_samp((summary ->> %(key)s)::float8) AS spread "
        "FROM quant_tries WHERE summary ->> %(key)s IS NOT NULL "
        "AND (%(f)s::text IS NULL OR family = %(f)s)",
        {"key": SHARPE, "f": family},
    ).fetchone()
    if row["n"] < 2:
        raise ValueError("the spread needs at least two tries whose Sharpe ratio is known")
    return float(row["spread"])


# The period that is held back


def holdout(conn: psycopg.Connection, strategy_id: UUID, days: Sequence[date]) -> tuple[date, date]:
    """The first and the last day that no test of this strategy may use.

    `days` are the trading days of the period that is asked for. The first time, their last fifth
    is held back. After that the answer never changes, whatever the period is.
    """
    _wait_in_line(conn)
    query = "SELECT start_day, end_day FROM quant_holdouts WHERE strategy_id = %s"
    row = conn.execute(query, (strategy_id,)).fetchone()
    if row is None:
        held = sorted(set(days))
        if len(held) < LEAST_DAYS:
            raise CannotDo(
                f"a test needs at least {LEAST_DAYS} trading days, because the last fifth is held "
                f"back to check the strategy on days it never saw; these are {len(held)}",
                "too_short",
            )
        first = held[-math.ceil(len(held) * HELD_BACK)]
        conn.execute(
            "INSERT INTO quant_holdouts (strategy_id, tenant_id, start_day, end_day) "
            "VALUES (%s, current_tenant(), %s, %s)",
            (strategy_id, first, held[-1]),
        )
        return first, held[-1]
    return row["start_day"], row["end_day"]


def look_at_holdout(
    conn: psycopg.Connection, strategy_id: UUID, version_id: UUID, try_id: int
) -> bool:
    """Records that this try used the held-back days. True only for the first look ever.

    The first look is the earliest try over any of these days, among all that belong together: the
    tries of this strategy, those of its family (the `id` in the file), and those of the same rules
    under another name, title and `id`. Asked again for the same try, it says the same.
    """
    _wait_in_line(conn)
    mine = conn.execute(
        "SELECT t.id, t.family, v.strategy_id, v.spec - 'id' - 'title' AS rules, h.start_day, "
        "h.end_day, t.made_from, v.made_from AS made_from_rules FROM quant_tries t "
        "JOIN strategy_versions v ON v.id = t.version_id "
        "JOIN quant_holdouts h ON h.strategy_id = v.strategy_id WHERE t.id = %s AND v.id = %s "
        "AND v.strategy_id = %s AND t.start_day <= h.end_day AND t.end_day >= h.start_day",
        (try_id, version_id, strategy_id),
    ).fetchone()
    if mine is None:
        raise ValueError("this is no try of this version over its held-back days")
    conn.execute(
        "INSERT INTO quant_holdout_looks (tenant_id, strategy_id, version_id, try_id) "
        "VALUES (current_tenant(), %s, %s, %s) ON CONFLICT (tenant_id, try_id) DO NOTHING",
        (strategy_id, version_id, try_id),
    )
    before = conn.execute(
        "SELECT 1 FROM quant_tries t LEFT JOIN strategy_versions v ON v.id = t.version_id "
        "WHERE t.id < %(id)s AND t.start_day <= %(end_day)s AND t.end_day >= %(start_day)s "
        "AND (t.family = %(family)s OR v.strategy_id = %(strategy_id)s "
        "OR v.spec - 'id' - 'title' = %(rules)s) LIMIT 1",
        {**mine, "rules": Jsonb(mine["rules"])},
    ).fetchone()
    return before is None


# Rights


def allowed(ctx: Context, use: Literal["derive", "paper_trading"]) -> None:
    """Refuses when a source that this run has read does not allow the use. Call it after the
    reading: before it there is nothing to check, and that is an error, not a yes."""
    if use not in USES:
        raise ValueError(f"{use} is not checked here")
    read = [s for s in ctx.sources.values() if s.licence_id not in OURS]
    if not read:
        raise RuntimeError("no source was read yet, so its rights cannot be checked")
    barred = {s.provider for s in read if not getattr(s.rights, use)}
    if barred:
        known = sources()
        titles = sorted(known[n].title if n in known else n for n in barred)
        raise CannotDo(
            f"the terms of {', '.join(titles)} do not allow using its data {USES[use]}",
            f"right_missing:{use}", "not_entitled",
        )  # fmt: skip

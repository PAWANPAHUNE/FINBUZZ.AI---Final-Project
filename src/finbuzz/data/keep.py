"""Writes what was found into the market tables. A changed value never replaces the old one."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date

import psycopg

from finbuzz.core.db import storable
from finbuzz.data.found import Found, Problem

# Smaller differences are rounding, not corrections.
SAME = 1e-4
SAME_VOLUME = 1e-2
FEWEST = 1000
"""Shares in a day's file. 1 January 2016 has 1,528; a file with far fewer was cut off."""


def keep(conn: psycopg.Connection, source: str, found: Found) -> int:
    """All or nothing. Returns how many rows the source gave."""
    parts: list[tuple[list, Callable[[psycopg.Connection, str, list], None]]] = [
        (found.instruments, _instruments), (found.prices, _prices), (found.actions, _actions),
        (found.figures, _figures), (found.members, _members), (found.renames, _renames),
        (found.news, _news), (found.events, _events), (found.contracts, _contracts),
        (found.days, _days), (found.papers, _papers), (found.slots, _slots),
    ]  # fmt: skip
    with conn.transaction():
        for rows, write in parts:
            if rows:
                write(conn, source, rows)
    return found.rows


def _many(conn: psycopg.Connection, statement: str, rows: Iterable[tuple]) -> None:
    with conn.cursor() as cursor:
        cursor.executemany(statement, [storable(r) for r in rows])


def _prices(conn: psycopg.Connection, source: str, rows: list) -> None:
    conn.execute(
        "CREATE TEMP TABLE new_prices (LIKE market.prices INCLUDING DEFAULTS) ON COMMIT DROP"
    )
    with (
        conn.cursor() as cursor,
        cursor.copy(
            "COPY new_prices (source, market, symbol, day, open, high, low, close, volume) "
            "FROM STDIN"
        ) as copy,
    ):
        for r in rows:
            b = r.bar
            copy.write_row(storable(
                (source, r.market, r.symbol, b.day, b.open, b.high, b.low, b.close, b.volume)
            ))  # fmt: skip
    conn.execute(
        "UPDATE market.prices p SET replaced_at = now() FROM new_prices n "
        "WHERE (p.source, p.market, p.symbol, p.day) = (n.source, n.market, n.symbol, n.day) "
        "AND p.replaced_at IS NULL AND (abs(p.close - n.close) > %(same)s * abs(p.close) "
        "OR abs(p.open - n.open) > %(same)s * abs(p.open) "
        "OR abs(p.high - n.high) > %(same)s * abs(p.high) "
        "OR abs(p.low - n.low) > %(same)s * abs(p.low) "
        "OR abs(p.volume - n.volume) > %(volume)s * abs(p.volume))",
        {"same": SAME, "volume": SAME_VOLUME},
    )
    conn.execute(
        "INSERT INTO market.prices (source, market, symbol, day, open, high, low, close, volume) "
        "SELECT DISTINCT ON (market, symbol, day) source, market, symbol, day, open, high, low, "
        "close, volume FROM new_prices n WHERE NOT EXISTS (SELECT FROM market.prices p WHERE "
        "(p.source, p.market, p.symbol, p.day) = (n.source, n.market, n.symbol, n.day) "
        "AND p.replaced_at IS NULL)"
    )
    # Several files may be kept in one transaction.
    conn.execute("DROP TABLE new_prices")


def _papers(conn: psycopg.Connection, source: str, rows: list) -> None:
    """The archive of old days. Prices in paise. A file that is read again counts from then on.
    A day counts as here only when its file was whole, or it would never be asked for again."""
    conn.execute(
        "CREATE TEMP TABLE new_days (symbol text, isin text, kind text, volume bigint, day date, "
        "open integer, high integer, low integer, close integer, value real) ON COMMIT DROP"
    )
    with conn.cursor() as cursor, cursor.copy("COPY new_days FROM STDIN") as copy:
        for r in rows:
            b = r.bar
            paise = [round(p * 100) for p in (b.open, b.high, b.low, b.close)]
            copy.write_row((r.symbol, r.isin, r.kind, round(b.volume), b.day, *paise, r.value))
    conn.execute(
        "INSERT INTO market.papers AS p (symbol, isin, kind, first_day, last_day) "
        "SELECT symbol, isin, min(kind), min(day), max(day) FROM new_days GROUP BY symbol, isin "
        "ORDER BY symbol ON CONFLICT (symbol, isin) DO UPDATE SET "
        "first_day = least(p.first_day, excluded.first_day), "
        "last_day = greatest(p.last_day, excluded.last_day)"
    )
    conn.execute(
        "INSERT INTO market.old_prices AS o SELECT n.volume, p.id, n.day, n.open, n.high, n.low, "
        "n.close, n.value FROM new_days n JOIN market.papers p USING (symbol, isin) "
        "ORDER BY p.id ON CONFLICT (paper, day) DO UPDATE SET (volume, open, high, low, close, "
        "value) = (excluded.volume, excluded.open, excluded.high, excluded.low, excluded.close, "
        "excluded.value) WHERE (o.open, o.high, o.low, o.close, o.volume) IS DISTINCT FROM "
        "(excluded.open, excluded.high, excluded.low, excluded.close, excluded.volume)"
    )
    conn.execute(
        "INSERT INTO market.old_files (what, day, status, rows) "
        "SELECT 'prices', day, 'read', count(*) FROM new_days GROUP BY day "
        "HAVING count(*) >= %s ON CONFLICT (what, day) DO UPDATE SET status = 'read', "
        "rows = excluded.rows, reason = '', at = now()", (FEWEST,),
    )  # fmt: skip
    conn.execute("DROP TABLE new_days")


def _slots(conn: psycopg.Connection, source: str, rows: list) -> None:
    """Prices of old minutes change with every split, so only the last whole answer is held."""
    for market, symbol in {(r.market, r.symbol) for r in rows}:
        conn.execute(
            "DELETE FROM market.slots WHERE (source, market, symbol) = (%s, %s, %s)",
            (source, market, symbol),
        )
    _many(
        conn,
        "INSERT INTO market.slots (source, market, symbol, start, open, high, low, close, volume) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [(source, r.market, r.symbol, s.start, s.open, s.high, s.low, s.close, s.volume)
         for r in rows for s in (r.slot,)],
    )  # fmt: skip


def _merged(rows: list) -> list:
    """One row for each kind and day. Two dividends on one ex-day, such as a final and a special
    one, are paid together. Two splits on one day cannot be told apart from a mistake."""
    held: dict[tuple, list] = {}
    for a in rows:
        held.setdefault((a.market, a.symbol, a.kind, a.ex_day), []).append(a)
    made = []
    for (_, symbol, kind, day), same in held.items():
        values = [a.value for a in same]
        if kind != "dividend" and max(values) - min(values) > SAME * max(values):
            raise Problem("contradiction", f"{symbol} has two different {kind} on {day:%d %b %Y}")
        total = sum(values) if kind == "dividend" else values[0]
        made.append(same[0].model_copy(update={"value": total}))
    return made


def _actions(conn: psycopg.Connection, source: str, rows: list) -> None:
    for a in _merged(rows):
        key = (source, a.market, a.symbol, a.kind, a.ex_day)
        conn.execute(
            "UPDATE market.actions SET replaced_at = now() WHERE (source, market, symbol, kind, "
            "ex_day) = (%s, %s, %s, %s, %s) AND replaced_at IS NULL "
            "AND abs(value - %s) > %s * abs(value)",
            (*key, a.value, SAME),
        )
        conn.execute(
            "INSERT INTO market.actions (source, market, symbol, kind, ex_day, value) "
            "SELECT %s, %s, %s, %s, %s, %s WHERE NOT EXISTS (SELECT FROM market.actions WHERE "
            "(source, market, symbol, kind, ex_day) = (%s, %s, %s, %s, %s) "
            "AND replaced_at IS NULL)",
            (*key, a.value, *key),
        )


def _figures(conn: psycopg.Connection, source: str, rows: list) -> None:
    """A value is never written over. When the newest figure of a period differs from the one we
    hold for the same publication day, or has no publication day, it was corrected, and the
    correction counts as known from today."""
    conn.execute(
        "CREATE TEMP TABLE new_figures (LIKE market.figures INCLUDING DEFAULTS) ON COMMIT DROP"
    )
    with (
        conn.cursor() as cursor,
        cursor.copy(
            "COPY new_figures (source, market, subject, name, period, period_end, value, unit, "
            "known_on, known_on_guessed) FROM STDIN"
        ) as copy,
    ):
        for f in rows:
            copy.write_row(storable(
                (source, f.market, f.subject, f.name, f.period, f.period_end, f.value, f.unit,
                 f.known_on, f.guessed)
            ))  # fmt: skip
    conn.execute(
        "WITH told AS (SELECT DISTINCT ON (market, subject, name, period, period_end, known_on) *, "
        "known_on = max(known_on) OVER (PARTITION BY market, subject, name, period, period_end) "
        "AS newest FROM new_figures) "
        "INSERT INTO market.figures (source, market, subject, name, period, period_end, value, "
        "unit, known_on, known_on_guessed) "
        "SELECT n.source, n.market, n.subject, n.name, n.period, n.period_end, n.value, n.unit, "
        "CASE WHEN corrected THEN %(today)s ELSE n.known_on END, "
        "n.known_on_guessed AND NOT corrected FROM told n "
        "LEFT JOIN LATERAL (SELECT value, bool_or(known_on = n.known_on) OVER () AS same_day "
        "FROM market.figures f WHERE (f.source, f.market, f.subject, f.name, f.period, "
        "f.period_end) = (n.source, n.market, n.subject, n.name, n.period, n.period_end) "
        "ORDER BY f.known_on DESC, f.received_at DESC LIMIT 1) old ON true "
        "CROSS JOIN LATERAL (SELECT old.value IS NOT NULL AND (n.known_on_guessed "
        "OR old.same_day) AS corrected) c "
        "WHERE NOT corrected OR (n.newest AND abs(old.value - n.value) > "
        "%(same)s * abs(old.value))",
        {"today": date.today(), "same": SAME},
    )
    conn.execute("DROP TABLE new_figures")


def _instruments(conn: psycopg.Connection, source: str, rows: list) -> None:
    """What the same source said before is filled up, not emptied."""
    _many(
        conn,
        "INSERT INTO market.instruments AS i (market, symbol, kind, name, isin, sector, industry, "
        "currency, lot_size, listed_on, delisted_on, source) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (market, symbol, source) DO UPDATE SET received_at = now(), "
        "name = CASE WHEN excluded.name = i.symbol THEN i.name ELSE excluded.name END, "
        "isin = coalesce(nullif(excluded.isin, ''), i.isin), "
        "sector = coalesce(nullif(excluded.sector, ''), i.sector), "
        "industry = coalesce(nullif(excluded.industry, ''), i.industry), "
        "lot_size = CASE WHEN excluded.lot_size > 1 THEN excluded.lot_size ELSE i.lot_size END, "
        "listed_on = coalesce(excluded.listed_on, i.listed_on), "
        "delisted_on = coalesce(excluded.delisted_on, i.delisted_on)",
        (
            (r.market, r.symbol, r.kind, r.name, r.isin, r.sector, r.industry, r.currency,
             r.lot_size, r.listed_on, r.delisted_on, source)
            for r in rows
        ),
    )  # fmt: skip


def _members(conn: psycopg.Connection, source: str, rows: list) -> None:
    """A member list is always whole, so it takes the place of the one before. The same list of
    another day says that nothing changed between the two."""
    for index in {r.index for r in rows}:
        mine = [r for r in rows if r.index == index]
        held = conn.execute(
            "SELECT symbol, since, until, known_to FROM market.members "
            "WHERE source = %s AND index_name = %s", (source, index),
        ).fetchall()  # fmt: skip
        if _unchanged(held, mine):
            first = min(mine[0].since, held[0]["since"])
            last = max(mine[0].known_to, held[0]["known_to"])
            rows = [r.model_copy(update={"since": first, "known_to": last}) if r.index == index
                    else r for r in rows]  # fmt: skip
        conn.execute(
            "DELETE FROM market.members WHERE source = %s AND index_name = %s", (source, index)
        )
    _many(
        conn,
        "INSERT INTO market.members (source, index_name, symbol, since, until, known_to) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        ((source, r.index, r.symbol, r.since, r.until, r.known_to) for r in rows),
    )


def _unchanged(held: list[dict], new: list) -> bool:
    """Only for lists of one day, which name no day on which a share came or left."""
    one_day = len({r["since"] for r in held}) == 1 == len({r.since for r in new})
    whole = all(r["until"] is None for r in held) and all(r.until is None for r in new)
    return one_day and whole and {r["symbol"] for r in held} == {r.symbol for r in new}


def _renames(conn: psycopg.Connection, source: str, rows: list) -> None:
    """The exchange knows best on which day a symbol changed."""
    _many(
        conn,
        "INSERT INTO market.renames (old, new, day, source) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (old, new) DO UPDATE SET day = excluded.day, source = excluded.source "
        "WHERE renames.source <> 'nse_files' OR excluded.source = 'nse_files'",
        ((r.old, r.new, r.day, source) for r in rows),
    )


def _news(conn: psycopg.Connection, source: str, rows: list) -> None:
    _many(
        conn,
        "INSERT INTO market.news AS n (source, id, title, text, link, kind, symbols, published_at, "
        "timed, publisher) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (source, id) DO UPDATE SET "
        "symbols = ARRAY(SELECT DISTINCT unnest(n.symbols || excluded.symbols))",
        (
            (source, r.id, r.title, r.text, r.link, r.kind, list(r.symbols), r.published_at,
             r.timed, r.publisher)
            for r in rows
        ),
    )  # fmt: skip


def _events(conn: psycopg.Connection, source: str, rows: list) -> None:
    """The same date in an older list was known earlier than we thought."""
    _many(
        conn,
        "INSERT INTO market.events AS e (source, market, kind, day, symbol, title, detail, "
        "known_on) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source, market, kind, day, "
        "symbol, title) DO UPDATE SET known_on = excluded.known_on "
        "WHERE excluded.known_on < coalesce(e.known_on, e.day)",
        ((source, r.market, r.kind, r.day, r.symbol, r.title, r.detail, r.known_on) for r in rows),
    )


_CONTRACT = ("open", "high", "low", "close", "settle", "volume", "open_interest", "oi_change",
             "lot_size", "spot")  # fmt: skip


def _contracts(conn: psycopg.Connection, source: str, rows: list) -> None:
    """A row that differs from the newest one we hold is a further version of it."""
    names = ", ".join(_CONTRACT)
    conn.execute(
        "CREATE TEMP TABLE new_contracts (LIKE market.contracts INCLUDING DEFAULTS) ON COMMIT DROP"
    )
    with (
        conn.cursor() as cursor,
        cursor.copy(
            f"COPY new_contracts (source, symbol, day, kind, expiry, strike, {names}) FROM STDIN"
        ) as copy,
    ):
        for r in rows:
            c = r.contract
            values = [r.spot if n == "spot" else getattr(c, n) for n in _CONTRACT]
            copy.write_row((source, r.symbol, r.day, c.kind, c.expiry, c.strike or 0, *values))
    mine, theirs = (", ".join(f"{t}.{n}" for n in _CONTRACT) for t in ("n", "old"))
    conn.execute(
        f"INSERT INTO market.contracts (source, symbol, day, kind, expiry, strike, {names}) "
        "SELECT DISTINCT ON (n.symbol, n.day, n.kind, n.expiry, n.strike) n.source, n.symbol, "
        f"n.day, n.kind, n.expiry, n.strike, {mine} FROM new_contracts n LEFT JOIN LATERAL "
        "(SELECT * FROM market.contracts c WHERE (c.source, c.symbol, c.day, c.kind, c.expiry, "
        "c.strike) = (n.source, n.symbol, n.day, n.kind, n.expiry, n.strike) "
        "ORDER BY c.received_at DESC LIMIT 1) old ON true "
        f"WHERE old.source IS NULL OR ({mine}) IS DISTINCT FROM ({theirs})"
    )
    conn.execute("DROP TABLE new_contracts")


def _days(conn: psycopg.Connection, source: str, rows: list) -> None:
    _many(
        conn,
        "INSERT INTO market.special_days (market, day, open, title, source) "
        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (market, day) DO UPDATE SET "
        "open = excluded.open, title = excluded.title",
        ((r.market, r.day, r.open, r.title, source) for r in rows),
    )

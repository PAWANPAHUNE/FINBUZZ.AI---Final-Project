"""Reads the market tables. `seen` is the day the reader stands on: nothing later is given."""

from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import NamedTuple

import psycopg

from finbuzz.data.adjust import NEAR_DAYS
from finbuzz.data.contracts import Bar, Slot
from finbuzz.data.renames import Renames, Span

ALIKE = 0.02
"""Two sources round the same amount differently."""
_CAME = "(received_at AT TIME ZONE 'Asia/Kolkata')::date"
"""Days are the user's own, whatever zone the database works in."""
_NEWS_DAY = "(published_at AT TIME ZONE 'Asia/Kolkata')::date"
_BAR = "day, open, high, low, close, volume"


def prices(
    conn: psycopg.Connection, source: str, market: str, symbols: list[str], start: date, end: date,
    known_on: date | None,
) -> dict[str, list[Bar]]:  # fmt: skip
    """A price that was corrected later is read as it stood on `known_on`. When we received the
    first version only afterwards, that first version is the nearest to what was known."""
    where = "source = %s AND market = %s AND symbol = ANY(%s) AND day BETWEEN %s AND %s"
    asked: list = [source, market, symbols, start, end]
    if known_on is None:
        text = (
            f"SELECT symbol, {_BAR} FROM market.prices WHERE {where} AND replaced_at IS NULL "
            "ORDER BY symbol, day"
        )
    else:
        text = (
            f"SELECT DISTINCT ON (symbol, day) symbol, {_BAR} FROM market.prices WHERE {where} "
            f"ORDER BY symbol, day, {_CAME} <= %s DESC, "
            f"CASE WHEN {_CAME} <= %s THEN received_at END DESC, received_at"
        )
        asked += [known_on, known_on]
    found: dict[str, list[Bar]] = {}
    for row in conn.execute(text, asked):
        found.setdefault(row.pop("symbol"), []).append(Bar(**row))
    return found


def slots(
    conn: psycopg.Connection, source: str, market: str, symbol: str, start: date, zone: str
) -> list[Slot]:
    rows = conn.execute(
        "SELECT start, open, high, low, close, volume FROM market.slots WHERE (source, market, "
        "symbol) = (%s, %s, %s) AND (start AT TIME ZONE %s)::date >= %s ORDER BY start",
        (source, market, symbol, zone, start),
    )
    return [Slot(**r) for r in rows]


def last_days(
    conn: psycopg.Connection, source: str, market: str, symbols: list[str]
) -> dict[str, tuple[date, datetime]]:
    """The newest day we hold of each, and when the newest row came."""
    rows = conn.execute(
        "SELECT symbol, max(day) AS day, max(received_at) AS at FROM market.prices "
        "WHERE source = %s AND market = %s AND symbol = ANY(%s) AND replaced_at IS NULL "
        "GROUP BY symbol",
        (source, market, symbols),
    )
    return {r["symbol"]: (r["day"], r["at"]) for r in rows}


class Covered(NamedTuple):
    """A source told us everything between these days."""

    first: date
    up_to: date
    since: datetime
    """When it answered for the first time."""


def covered(
    conn: psycopg.Connection, source: str, dataset: str, market: str, keys: list[str]
) -> dict[str, Covered]:
    rows = conn.execute(
        "SELECT * FROM market.covered(%s, %s, %s, %s)", (source, dataset, market, list(keys))
    )
    return {r["key"]: Covered(r["first_day"], r["up_to"], r["begun_at"]) for r in rows}


PACKET = "corporate actions of the packet"
LONGEST_HOLE = timedelta(7)
"""The packet names what is one or two weeks ahead, so a missing day or two hides nothing."""


def packets(conn: psycopg.Connection, seen: date) -> Covered | None:
    """From when to when we hold the exchange's daily list of company dates, without a hole. The
    day of a list is in the name of its file."""
    rows = conn.execute(
        "SELECT to_date(substring(name FROM '^bc([0-9]{8})'), 'DDMMYYYY') AS day, at "
        "FROM market.files WHERE kind = %s AND status = 'read' AND name ~ '^bc[0-9]{8}' "
        "UNION ALL SELECT day, at FROM market.old_files WHERE (what, status) = ('actions', 'read')",
        (PACKET,),
    ).fetchall()
    days = sorted({r["day"] for r in rows if r["day"] <= seen}, reverse=True)
    if not days or days[0] < seen - LONGEST_HOLE:
        return None
    first = days[0]
    for day in days[1:]:
        if first - day > LONGEST_HOLE:
            break
        first = day
    return Covered(first, days[0], min(r["at"] for r in rows))


class DayFile(NamedTuple):
    day: date
    names: int
    """How many shares it holds."""


def archive_days(
    conn: psycopg.Connection, source: str, market: str, start: date, end: date
) -> list[DayFile]:
    """The days a saved archive holds of a period."""
    rows = conn.execute(
        "SELECT day, count(*) AS names FROM market.prices WHERE source = %s AND market = %s "
        "AND day BETWEEN %s AND %s AND replaced_at IS NULL GROUP BY day ORDER BY day",
        (source, market, start, end),
    )
    return [DayFile(**r) for r in rows]


SHARES = frozenset({"split", "bonus"})
"""Both change the number of shares. One source calls a split what another calls a bonus."""


def actions(
    conn: psycopg.Connection, market: str, symbols: list[str], seen: date, first: str = "nse_files"
) -> dict[str, list[dict]]:
    """Each split, bonus and dividend once, although several sources name it. `first`: the source
    whose days and amounts count where all agree. Where they do not agree, `note` says so and
    `others` are the rows of the other sources. Oldest first."""
    owner = {s: [Span(s, None, None)] for s in symbols}
    if market == "IN":
        renames = Renames(conn, symbols)
        owner = {s: renames.spans(s) for s in symbols}
    rows = conn.execute(
        "SELECT source, symbol, kind, ex_day, value, received_at FROM market.actions "
        "WHERE market = %s AND symbol = ANY(%s) AND ex_day <= %s AND replaced_at IS NULL "
        "ORDER BY symbol, ex_day, source <> %s, source <> 'nse_files', source, kind",
        (market, sorted({n.name for spans in owner.values() for n in spans}), seen, first),
    ).fetchall()
    found = {}
    for symbol, spans in owner.items():
        mine = [r for r in rows if _belongs(r, symbol, spans)]
        kept: list[dict] = []
        kinds = [SHARES, *({r["kind"]} for r in mine if r["kind"] not in SHARES)]
        for kind in {frozenset(k) for k in kinds}:
            for near in _near([r for r in mine if r["kind"] in kind]):
                chosen, doubt = _one_source(near, first, product=kind == SHARES)
                others = [r for r in near if r not in chosen] if doubt else []
                kept += [{**r, "note": doubt, "others": others} for r in chosen]
        if kept:
            found[symbol] = sorted(kept, key=lambda a: (a["ex_day"], a["kind"]))
    return found


def _belongs(row: dict, symbol: str, spans: list[Span]) -> bool:
    """A website keeps the whole past under today's name. The exchange's files hold each event
    under the name of its day."""
    if row["source"] != "nse_files":
        return row["symbol"] == symbol
    return any(s.name == row["symbol"] and s.holds(row["ex_day"]) for s in spans)


def _near(rows: list[dict]) -> Iterator[list[dict]]:
    """Events of which each is at most some days after the one before."""
    group: list[dict] = []
    for row in rows:
        if group and (row["ex_day"] - group[-1]["ex_day"]).days > NEAR_DAYS:
            yield group
            group = []
        group.append(row)
    if group:
        yield group


def _one_source(rows: list[dict], first: str, product: bool) -> tuple[list[dict], str]:
    """All events of one source, and what is wrong when the sources do not agree. What counts is
    the whole effect: one names a split and a bonus, another both as one split."""
    by: dict[str, list[dict]] = {}
    for row in rows:
        by.setdefault(row["source"], []).append(row)
    whole = {s: math.prod(v) if product else sum(v)
             for s, held in by.items() for v in [[r["value"] for r in held]]}  # fmt: skip
    best = next((s for s in (first, "nse_files", *sorted(by)) if s in by), "")
    apart = {s: v for s, v in whole.items() if abs(v - whole[best]) > ALIKE * whole[best]}
    if not apart:
        return by[best], ""
    said = ", ".join(f"{s} says {v:g}" for s, v in sorted(whole.items()))
    what = "split or bonus" if product else rows[0]["kind"]
    day = by[best][0]["ex_day"]
    return by[best], f"The sources disagree about the {what} of {day:%d %b %Y}: {said}"


def figures(
    conn: psycopg.Connection, source: str, market: str, subject: str, seen: date
) -> list[dict]:
    """For each period, the version that was public on that day."""
    return conn.execute(
        "SELECT DISTINCT ON (period_end, name, period) name, period_end, period, value, unit, "
        "known_on, known_on_guessed, received_at FROM market.figures WHERE source = %s "
        "AND market = %s AND subject = %s AND known_on <= %s "
        "ORDER BY period_end, name, period, known_on DESC, figures.received_at DESC",
        (source, market, subject, seen),
    ).fetchall()


def instruments(conn: psycopg.Connection, market: str, symbols: list[str]) -> dict[str, list[dict]]:
    rows = conn.execute(
        "SELECT * FROM market.instruments WHERE market = %s AND symbol = ANY(%s) ORDER BY "
        "array_position(ARRAY['nse_files', 'sec', 'amfi', 'mfapi', 'yahoo', 'index_history'], "
        "source)",
        (market, symbols),
    )
    found: dict[str, list[dict]] = {}
    for row in rows:
        found.setdefault(row["symbol"], []).append(row)
    return found


def look_up(conn: psycopg.Connection, words: str, market: str | None, most: int) -> list[tuple]:
    """(market, symbol) of names that hold every word: exact symbols first, then symbols that begin
    like the first word."""
    plain = [w.replace("%", "").replace("_", "") for w in words.split()]
    likes = [f"%{w}%" for w in plain]
    rows = conn.execute(
        "SELECT market, symbol, bool_or(symbol = upper(%s) OR isin = upper(%s)) AS exact "
        "FROM market.instruments WHERE (%s::text IS NULL OR market = %s) "
        "AND (isin = upper(%s) OR symbol || ' ' || name ILIKE ALL(%s)) "
        "GROUP BY market, symbol ORDER BY exact DESC, market <> 'IN', "
        "symbol NOT ILIKE %s, length(symbol), symbol LIMIT %s",
        (words, words, market, market, words, likes, f"{plain[0] if plain else ''}%", most),
    )
    return [(r["market"], r["symbol"]) for r in rows]


def known(
    conn: psycopg.Connection, sources: tuple[str, ...], market: str, symbols: set[str]
) -> set[str]:
    """In a list of names, or answered for by one of these sources before."""
    rows = conn.execute(
        "SELECT symbol FROM market.instruments WHERE market = %(market)s AND symbol = ANY(%(all)s) "
        "UNION SELECT old FROM market.renames WHERE %(market)s = 'IN' AND old = ANY(%(all)s) "
        "UNION SELECT c.key FROM unnest(%(sources)s::text[]) AS by, "
        "market.covered(by, 'prices', %(market)s, %(all)s) AS c "
        "UNION SELECT key FROM market.covered('amfi', 'values', 'FUND', %(all)s) "
        "WHERE %(market)s = 'IN'",
        {"market": market, "all": sorted(symbols), "sources": list(sources)},
    )
    return {r["symbol"] for r in rows}


def members(conn: psycopg.Connection, source: str, index: str, on: date) -> list[dict]:
    return conn.execute(
        "SELECT symbol, since, until, known_to, received_at FROM market.members WHERE source = %s "
        "AND index_name = %s AND since <= %s AND (until IS NULL OR until >= %s) ORDER BY symbol",
        (source, index, on, on),
    ).fetchall()


MOST_NEWS = 10_000
"""Twenty notices a month for each share, 25 shares and half a year stay far below."""


def news(
    conn: psycopg.Connection, names: list[str], symbols: list[str] | None, first: date, seen: date
) -> list[dict]:
    return conn.execute(
        f"SELECT * FROM market.news WHERE source = ANY(%s) AND {_NEWS_DAY} > %s "
        f"AND {_NEWS_DAY} <= %s AND (%s::text[] IS NULL OR symbols && %s) "
        "ORDER BY published_at DESC LIMIT %s",
        (names, first, seen, symbols, symbols, 500 if symbols is None else MOST_NEWS),
    ).fetchall()


def events(
    conn: psycopg.Connection, market: str, start: date, end: date, symbols: list[str] | None,
    known_on: date | None,
) -> list[dict]:  # fmt: skip
    return conn.execute(
        "SELECT * FROM market.events WHERE market = %s AND day BETWEEN %s AND %s "
        "AND (%s::text[] IS NULL OR symbol = ANY(%s)) "
        "AND (%s::date IS NULL OR coalesce(known_on, day) <= %s) ORDER BY day, symbol",
        (market, start, end, symbols, symbols, known_on, known_on),
    ).fetchall()


def chain(conn: psycopg.Connection, symbol: str, day: date | None, seen: date) -> list[dict]:
    """The last day we hold, or the day that was asked for. A corrected row counts from the day it
    came; before that, the first version is the nearest to what was known."""
    return conn.execute(
        "SELECT DISTINCT ON (expiry, kind, strike) * FROM market.contracts WHERE symbol = %s "
        "AND (source, day) = (SELECT source, day FROM market.contracts WHERE symbol = %s "
        "AND day <= %s AND (%s::date IS NULL OR day = %s) ORDER BY day DESC LIMIT 1) "
        f"ORDER BY expiry, kind, strike, {_CAME} <= %s DESC, "
        f"CASE WHEN {_CAME} <= %s THEN received_at END DESC, received_at",
        (symbol, symbol, seen, day, day, seen, seen),
    ).fetchall()


def special_days(conn: psycopg.Connection, market: str) -> dict[date, bool]:
    rows = conn.execute("SELECT day, open FROM market.special_days WHERE market = %s", (market,))
    return {r["day"]: r["open"] for r in rows}

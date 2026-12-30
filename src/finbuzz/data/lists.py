"""Which lists of shares are renewed each day, and what is missing from them.

Whole lists, never the shares of a person: a provider that is asked for all 500 shares of an index
learns nothing about who holds which.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import NamedTuple

import psycopg

from finbuzz.data import calendar, reading
from finbuzz.data.contracts import DataGap
from finbuzz.data.order import PRICES
from finbuzz.data.renames import Renames
from finbuzz.data.symbols import INDICES

USED_WITHIN = timedelta(30)
YEARS = 10
"""How far back each list is filled."""
MOST_OF_IT = 0.5
"""A person who asked for prices of so much of a list used the list."""
MOST_HOLES = 50
WITH_CALENDAR = ("IN", "US")
Share = tuple[str, str]
"""Market and symbol."""


class Members(NamedTuple):
    now: tuple[str, ...]
    left: tuple[str, ...]
    """Were in it at some time in the last ten years. A test over years needs them too."""
    known_to: date
    """The last day the list speaks about."""


def title(index: str) -> str:
    return INDICES[index][0] if index in INDICES else index


def market_of(index: str) -> str:
    return INDICES[index][2] if index in INDICES else "IN"


def source_of(market: str) -> str:
    """The first in the order. It also gives the splits, so its prices can be put right."""
    return PRICES[market][0]


def first_day(today: date) -> date:
    """Readers ask for whole years, so the list is filled from the start of one."""
    return date(today.year - YEARS, 1, 1)


def stored(conn: psycopg.Connection, today: date) -> dict[str, Members]:
    """The newest members of every index list we hold, under their names of today."""
    from finbuzz.data.names import LIST_LASTS  # It needs the fetch program, which needs this.

    rows = conn.execute(
        "SELECT index_name, source, symbol, until, known_to FROM market.members ORDER BY symbol"
    ).fetchall()
    # A list the owner saved from the exchange counts for the days around it, and an older one
    # when there is no other.
    others = {r["index_name"] for r in rows if r["source"] != "nse_files"}
    saved = {r["index_name"] for r in rows if r["source"] == "nse_files"
             and (r["index_name"] not in others or today <= r["known_to"] + LIST_LASTS)
             }  # fmt: skip
    named = _names(conn, {r["symbol"] for r in rows}, today)
    now: dict[str, dict[str, None]] = {}
    left: dict[str, dict[str, None]] = {}
    known: dict[str, date] = {}
    for r in rows:
        index, symbol = r["index_name"], named[r["symbol"]]
        inside = r["until"] is None or r["until"] >= today
        if (r["source"] == "nse_files") == (index in saved):
            known[index] = max(r["known_to"], known.get(index, r["known_to"]))
        if inside and (r["source"] == "nse_files") == (index in saved):
            now.setdefault(index, {})[symbol] = None
        elif r["source"] != "nse_files" and (inside or r["until"] >= first_day(today)):
            left.setdefault(index, {})[symbol] = None
    return {
        index: Members(
            tuple(held), tuple(s for s in left.get(index, {}) if s not in held), known[index]
        )
        for index, held in sorted(now.items())
    }


def _names(conn: psycopg.Connection, symbols: Iterable[str], today: date) -> dict[str, str]:
    symbols, found = set(symbols), {}
    renames = Renames(conn, symbols)
    for symbol in symbols:
        try:
            found[symbol] = renames.today(symbol, today)[0]
        except DataGap:
            found[symbol] = symbol  # Two companies had the name. The list means this one.
    return found


def used(conn: psycopg.Connection, held: dict[str, Members]) -> list[str]:
    """Lists that a person's work asked for lately: for their members, or for the prices of most
    of them. A list that was saved by hand needs no question, so it counts while it is valid. Only
    the fetch program can see the questions."""
    from finbuzz.data.names import LIST_LASTS

    asked = {r["key"] for r in conn.execute(
        "SELECT DISTINCT key FROM market.requests WHERE dataset = 'members' AND NOT daily "
        "AND status = 'done' AND done_at > now() - %s "
        "UNION SELECT index_name FROM market.members WHERE source = 'nse_files' "
        "AND known_to >= current_date - %s",
        (USED_WITHIN, LIST_LASTS.days),
    )}  # fmt: skip
    prices = set(_asked_prices(conn))
    return [
        index for index, members in held.items()
        if index in asked
        or sum((market_of(index), s) in prices for s in members.now) > MOST_OF_IT * len(members.now)
    ]  # fmt: skip


def _asked_prices(conn: psycopg.Connection) -> list[Share]:
    rows = conn.execute(
        "SELECT DISTINCT market, key FROM market.requests WHERE dataset = 'prices' AND NOT daily "
        "AND status = 'done' AND done_at > now() - %s ORDER BY market, key",
        (USED_WITHIN,),
    )
    return [(r["market"], r["key"]) for r in rows]


def renewed(conn: psycopg.Connection, own_shares: bool = False) -> list[Share]:
    """Everything whose prices are renewed each day: indices first, because the list of trading
    days is made from them. `own_shares`: also shares in no list that a person asked for."""
    held = stored(conn, date.today())
    return renewed_of(conn, held, used(conn, held), own_shares)


def renewed_of(
    conn: psycopg.Connection, held: dict[str, Members], lists: list[str], own_shares: bool
) -> list[Share]:
    asked = _asked_prices(conn)
    indices = [(market_of(i), i) for i in lists if i in INDICES]
    if lists:
        indices.append(("IN", calendar.SHOWS["IN"]))
    indices += [(m, s) for m, s in asked if s in INDICES and INDICES[s][2] == m]
    shares = sorted({(market_of(i), s) for i in lists for s in held[i].now})
    mine = [a for a in asked if a[0] in PRICES] if own_shares else []
    return list(dict.fromkeys([*indices, *shares, *mine]))


def former(held: dict[str, Members], lists: list[str]) -> list[Share]:
    return sorted({(market_of(i), s) for i in lists for s in held[i].left})


def missing(
    conn: psycopg.Connection, shares: Iterable[Share], wanted: dict[str, date], today: date
) -> dict[Share, date]:
    """Each share that lacks days, and the day from which one question brings them all."""
    from finbuzz.data.price_book import OVERLAP

    first, by_market = first_day(today), {}
    for market, symbol in shares:
        by_market.setdefault(market, []).append(symbol)
    found: dict[Share, date] = {}
    for market, symbols in by_market.items():
        told = reading.covered(conn, source_of(market), "prices", market, symbols)
        for symbol in symbols:
            since = told.get(symbol)
            if since is None or since.first > first:
                found[market, symbol] = first
            elif since.up_to < wanted[market]:
                found[market, symbol] = since.up_to - OVERLAP
    return found


def _special(conn: psycopg.Connection, market: str) -> dict[date, bool]:
    """Holidays, and the days with trading that no weekday rule would find."""
    if market not in WITH_CALENDAR:
        return {}
    return calendar._listed(reading.special_days(conn, market), market)[0]


def last_open(conn: psycopg.Connection, market: str, day: date) -> date:
    """The newest trading day up to `day`. A year without a list of holidays counts as weekdays."""
    if market == "CRYPTO":
        return day
    special = _special(conn, market)
    while not special.get(day, day.weekday() < 5):
        day -= timedelta(1)
    return day


# What is held


class Kept(NamedTuple):
    last: date
    holes: int
    """Trading days between its first and its last price that have none."""


class Hole(NamedTuple):
    symbol: str
    days: int
    first: date


def kept(conn: psycopg.Connection, index: str, symbols: list[str]) -> tuple[
    dict[str, Kept], list[Hole]
]:  # fmt: skip
    """A trading day is one on which the index has a price, or at least half of the shares that
    traded before and after it, and no listed holiday. So a day on which a share was suspended
    counts as a hole of that share."""
    market = market_of(index)
    source = source_of(market)
    mine = (
        "FROM market.prices WHERE source = %(source)s AND market = %(market)s "
        "AND symbol = ANY(%(symbols)s) AND replaced_at IS NULL"
    )
    asked: dict = {"source": source, "market": market, "symbols": symbols}
    spans = conn.execute(
        f"SELECT symbol, min(day) AS first, max(day) AS last {mine} GROUP BY symbol", asked
    ).fetchall()
    days = conn.execute(f"SELECT day, count(*) AS n {mine} GROUP BY day", asked).fetchall()
    starts, ends = sorted(s["first"] for s in spans), sorted(s["last"] for s in spans)
    shown = {d["day"] for d in days
             if 2 * d["n"] >= bisect_right(starts, d["day"]) - bisect_left(ends, d["day"])
             }  # fmt: skip
    of_index = conn.execute(
        "SELECT DISTINCT day FROM market.prices WHERE source = %s AND market = %s "
        "AND symbol = ANY(%s) AND replaced_at IS NULL",
        (source, market, [index, calendar.SHOWS.get(market, index)]),
    )
    shown |= {r["day"] for r in of_index}
    special = _special(conn, market)
    asked["open"] = sorted(d for d in shown if special.get(d, True))
    counted = conn.execute(
        f"SELECT symbol, count(*) AS n {mine} AND day = ANY(%(open)s) GROUP BY symbol", asked
    )
    has = {r["symbol"]: r["n"] for r in counted}
    found = {
        s["symbol"]: Kept(s["last"], bisect_right(asked["open"], s["last"])
                          - bisect_left(asked["open"], s["first"]) - has.get(s["symbol"], 0))
        for s in spans
    }  # fmt: skip
    return found, _holes(conn, asked, {s: k.holes for s, k in found.items() if k.holes})


def _holes(conn: psycopg.Connection, asked: dict, count: dict[str, int]) -> list[Hole]:
    named = sorted(count, key=lambda s: (-count[s], s))[:MOST_HOLES]
    rows = conn.execute(
        "SELECT s.symbol, min(o.day) AS first FROM (SELECT symbol, min(day) AS first "
        "FROM market.prices WHERE source = %(source)s AND market = %(market)s "
        "AND symbol = ANY(%(named)s) AND replaced_at IS NULL GROUP BY symbol) s "
        "JOIN unnest(%(open)s::date[]) AS o (day) ON o.day > s.first WHERE NOT EXISTS ("
        "SELECT FROM market.prices p WHERE (p.source, p.market, p.symbol, p.day) = "
        "(%(source)s, %(market)s, s.symbol, o.day) AND p.replaced_at IS NULL) GROUP BY s.symbol",
        {**asked, "named": named},
    )
    first = {r["symbol"]: r["first"] for r in rows}
    return [Hole(s, count[s], first[s]) for s in named]


class Told(NamedTuple):
    at: datetime
    ok: bool
    why: str
    by_pass: bool


def last_answers(conn: psycopg.Connection, market: str, symbols: list[str]) -> dict[str, Told]:
    """The newest answer about each share, whoever asked."""
    rows = conn.execute(
        "SELECT s.symbol, a.done_at, a.status, a.reason, a.daily FROM unnest(%s::text[]) "
        "AS s (symbol) CROSS JOIN LATERAL market.last_answer(%s, 'prices', %s, s.symbol, "
        "'2999-12-31') a",
        (symbols, source_of(market), market),
    )
    return {r["symbol"]: Told(r["done_at"], r["status"] == "done", r["reason"], r["daily"])
            for r in rows}  # fmt: skip

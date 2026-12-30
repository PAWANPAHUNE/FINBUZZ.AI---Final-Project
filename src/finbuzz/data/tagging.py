"""Which shares a headline of a feed is about. A notice of the exchange names the company in full; a
paper uses the short name. In doubt a headline gets no share."""

from __future__ import annotations

import re

import psycopg

from finbuzz.data.company_names import Around, Company, around, company
from finbuzz.data.found import Found
from finbuzz.data.order import PRESS

INDEX = "NIFTY500"
"""Smaller companies have names that are too often plain words."""
MOST = 5
"""A headline that names more shares than this is about the market."""


def tagged(conn: psycopg.Connection, source: str, found: Found) -> Found:
    if source == "nse_feed":
        known = _official(conn)
        rows = [n.model_copy(update={"symbols": known.get(_bare(n.title.split(": ")[0]), ())})
                for n in found.news]  # fmt: skip
    elif source in PRESS:
        held = _companies(conn)
        rows = [n.model_copy(update={"symbols": _named(held, n.title)}) for n in found.news]
    elif source == "google_news":
        held = _companies(conn, sorted({s for n in found.news for s in n.symbols}))
        rows = [n for n in found.news if _named(held, n.title)]
    else:
        return found
    return found.model_copy(update={"news": rows})


def _named(held: list[Company], title: str) -> tuple[str, ...]:
    symbols = tuple(c.symbol for c in held if c.named_in(title))
    return symbols if len(symbols) <= MOST else ()


def _official(conn: psycopg.Connection) -> dict[str, tuple[str, ...]]:
    rows = conn.execute(
        "SELECT symbol, name FROM market.instruments WHERE market = 'IN' AND source = 'nse_files' "
        "AND kind = 'share' AND name <> symbol"
    ).fetchall()
    found: dict[str, tuple[str, ...]] = {}
    for r in rows:
        found[_bare(r["name"])] = (*found.get(_bare(r["name"]), ()), r["symbol"])
    return {name: symbols for name, symbols in found.items() if len(symbols) == 1}


def _bare(name: str) -> str:
    text = re.sub(r"[^a-z0-9&]+", " ", name.lower().replace("(india)", "india"))
    return re.sub(r"\b(ltd|limited)\b", "", text).strip()


def _companies(conn: psycopg.Connection, only: list[str] | None = None) -> list[Company]:
    """Those of the index, or some others."""
    rows = conn.execute(
        "SELECT DISTINCT ON (symbol) symbol, name FROM market.instruments i WHERE market = 'IN' "
        "AND CASE WHEN %s::text[] IS NULL THEN EXISTS (SELECT FROM market.members m WHERE "
        "m.symbol = i.symbol AND m.index_name = %s AND m.until IS NULL) ELSE symbol = ANY(%s) END "
        "ORDER BY symbol, name = symbol, source <> 'nse_files'",
        (only, INDEX, only),
    ).fetchall()
    held = _listed(conn)
    return [company(r["symbol"], r["name"], held) for r in rows]


def _listed(conn: psycopg.Connection) -> Around:
    rows = conn.execute(
        "SELECT DISTINCT name FROM market.instruments WHERE market = 'IN' "
        "AND source = 'nse_files' AND kind <> 'etf' AND name <> symbol"
    ).fetchall()
    return around(r["name"] for r in rows)

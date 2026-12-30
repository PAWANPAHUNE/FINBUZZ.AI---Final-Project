"""Reads all that the day page is made of, in two short looks at the database."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

import psycopg

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data import calendar, lists, reading
from finbuzz.data.contracts import Bar
from finbuzz.data.dates import AHEAD, LIST
from finbuzz.data.names import LIST_LASTS
from finbuzz.data.order import settled
from finbuzz.data.registry import sources
from finbuzz.finance.performance import ratio
from finbuzz.services.kit import CannotDo
from finbuzz.services.portfolio import book, shares_since, store
from finbuzz.services.portfolio.book import Book
from finbuzz.services.portfolio.content import Draft, Row
from finbuzz.services.risk import limits
from finbuzz.services.risk.common import RECENT_DAYS
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.saving import local_day

INDEX = "NIFTY50"
SHARES, FUNDS = ("nse_files", "yahoo"), ("amfi", "mfapi")
DAY = timedelta(1)
LOOK_AHEAD = 7
"""Days ahead for which company dates are read, when no limit of yours asks for more."""


class Close(NamedTuple):
    last: Decimal
    day: date
    before: Decimal | None
    """The close of the trading day before, by the exchange's calendar. None: it is not saved from
    the same source."""
    source: str


class Dates(NamedTuple):
    """Dates companies have told the exchange, from today to `until`."""

    found: tuple[dict, ...]
    until: date
    missing: tuple[date, ...]
    """Weekdays that no saved list holds."""


@dataclass(frozen=True)
class Held:
    today: date
    open_day: date
    """The last day whose prices should be here."""
    knows_holidays: bool
    last: date | None = None
    """The newest day of any price here."""
    before: date | None = None
    """The trading day before `last`, whether its prices are saved or not."""
    kinds: Mapping[str, str] = field(default_factory=dict)
    """A share, a fund and so on, of everything you own or trade. Empty: no list says it."""
    closes: Mapping[str, Close] = field(default_factory=dict)
    actions: Mapping[str, list[dict]] = field(default_factory=dict)
    books: tuple[Book, ...] = ()
    """One for each portfolio of Indian shares that you own."""
    whole: Book | None = None
    """All of them together."""
    limits: RiskLimits | None = None
    trades: tuple[dict, ...] = ()
    """The open positions of your journal."""
    dates: Dates | None = None
    locked: tuple[str, ...] = ()
    """Portfolios that could not be opened."""
    foreign: tuple[str, ...] = ()
    """Portfolios in another currency."""
    unsure: tuple[str, ...] = ()
    """Shares of which no source says whether they had a split since they were counted."""
    kept_back: tuple[str, ...] = ()
    """Sources whose figures only the owner of this Finbuzz may see. The reader is not."""

    @property
    def symbols(self) -> set[str]:
        """Everything you own or have an open position in."""
        owned = {p.symbol for p in self.whole.positions if not p.why} if self.whole else set()
        return owned | {t["symbol"] for t in self.trades}


def read(db: Database, user: User, now: datetime) -> Held:
    today = local_day("IN", now)
    with db.space(user.tenant_id) as conn:
        rows, locked = _portfolios(conn)
        mine = limits.newest(conn, "IN")
        trades = _open_trades(conn)
    drafts = [Draft.model_validate(r["content"]) for r in rows]
    here = [(r, d) for r, d in zip(rows, drafts, strict=True) if d.market == "IN"]
    foreign = tuple(r["name"] for r, d in zip(rows, drafts, strict=True) if d.market != "IN")
    names = {r.symbol for _, d in here for r in d.rows if r.symbol and not r.why}
    asked = sorted(names | {t["symbol"] for t in trades})
    with db.shared() as conn:
        # Prices of today count only when the trading day is over.
        until = lists.last_open(conn, "IN", settled("IN", today, now)[0])
        shown = [s for s in (*SHARES, *FUNDS) if may_see(user, s)]
        last, before, closes = _closes(conn, [INDEX, *asked], until, shown)
        about = reading.instruments(conn, "IN", asked)
        actions = reading.actions(conn, "IN", asked, until) if asked else {}
        inside = _members(conn, names, today)
        dates = _dates(conn, asked, today, mine) if may_see(user, "nse_files") else None
        unsure = _unsure(conn, here, until)
        knows = until.year in calendar._listed(reading.special_days(conn, "IN"), "IN")[1]
    found = {s: _about(about.get(s, []), closes.get(s), inside.get(s, [])) for s in names}
    kinds = {s: rows[0]["kind"] for s, rows in about.items() if rows}
    books, whole = _books(here, found, actions, until)
    if whole and unsure:
        whole = replace(whole, moved=shares_since.UNSURE)
    return Held(
        today=today, open_day=until, knows_holidays=knows, last=last, before=before, kinds=kinds,
        closes=closes, actions=actions, books=books, whole=whole, limits=mine,
        trades=tuple(trades), dates=dates, locked=locked, foreign=foreign, unsure=unsure,
        kept_back=tuple(s for s in SHARES if s not in shown),
    )  # fmt: skip


def may_see(user: User, source: str) -> bool:
    return user.user_class == "founder" or sources()[source].rights.display_others


# Your own


def _portfolios(conn: psycopg.Connection) -> tuple[list[dict], tuple[str, ...]]:
    """What you own, without plans."""
    rows, locked = [], []
    for name in [p["name"] for p in store.listed(conn) if not p["plan"]]:
        try:
            row = store.newest(conn, name)
        except CannotDo:
            locked.append(name)
            continue
        if row and row["kind"] == "saved":
            rows.append(row | {"counted": store.counted_on(row)})
    return rows, tuple(locked)


def _open_trades(conn: psycopg.Connection) -> list[dict]:
    return conn.execute(
        "SELECT t.id, t.symbol, t.kind, t.short, t.point_value, t.stop, t.quantity, "
        "t.average_entry, t.opened_on, "
        "(SELECT max(e.day) FROM thesis_events e WHERE e.thesis_id = t.id AND e.kind = 'split') "
        "AS split_on, "
        "(SELECT max(e.day) FROM thesis_events e WHERE e.thesis_id = t.id AND e.kind = 'added') "
        "AS added_on "
        "FROM theses t WHERE t.market = 'IN' AND t.quantity > 0 ORDER BY t.symbol, t.made_at"
    ).fetchall()


def _books(
    here: Sequence[tuple[dict, Draft]], found: dict[str, dict], actions: Mapping[str, list[dict]],
    until: date,
) -> tuple[tuple[Book, ...], Book | None]:  # fmt: skip
    """Valued as the portfolio page does it, so both show the same."""
    if not here:
        return (), None
    rows = [r for r, _ in here]
    drafts, notes, unread = _after_splits(here, actions, until)
    found = {s: v | {"price": None} if s in unread else v for s, v in found.items()}
    more = {"unsure_count": unread, "unknown_count": unread,
            "moved": shares_since.UNSURE if unread else ""}  # fmt: skip
    strange = frozenset(
        x.name.upper() for d in drafts for x in d.limits
        if x.what == "symbol" and not found.get(x.name.upper(), {}).get("kind")
    )  # fmt: skip
    each = tuple(
        replace(book._book([r], [d], found, (), "IN"), strangers=strange, notes=notes, **more)
        for r, d in zip(rows, drafts, strict=True)
    )
    return each, replace(book._book(rows, drafts, found, (), "IN"), notes=notes, **more)


def _after_splits(
    here: Sequence[tuple[dict, Draft]], actions: Mapping[str, list[dict]], until: date
) -> tuple[list[Draft], tuple[str, ...], frozenset[str]]:  # fmt: skip
    """The number of shares of today, when a split or bonus came after they were counted. Also what
    is said of it, and the shares whose number today nobody knows."""

    def change(row: Row, counted: date) -> dict | None:
        since = sorted((a for a in actions.get(row.symbol, []) if a["kind"] in reading.SHARES
                        and counted < a["ex_day"] <= until), key=lambda a: a["ex_day"])  # fmt: skip
        return {
            "each": [str(ratio(a["value"])) for a in since],
            "said": [f"{a['kind']} on {a['ex_day']:%d %b %Y}" for a in since],
        } if since and not row.why else None  # fmt: skip

    drafts = [d for _, d in here]
    made = shares_since.brought_up(
        drafts, [[change(row, r["counted"]) for row in d.rows] for r, d in here]
    )
    notes = (*made.notes, *([shares_since.unclear_note(made.unclear)] if made.unclear else []))
    return shares_since.in_drafts(drafts, made.rows, made.unclear), notes, made.unclear


def _unsure(
    conn: psycopg.Connection, here: Sequence[tuple[dict, Draft]], until: date
) -> tuple[str, ...]:
    """Yahoo's prices bring the splits of their days along; the exchange lists those of all."""
    since = {r.symbol: row["counted"] for row, d in here for r in d.rows
             if r.symbol and not r.why and r.kind != "fund" and row["counted"] < until}  # fmt: skip
    if not since:
        return ()
    told = reading.covered(conn, "yahoo", "prices", "IN", sorted(since))
    listed = reading.packets(conn, until)

    def known(symbol: str, day: date) -> bool:
        lists = [told.get(symbol), listed]
        return any(c and c.first <= day + DAY and c.up_to >= until for c in lists)

    return tuple(sorted(s for s, day in since.items() if not known(s, day)))


# The market


def _closes(
    conn: psycopg.Connection, symbols: list[str], until: date, shown: Iterable[str]
) -> tuple[date | None, date | None, dict[str, Close]]:  # fmt: skip
    """The newest close of each, with the one of the trading day before from the same source."""
    newest = _newest(conn, symbols, until)
    start, by_source = newest - timedelta(RECENT_DAYS), {}
    for source in shown:
        market = "FUND" if source in FUNDS else "IN"
        by_source[source] = reading.prices(conn, source, market, symbols, start, newest, None)
    days = {b.day for s in SHARES for rows in by_source.get(s, {}).values() for b in rows}
    last = max(days, default=None)
    ends = {rows[-1].day for held in by_source.values() for rows in held.values() if rows}
    # A day that is missing here must not turn the move of a week into that of a day.
    prior = {d: lists.last_open(conn, "IN", d - DAY) for d in {*ends, *([last] if last else [])}}
    found = {}
    for symbol in symbols:
        held = [(s, rows[symbol]) for s, rows in by_source.items() if symbol in rows]
        if held:
            found[symbol] = _best(held, prior)
    return last, prior[last] if last else None, found


def _newest(conn: psycopg.Connection, symbols: list[str], until: date) -> date:
    """Old prices are shown as old, not as missing."""
    row = conn.execute(
        "SELECT max(d.day) AS day FROM unnest(%s::text[]) AS s, unnest(%s::text[]) AS f, "
        "LATERAL (SELECT day FROM market.prices WHERE (source, market, symbol) = (f, 'IN', s) "
        "AND day <= %s AND replaced_at IS NULL ORDER BY day DESC LIMIT 1) d",
        (symbols, list(SHARES), until),
    ).fetchone()
    return (row and row["day"]) or until


def _best(held: list[tuple[str, list[Bar]]], prior: Mapping[date, date]) -> Close:
    made = []
    for source, rows in held:
        by_day = {b.day: b.close for b in rows}
        then = by_day.get(prior[rows[-1].day])
        made.append(Close(_exact(rows[-1].close), rows[-1].day,
                          None if then is None else _exact(then), source))  # fmt: skip
    # The newest first, then one with both days. The first source named counts among equals.
    return max(made, key=lambda c: (c.day, c.before is not None))


def _exact(price: float) -> Decimal:
    return Decimal(str(round(price, 4)))


def _about(rows: list[dict], close: Close | None, indexes: list[str]) -> dict:
    """The best source first; the others only fill what it leaves empty (data/names.py)."""
    made: dict = {"indexes": indexes}
    if rows:
        first = rows[0]
        made |= {"kind": first["kind"], "name": first["name"]}
        made |= {k: next((r[k] for r in rows if r[k]), "") for k in ("sector", "industry")}
    if close:
        made |= {"price": str(close.last), "day": close.day.isoformat()}
    return made


def _members(conn: psycopg.Connection, names: set[str], today: date) -> dict[str, list[str]]:
    from finbuzz.services.portfolio.groups import KNOWN

    found: dict[str, list[str]] = {}
    for index in sorted({g.index for g in KNOWN.values() if g.index}) if names else ():
        for row in reading.members(conn, "index_history", index, today):
            if row["symbol"] in names and today <= row["known_to"] + LIST_LASTS:
                found.setdefault(row["symbol"], []).append(index)
    return found


def _dates(
    conn: psycopg.Connection, symbols: list[str], today: date, mine: RiskLimits | None
) -> Dates:  # fmt: skip
    until = today + timedelta(max(LOOK_AHEAD, mine.event_days if mine else 0))
    packets = reading.packets(conn, today)
    files = conn.execute(
        "SELECT first_day, last_day FROM market.files WHERE status = 'read' AND kind = %s "
        "AND first_day <= %s AND last_day >= %s",
        (LIST, until, today),
    ).fetchall()
    days = (today + timedelta(n) for n in range((until - today).days + 1))
    missing = tuple(
        d for d in days if d.weekday() < 5
        and not (packets and packets.first <= d <= packets.up_to + AHEAD)
        and not any(f["first_day"] <= d <= f["last_day"] for f in files)
    )  # fmt: skip
    found = reading.events(conn, "IN", today, until, symbols, None) if symbols else []
    return Dates(tuple(found), until, missing)

"""Dates of companies: from the files the user saved, from the price source for what already
happened, and from the SEC for US shares. Days nobody could answer for are named."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import psycopg

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import Database
from finbuzz.data import reading
from finbuzz.data.asking import Desk, Want, as_gap
from finbuzz.data.contracts import DataGap, Event, Listed, Market
from finbuzz.data.order import COMES
from finbuzz.data.renames import Renames, Span

FILINGS_EVERY = timedelta(days=1)
LIST = "company events"
"""The saved file that names all companies' results and meetings of a period."""
SUNDAY = 6
MOST_HOLES = 3
SOON = 6
"""The next seven days, today among them."""
AHEAD = timedelta(30)
"""How far the daily lists look. Few companies name a date earlier than that."""
SAVE_IT = f"The dates come with NSE's daily packet. {COMES}"
STILL_OPEN = (
    "The dates ahead are those companies have told NSE so far, up to its list of {:%d %b %Y}. A "
    "results day is often named only one or two weeks before, so more will come."
)


class Dates:
    def __init__(
        self, db: Database, desk: Desk, ref: Callable[..., SourceRef], actions: Callable
    ) -> None:
        self._db, self._desk, self._ref, self._actions = db, desk, ref, actions

    def events(
        self, start: date, end: date, symbols: list[str] | None, market: Market,
        known_on: date | None, as_far: bool = False,
    ) -> Listed:  # fmt: skip
        notes: list[str] = []
        gaps: list[DataGap] = []
        seen = min(known_on or date.today(), date.today())
        packets = self._packets(market, seen)
        missing = self._unlisted(start, end, market, seen, packets)
        if market == "US":
            self._filings(symbols, start, notes, gaps)
        with self._db.shared() as conn:
            found = self._saved(conn, market, start, end, symbols, known_on)
        if symbols and start <= date.today():
            found = found + self._paid(symbols, start, end, market, known_on, found, notes, gaps)
        # Prices and filings tell only what already happened, and only of the shares asked for.
        unknown = missing and (gaps or not symbols or missing[-1] > seen)
        if not found and unknown and not (as_far and _begins(missing, max(start, seen))):
            text = f"nobody could say what happens from {start:%d %b %Y} to {end:%d %b %Y}"
            raise gaps[0] if gaps else DataGap("no_events", f"{text}. {SAVE_IT}")
        if missing and (market == "IN" or missing[-1] > seen):
            notes.insert(0, _unknown(missing, market))
        if packets and end > packets.up_to:
            notes.append(STILL_OPEN.format(packets.up_to))
        return Listed(sorted(found, key=lambda e: (e.day, e.symbol)), dict.fromkeys(notes))

    def _filings(
        self, symbols: list[str] | None, start: date, notes: list[str], gaps: list[DataGap]
    ) -> None:
        """The SEC names what was filed, never what is to come."""
        if not symbols or start > date.today():
            gaps.append(DataGap("no_events", "no source names coming dates of US companies, nor "
                                "those of all companies at once"))  # fmt: skip
            return
        since = datetime.now(UTC) - FILINGS_EVERY
        replies = self._desk.get({Want("sec", "filings", "US", s): since for s in symbols})
        for want, reply in replies.items():
            if not reply.ok:
                gap = as_gap(f"there are no filings of {want.key}", {"sec": reply})
                gaps.append(gap)
                notes.append(f"{gap.reason}.")

    def _packets(self, market: Market, seen: date) -> reading.Covered | None:
        """The days whose daily packet we hold without a hole."""
        if market != "IN":
            return None
        with self._db.shared() as conn:
            return reading.packets(conn, seen)

    def _unlisted(
        self, start: date, end: date, market: Market, seen: date, packets: reading.Covered | None
    ) -> list[date]:
        """The days no list holds. Sundays do not count."""
        with self._db.shared() as conn:
            lists = conn.execute(
                "SELECT first_day, last_day FROM market.files WHERE status = 'read' "
                "AND kind = %s AND %s = 'IN' AND first_day <= %s AND last_day >= %s "
                "AND (at AT TIME ZONE 'Asia/Kolkata')::date <= %s",
                (LIST, market, end, start, seen),
            ).fetchall()
        days = (start + timedelta(n) for n in range((end - start).days + 1))
        return [
            d for d in days if d.weekday() != SUNDAY
            and not (packets and packets.first <= d <= packets.up_to + AHEAD)
            and not any(r["first_day"] <= d <= r["last_day"] for r in lists)
        ]  # fmt: skip

    def _saved(
        self, conn: psycopg.Connection, market: Market, start: date, end: date,
        symbols: list[str] | None, known_on: date | None,
    ) -> list[Event]:  # fmt: skip
        """The files hold a share under the name of each day; the answer has the name asked for."""
        spans: list[tuple[str, Span]] = [(s, Span(s, None, None)) for s in symbols or ()]
        if symbols and market == "IN":
            renames = Renames(conn, symbols)
            spans = [(s, n) for s in symbols for n in renames.spans(s)]
        names = None if symbols is None else sorted({n.name for _, n in spans})
        parts = ("kind", "day", "title", "symbol", "detail", "known_on")
        found = []
        for r in reading.events(conn, market, start, end, names, known_on):
            for symbol in [r["symbol"]] if symbols is None else [
                s for s, n in spans if n.name == r["symbol"] and n.holds(r["day"])
            ]:  # fmt: skip
                source = self._ref(r["source"], "events", r["received_at"])
                found.append(Event(**{**{k: r[k] for k in parts}, "symbol": symbol}, source=source))
        return found

    def _paid(
        self, symbols: list[str], start: date, end: date, market: Market, known_on: date | None,
        held: list[Event], notes: list[str], gaps: list[DataGap],
    ) -> list[Event]:  # fmt: skip
        """Dividends and splits that already happened, from the price source. A board meeting on
        the same day is something else."""
        known = {(e.symbol, e.day, _sort(e.kind)) for e in held}
        made = []
        for symbol in symbols:
            try:
                acts = self._actions(symbol, market=market, known_on=known_on)
            except DataGap as gap:
                gaps.append(gap)
                notes.append(f"Splits and dividends of {symbol} are not known: {gap.reason}.")
                continue
            notes += acts.notes
            made += [
                Event(kind=a.kind, day=a.ex_day, symbol=symbol, known_on=None, source=a.source,
                      title=f"{a.kind} of {a.value:g}")
                for a in acts if start <= a.ex_day <= end
                and (symbol, a.ex_day, _sort(a.kind)) not in known
            ]  # fmt: skip
        return made


def _begins(missing: list[date], soon: date) -> bool:
    """The lists hold the next days, and only later ones are missing."""
    return missing[0] > soon + timedelta(SOON)


def _sort(kind: str) -> str:
    return "shares" if kind in reading.SHARES else kind


def _unknown(missing: list[date], market: Market) -> str:
    if market == "US":
        return "No source names coming dates of US companies, only what was filed or paid."
    holes: list[list[date]] = []
    for day in missing:
        if holes and (day - holes[-1][1]).days <= 1 + (day.weekday() == 0):
            holes[-1][1] = day
        else:
            holes.append([day, day])
    named = [f"{a:%d %b %Y} to {b:%d %b %Y}" if a != b else f"{a:%d %b %Y}" for a, b in holes]
    more = f" and {len(named) - MOST_HOLES} more times" if len(named) > MOST_HOLES else ""
    return (
        f"No list of company dates is there for {', '.join(named[:MOST_HOLES])}{more}, so there "
        f"may be more. {SAVE_IT}."
    )

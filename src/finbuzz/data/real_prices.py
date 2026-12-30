"""The real price of every Indian share on every day, and what old prices must be corrected by.

The level comes from the exchange's own files where they are held; the days between are Yahoo's,
lifted to that level. `corrections` decides about each split, bonus, rights issue and demerger.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import NamedTuple

import psycopg

from finbuzz.data import archive, reading
from finbuzz.data.adjust import adjust
from finbuzz.data.contracts import BESIDE, Bar
from finbuzz.data.corrections import SAID, Decided, Said, Step, decide, is_whole, real_dividends
from finbuzz.data.papers import Line, Paper
from finbuzz.data.purposes import rights_of

EXCHANGE, CHECK = "nse_files", "yahoo"
GONE = 60
"""So many files in a row without a share, and it counts as gone. Of the shares that were away for
60 files in 2024 to 2026, 74 never came back and 40 did, most of them after a suspension."""
YAHOO_AFTER = timedelta(10)


class End(NamedTuple):
    """Merged, delisted or suspended: the files do not say which."""

    last: date
    """The last day of trading."""
    first_without: date
    known: date
    """The day of the file with which it counted as gone."""


class Real(NamedTuple):
    line: Line
    decided: Decided
    held: frozenset[date]
    """The days that are the exchange's own."""
    end: End | None
    at: dict[str, datetime]
    """When the newest part of each source came."""
    told: dict[str, dict[date, float]]
    """The dividends as each source gives them."""
    unpaid: tuple[date, ...]
    """Dividends that the exchange names without an amount."""

    def ended(self, seen: date) -> End | None:
        """As somebody knew it on that day."""
        return self.end if self.end and self.end.known <= seen else None

    def rows(self, start: date, end: date) -> list[Bar]:
        return [b for b in self.decided.rows if start <= b.day <= end]

    def corrected(self, rows: list[Bar], seen: date) -> list[Bar]:
        found = [(self._kind(s) in BESIDE, (s.day, s.factor)) for s in self.decided.steps]
        shares, beside = ([step for apart, step in found if apart is part]
                          for part in (False, True))  # fmt: skip
        return adjust(rows, shares, seen, beside)

    def doubt(self, rows: list[Bar], seen: date) -> str:
        """Why these rows cannot be corrected."""
        return next((d.text for d in self.decided.doubts if rows[0].day < d.day <= seen), "")

    def notes(self, rows: list[Bar], seen: date) -> list[str]:
        said = [n.text for n in self.decided.notes if rows[0].day < n.day <= seen]
        if end := self.ended(seen):
            said.append(f"Its last day of trading was {end.last:%d %b %Y}. The {GONE} files of the "
                        "exchange after it do not name it, so it counts as gone: merged, delisted "
                        "or suspended.")  # fmt: skip
        return [*said, *self.line.apart]

    def actions(self, seen: date) -> list[dict]:
        """In the form of the table, oldest first."""
        made = [self._row(s) for s in self.decided.steps]
        made += [{**self._row(d.step), "note": d.text} for d in self.decided.doubts if d.step]
        paid = real_dividends(self.told[EXCHANGE], self.told[CHECK], self.decided)
        for day, (value, sources, note) in paid.items():
            made.append(self._about("dividend", day, value, sources, note))
        if end := self.ended(seen):
            last = self.decided.rows[-1].close
            made.append(self._about("end", end.first_without, last, (EXCHANGE,), ""))
        made = [a for a in made if a["ex_day"] <= seen]
        return sorted(made, key=lambda a: (a["ex_day"], a["kind"]))

    def missing(self, seen: date) -> list[str]:
        """What a holder was paid and nobody says how much."""
        paid = real_dividends(self.told[EXCHANGE], self.told[CHECK], self.decided)
        return [f"A dividend of {day:%d %b %Y} is not counted: NSE's list does not say how much, "
                "and no other source names it." for day in self.unpaid
                if day <= seen and not any(abs((d - day).days) <= 5 for d in paid)]  # fmt: skip

    def _kind(self, step: Step) -> str:
        kind = {"scheme": "demerger", "capital_reduction": "split"}.get(step.kind, step.kind)
        fewer = step.factor < 1 and kind in BESIDE
        return "split" if fewer or (kind == "unnamed" and is_whole(step.factor)) else kind

    def _row(self, step: Step) -> dict:
        return self._about(self._kind(step), step.day, step.factor, step.sources, step.note)

    def _about(
        self, kind: str, day: date, value: float, sources: tuple[str, ...], note: str
    ) -> dict:
        others = [{"source": s, "received_at": self.at[s]} for s in sources[1:] if s in self.at]
        return {
            "kind": kind, "ex_day": day, "value": value, "note": note, "source": sources[0],
            "received_at": self.at.get(sources[0], max(self.at.values())), "others": others,
        }  # fmt: skip


def look(conn: psycopg.Connection, symbols: Iterable[str], start: date) -> dict[str, Real]:
    """Only for shares of which the archive holds a day since `start`. All that is known today is
    read, because Yahoo's old prices are corrected for all that happened up to today; the caller
    leaves out what was not known on the day it stands on."""
    symbols, today = list(symbols), date.today()
    days = archive.days(conn)
    if not symbols or not days or days[-1] < start:
        return {}
    lines = archive.lines(conn, symbols, days)
    ours = archive.prices(conn, lines, start, today)
    mine = [s for s in symbols if s in ours]
    if not mine:
        return {}
    theirs = reading.prices(conn, CHECK, "IN", mine, start, today, None)
    came = reading.last_days(conn, CHECK, "IN", mine)
    at = archive.newest(conn)
    acts = _actions(conn, mine, lines, start)
    events = _events(conn, mine, lines, start)
    made = {}
    for symbol in mine:
        said = [Said(a["ex_day"], a["kind"], a["value"], a["source"]) for a in acts[symbol]
                if a["kind"] in reading.SHARES]  # fmt: skip
        said += [Said(e["day"], e["kind"], None, EXCHANGE, rights_of(e["title"]))
                 for e in events[symbol] if e["kind"] in SAID]  # fmt: skip
        paid = {source: {a["ex_day"]: a["value"] for a in acts[symbol]
                         if (a["source"], a["kind"]) == (source, "dividend")}
                for source in (EXCHANGE, CHECK)}  # fmt: skip
        no_amount = tuple(sorted({e["day"] for e in events[symbol] if e["kind"] == "dividend"}
                                 - paid[EXCHANGE].keys()))  # fmt: skip
        decided = decide(ours[symbol], theirs.get(symbol, []), said, symbol)
        made[symbol] = Real(
            lines[symbol], decided, frozenset(b.day for b in ours[symbol]),
            _ended(lines[symbol], days, came.get(symbol)),
            {EXCHANGE: at, **({CHECK: came[symbol][1]} if symbol in came else {})}, paid, no_amount,
        )  # fmt: skip
    return made


def _ended(line: Line, days: list[date], yahoo: tuple[date, datetime] | None) -> End | None:
    """Of a share that is in none of the newer files, and has no newer price at Yahoo."""
    after = [d for d in days if d > line.last]
    if len(after) < GONE or (yahoo and yahoo[0] > line.last + YAHOO_AFTER):
        return None
    return End(line.last, after[0], after[GONE - 1])


def _named_on(line: Line, day: date) -> str:
    """What the share was called on that day, also between two days we hold."""

    def apart(p: Paper) -> int:
        return max((p.first - day).days, (day - p.last).days, 0)

    return min(line.papers, key=apart).symbol


def _actions(
    conn: psycopg.Connection, symbols: list[str], lines: dict[str, Line], start: date
) -> dict[str, list[dict]]:
    """The exchange's rows under the name of their day, Yahoo's under the name of today."""
    whose = _whose(symbols, lines)
    rows = conn.execute(
        "SELECT source, symbol, kind, ex_day, value, received_at FROM market.actions "
        "WHERE market = 'IN' AND symbol = ANY(%s) AND source = ANY(%s) AND ex_day >= %s "
        "AND replaced_at IS NULL ORDER BY ex_day, source, kind",
        (sorted(whose), [EXCHANGE, CHECK], start),
    ).fetchall()
    made: dict[str, list[dict]] = {s: [] for s in symbols}
    for r in rows:
        for symbol in whose[r["symbol"]]:
            name = symbol if r["source"] == CHECK else _named_on(lines[symbol], r["ex_day"])
            if name == r["symbol"]:
                made[symbol].append(r)
    return made


def _events(
    conn: psycopg.Connection, symbols: list[str], lines: dict[str, Line], start: date
) -> dict[str, list[dict]]:
    whose = _whose(symbols, lines)
    rows = conn.execute(
        "SELECT symbol, kind, day, title FROM market.events WHERE (source, market) = (%s, 'IN') "
        "AND symbol = ANY(%s) AND kind = ANY(%s) AND day >= %s ORDER BY day",
        (EXCHANGE, sorted(whose), [*SAID, "dividend"], start),
    ).fetchall()
    made: dict[str, list[dict]] = {s: [] for s in symbols}
    for r in rows:
        for symbol in whose[r["symbol"]]:
            if _named_on(lines[symbol], r["day"]) == r["symbol"]:
                made[symbol].append(r)
    return made


def _whose(symbols: list[str], lines: dict[str, Line]) -> dict[str, set[str]]:
    made: dict[str, set[str]] = {}
    for symbol in symbols:
        for name in {symbol, *(p.symbol for p in lines[symbol].papers)}:
            made.setdefault(name, set()).add(symbol)
    return made

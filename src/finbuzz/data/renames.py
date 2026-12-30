"""Which company an Indian symbol meant on a day. A name that one company gave up can later belong
to another, so every name counts only for its own days."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import NamedTuple

import psycopg

from finbuzz.data.contracts import DataGap

MOST_STEPS = 6
# The old name can still be in the exchange's files for some days.
SETTLES = timedelta(10)


class Span(NamedTuple):
    """The share had this name from `since` up to the day before `until`."""

    name: str
    since: date | None
    until: date | None

    def holds(self, day: date) -> bool:
        return (self.since is None or day >= self.since) and (
            self.until is None or day < self.until
        )


class Renames:
    def __init__(self, conn: psycopg.Connection, symbols: Iterable[str]) -> None:
        rows = conn.execute("SELECT old, new, day FROM market.renames ORDER BY day").fetchall()
        self._out: dict[str, list[tuple[date, str]]] = {}
        self._into: dict[str, list[tuple[date, str]]] = {}
        for r in rows:
            self._out.setdefault(r["old"], []).append((r["day"], r["new"]))
            self._into.setdefault(r["new"], []).append((r["day"], r["old"]))
        given_up = [s for s in symbols if s in self._out]
        self._listed, self._traded, self._known = {}, {}, set()
        if not given_up:
            return
        for r in conn.execute(
            # An entry shows a second company only if it came after the change of the name and is
            # not the same security as the new name.
            "SELECT symbol, max(listed_on) AS listed, bool_or((source IN ('yahoo', "
            "'index_history') OR name <> symbol) AND NOT EXISTS (SELECT 1 FROM market.renames r "
            "LEFT JOIN market.instruments n ON n.market = 'IN' AND n.symbol = r.new "
            "WHERE r.old = i.symbol AND (r.day >= i.received_at::date "
            "OR (n.isin <> '' AND n.isin = i.isin)))) AS known FROM market.instruments i "
            "WHERE market = 'IN' AND symbol = ANY(%s) GROUP BY symbol",
            (given_up,),
        ):
            self._listed[r["symbol"]] = r["listed"]
            if r["known"]:
                self._known.add(r["symbol"])
        for r in conn.execute(
            "SELECT symbol, max(day) AS day FROM market.prices WHERE source = 'nse_files' "
            "AND market = 'IN' AND symbol = ANY(%s) GROUP BY symbol",
            (given_up,),
        ):
            self._traded[r["symbol"]] = r["day"]

    def today(self, symbol: str, on: date) -> tuple[str, date | None]:
        """The name that the share called `symbol` on that day has now, and since when. Raises
        when two companies had the name and it cannot be told which one is meant."""
        since = None
        for _ in range(MOST_STEPS):
            left = self._out.get(symbol, [])
            later = next(((day, new) for day, new in left if day > on), None)
            if later is None:
                if not left or self._taken_again(symbol, *left[-1]):
                    break
                later = left[-1]
            since, symbol = later
            on = max(on, since)
        return symbol, since

    def _taken_again(self, symbol: str, day: date, new: str) -> bool:
        listed, traded = self._listed.get(symbol), self._traded.get(symbol)
        if (listed and listed > day) or (traded and traded > day + SETTLES):
            return True
        if symbol in self._known and not listed:
            raise DataGap(
                "two_companies",
                f"{symbol} became {new} on {day:%d %b %Y}, and something else may trade as "
                f"{symbol} now. Ask for {new}. The exchange's list of listed shares, "
                "which Finbuzz fetches once a week, shows since when each one trades",
            )
        return False

    def spans(self, symbol: str) -> list[Span]:
        """Every name this share had, newest first."""
        made: list[Span] = []
        until: date | None = None
        for _ in range(MOST_STEPS):
            before = [(d, old) for d, old in self._into.get(symbol, []) if not until or d < until]
            # Without an earlier name, the name may have been another company's first.
            others = [d for d, _ in self._out.get(symbol, []) if d != until
                      and (not until or d < until)]  # fmt: skip
            since = before[-1][0] if before else max(others, default=None)
            made.append(Span(symbol, since, until))
            if not before:
                break
            until, symbol = before[-1]
        return made

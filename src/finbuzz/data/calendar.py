"""Trading days: days that had prices, then a list of holidays. Never guessed."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

from finbuzz.core.db import Database
from finbuzz.data import reading, rulebook
from finbuzz.data.contracts import DataGap, Listed, Market
from finbuzz.data.order import settled

HOLIDAYS, EXTRA = "calendar.{}.holidays", "calendar.{}.extra_days"
# The index whose prices show on which days the market was open.
SHOWS = {"IN": "NIFTY50", "US": "SP500", "FX": "USDINR", "GLOBAL": "GOLD"}
MOST_CLOSED = 4
"""Weekdays in a row on which a market we read was closed at most (New York, September 2001)."""
LOOKS_ON = timedelta(10)
"""So far after the last day asked for, a price still proves that days before it were closed."""


def trading_days(
    db: Database, many_bars: Callable, start: date, end: date, market: Market
) -> Listed:
    days = [start + timedelta(n) for n in range((end - start).days + 1)]
    if market == "CRYPTO" or not days:
        return Listed(days)
    with db.shared() as conn:
        special, listed, unsure = _listed(reading.special_days(conn, market), market)
    past, _ = settled(market, min(end + LOOKS_ON, date.today()), datetime.now(UTC))
    rows: tuple = ()
    gap: DataGap | None = None
    if start <= past:
        bars, gaps = many_bars([SHOWS[market]], start, past, market=market)
        gap = gaps.get(SHOWS[market])
        rows = () if gap else bars[SHOWS[market]].rows
    traded = {r.day for r in rows}
    # Days with prices are proof. For all others the list must speak.
    by_list = _unproven(days, sorted(traded), listed) & set(days)
    unknown = sorted(d for d in by_list if d.weekday() < 5 and d.year not in listed)
    if unknown:
        if gap:
            raise gap
        raise DataGap(
            "no_holiday_list",
            f"the market holidays from {unknown[0]:%d %b %Y} on are not known. The exchange "
            "names them in December of the year before",
        )
    found = [d for d in days
             if d in traded or (d in by_list and special.get(d, d.weekday() < 5))]  # fmt: skip
    filled = [d for d in found if d in by_list and d <= past]
    return Listed(found, _notes(filled, by_list, unsure, market))


def _unproven(days: list[date], traded: list[date], listed: set[int]) -> set[date]:
    """Days after the last price, before the first one, and in holes that no holiday explains."""
    if not traded:
        return set(days)
    early = {d for d in days if d < traded[0]}
    if _weekdays(early) <= MOST_CLOSED:
        early = {d for d in early if d.year in listed}
    found = early | {d for d in days if d > traded[-1]}
    for a, b in pairwise(traded):
        hole = {a + timedelta(n) for n in range(1, (b - a).days)}
        if _weekdays(hole) > MOST_CLOSED:
            found |= hole
    return found


def _weekdays(days: set[date]) -> int:
    return sum(d.weekday() < 5 for d in days)


def _notes(filled: list[date], by_list: set[date], unsure: set[int], market: str) -> list[str]:
    """`filled`: open days of the past that have no price."""
    said = []
    if filled:
        said.append(
            f"The prices of {SHOWS[market]} do not cover {len(filled)} days from "
            f"{filled[0]:%d %b %Y} on. There the list of holidays was used."
        )
    if years := sorted({d.year for d in by_list} & unsure):
        said.append(
            f"The holidays of {', '.join(map(str, years))} are not yet compared with the "
            "exchange's own list."
        )
    return said


def _listed(saved: dict[date, bool], market: str) -> tuple[dict[date, bool], set[int], set[int]]:
    """Days that differ from "open on weekdays", the years they are complete for, and the years
    nobody has checked. What the user saved counts before the rule book."""
    special: dict[date, bool] = {}
    own = {d.year for d, is_open in saved.items() if not is_open}
    years, unsure = set(own), set()
    for name, is_open in ((HOLIDAYS, False), (EXTRA, True)):
        try:
            rules = rulebook.history(name.format(market.lower()))
        except DataGap:
            continue
        for rule in rules:
            special |= {date.fromisoformat(d): is_open for d in rule.value}
            if not is_open:
                years.add(rule.start.year)
            if not rule.verified:
                unsure.add(rule.start.year)
    return special | saved, years, unsure - own

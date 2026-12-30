"""Runs an original screener, unchanged, on Finbuzz's own prices.

Some originals count trading days with the calendar of New York and refuse an Indian session on an
American holiday. They use dates only to count days, so each trading day gets the name of a New
York session before the script starts, and its real date again in the result.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from functools import cache

import pandas_market_calendars

from finbuzz import upstream
from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.screens.common import World

LAST = date(2025, 12, 31)
"""A New York session that is over. The newest day of every run gets this name."""
SECONDS = 300
FILES = upstream.IN
"""Where a script finds the files it is given."""


@cache
def _sessions() -> list[str]:
    held = pandas_market_calendars.get_calendar("NYSE").valid_days("2015-01-01", LAST)
    return [f"{d:%Y-%m-%d}" for d in held]


class Names:
    """Real trading days and the names they get, one for one and in the same order."""

    def __init__(self, world: World) -> None:
        days = sorted({r.day for b in world.bars.values() for r in b.rows})
        names = _sessions()[-len(days) :]
        self._to = dict(zip(days, names, strict=True))
        self._back = dict(zip(names, days, strict=True))
        self.last = names[-1]

    def rows(self, bars: Bars) -> list[dict]:
        return rows(bars, self._to)

    def real(self, name: str | None) -> date | None:
        return self._back.get(name or "")


def rows(bars: Bars, names: Mapping[date, str] | None = None) -> list[dict]:
    return [
        {"date": names[r.day] if names else r.day.isoformat(), "open": r.open, "high": r.high,
         "low": r.low, "close": r.close, "volume": r.volume}
        for r in bars.rows
    ]  # fmt: skip


def report(
    skill: str, script: str, args: Sequence[str], files: Mapping[str, object], *,
    replies: Sequence[dict] | None = None, starts: str = "", codes: Sequence[int] = (0,),
    seconds: float = SECONDS,
) -> dict:  # fmt: skip
    """The JSON report the script writes. A run that failed or missed data gives no result."""
    made = written(skill, script, [*args, "--output-dir", "."], files, replies=replies,
                   codes=codes, seconds=seconds)  # fmt: skip
    return read(made, starts)


def read(made: Mapping[str, bytes], starts: str) -> dict:
    for name, content in sorted(made.items()):
        if name.endswith(".json") and name.rsplit("/", 1)[-1].startswith(starts):
            return json.loads(content)
    raise DataGap("original_failed", "the original script wrote no result")


def written(
    skill: str, script: str, args: Sequence[str], files: Mapping[str, object], *,
    replies: Sequence[dict] | None = None, codes: Sequence[int] = (0,), seconds: float = SECONDS,
    begin: Mapping[str, bytes] | None = None,
) -> dict[str, bytes]:  # fmt: skip
    """Every file the script wrote. `begin` are files it finds in its folder and may change."""
    return done(skill, script, args, files, replies=replies, codes=codes, seconds=seconds,
                begin=begin).files  # fmt: skip


def done(
    skill: str, script: str, args: Sequence[str], files: Mapping[str, object], *,
    replies: Sequence[dict] | None = None, codes: Sequence[int] = (0,), seconds: float = SECONDS,
    begin: Mapping[str, bytes] | None = None,
) -> upstream.Done:  # fmt: skip
    """The files and also what the script said while it worked."""
    given = {name: json.dumps(held, allow_nan=False).encode() for name, held in files.items()}
    try:
        ran = upstream.run(skill, script, args, given, replies, timeout=seconds,
                           begin=begin)  # fmt: skip
    except upstream.NotHere:
        raise DataGap(
            "no_original", "the original skills are not on this computer, and this screen runs them"
        ) from None
    if ran.code not in codes:
        why = ran.reason or ran.stderr.strip()[-200:] or "no reason given"
        raise DataGap("original_failed", f"the original script did not finish: {why}")
    if ran.unanswered:
        raise DataGap("original_asked_more", "the original script asked for data it did not get")
    return ran


FMP = "https://financialmodelingprep.com/stable"
YEAR_DAYS = 252


def quote(alias: str, bars: Bars) -> dict:
    """What the original expects as the quote of a share, made from its daily prices."""
    year, recent = bars.rows[-YEAR_DAYS:], bars.rows[-50:]
    return {
        "symbol": alias, "name": alias, "price": bars.last.close, "volume": bars.last.volume,
        "avgVolume": sum(r.volume for r in recent) / len(recent),
        "yearHigh": max(r.high for r in year), "yearLow": min(r.low for r in year),
    }  # fmt: skip


def replies(held: Mapping[str, Bars]) -> list[dict]:
    """Prepared answers for an original that asks a paid American service for prices."""
    made = []
    for alias, bars in held.items():
        only = {"symbol": alias}
        history = [{"symbol": alias, **r} for r in reversed(rows(bars))]
        made += [
            {"url": f"{FMP}/quote", "params": only, "body": [quote(alias, bars)]},
            {"url": f"{FMP}/historical-price-eod/full", "params": only, "body": history},
        ]
    return made

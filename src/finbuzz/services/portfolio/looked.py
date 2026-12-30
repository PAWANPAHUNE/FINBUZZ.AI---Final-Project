"""What the data says about each share of a portfolio: price, kind, sector and indexes."""

from __future__ import annotations

from datetime import date, timedelta

from finbuzz.data.contracts import Bars, DataGap, Instrument
from finbuzz.services.kit import Context
from finbuzz.services.portfolio import groups
from finbuzz.services.priced import priced_only
from finbuzz.services.risk.common import RECENT_DAYS
from finbuzz.services.saving import local_day


def look(ctx: Context, symbols: list[str], market: str, on: date | None = None) -> dict:
    """Price, kind and industry of each, saved once so that a run that goes on sees the same."""
    known: dict[str, Instrument] = {}
    for symbol in symbols:
        try:
            known[symbol] = ctx.data.instrument(symbol, market)
        except DataGap:
            continue
    bars, gaps = _prices(ctx, symbols, known, on, market)
    member = _members(ctx, set(symbols), market, on)
    made = {}
    for symbol in symbols:
        about, line = known.get(symbol), bars.get(symbol)
        made[symbol] = {
            **({"kind": about.kind, "name": about.name, "sector": about.sector,
                "industry": about.industry,
                "basis": f"{about.source.provider}, {about.source.retrieved_at:%d %b %Y}"}
               if about else {}),
            **({"price": str(line.last.close), "day": line.last.day.isoformat(),
                "notes": [f"{symbol}: {n}" for n in line.notes]}
               if line else {"gap": gaps[symbol].reason if symbol in gaps else "no price"}),
            "indexes": member.get(symbol, []),
        }  # fmt: skip
    return made


def _prices(
    ctx: Context, symbols: list[str], known: dict[str, Instrument], on: date | None, market: str
) -> tuple[dict[str, Bars], dict[str, DataGap]]:
    since = (on or local_day(market)) - timedelta(RECENT_DAYS)
    funds = [s for s in symbols if s in known and known[s].kind == "fund"]
    others = [s for s in symbols if s not in funds]
    bars, gaps = ctx.data.many_bars(others, since, on, market=market, adjusted=False) \
        if others else ({}, {})  # fmt: skip
    for symbol in funds:
        try:
            bars[symbol] = ctx.data.nav(symbol, since, on)
        except DataGap as gap:
            gaps[symbol] = gap
    return priced_only(bars, gaps)


def _members(
    ctx: Context, symbols: set[str], market: str, on: date | None
) -> dict[str, list[str]]:  # fmt: skip
    """Index lists prove that a share belongs. Not having one only means less is proven."""
    found: dict[str, list[str]] = {}
    for index in sorted({g.index for g in groups.KNOWN.values() if g.index}):
        try:
            inside = ctx.data.members(index, on) if market == "IN" else []
        except DataGap:
            continue
        for symbol in {i.symbol for i in inside} & symbols:
            found.setdefault(symbol, []).append(index)
    return found

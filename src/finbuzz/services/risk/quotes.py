"""Is this a real share, and is the price near the market? Asked before a trade."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from finbuzz.data.contracts import DataGap
from finbuzz.finance.money import far_away
from finbuzz.services import saved
from finbuzz.services.kit import Context
from finbuzz.services.risk.common import RECENT_DAYS
from finbuzz.services.saving import local_day

NEAR_DAYS = 5
FAR = Decimal(20)
"""Percent, where there is no rule on price bands. Our own choice."""
SHARE_BANDS = "circuit.share_bands"
BANDS = (
    "Price bands: on most days an Indian share can trade only within 2, 5, 10 or 20 percent of "
    "the last close. An order outside is refused, and once the band is reached you may find "
    "nobody to trade with, so a stop may not get you out. Shares with futures and options have "
    "moving bands."
)


@dataclass(frozen=True)
class Quote:
    """A share as the data knows it. `problem` says why its price cannot be relied on."""

    symbol: str
    known: bool
    last: Decimal | None = None
    day: date | None = None
    problem: str = ""
    needs_price: bool = False
    """A price typed by the user settles it."""
    typed: bool = False


def name(ctx: Context, symbol: str, market: str) -> str | None:
    """The present name of a share, or None when nobody knows it."""
    try:
        return ctx.data.instrument(symbol, market).symbol
    except DataGap:
        return None


def quote(
    ctx: Context, symbol: str, market: str, day: date, fresh: date | None = None,
    typed: Mapping[str, Decimal] | None = None, widest: Decimal | None = None,
) -> Quote:  # fmt: skip
    """`fresh`: the day a close must be from to be the price now, or None without a calendar.
    `typed`: prices of now from the user, for a share whose last close is older."""
    found = name(ctx, symbol, market)
    if found is None:
        return Quote(symbol, False, problem=f"no share called {symbol} is known")
    try:
        bars = ctx.data.bars(found, day - timedelta(RECENT_DAYS), market=market)
        bar = bars.last
    except DataGap as gap:
        return Quote(found, True, problem=f"there is no price of {found}: {gap.reason}")
    if not math.isfinite(bar.close) or bar.close <= 0:
        return Quote(found, True, problem=f"there is no price of {found} on {bar.day:%d %b}")
    last = Decimal(str(bar.close))
    held = bar.day >= fresh if fresh else (day - bar.day).days <= NEAR_DAYS
    # A split that nobody recorded can make the last close twice the price now.
    if held and bars.adjusted:
        return Quote(found, True, last, bar.day)
    now = (typed or {}).get(found, (typed or {}).get(symbol))
    if now is None:
        why = f"the price now of {found} is not known: its last close "
        why += "may miss a split or bonus" if held else f"is {(day - bar.day).days} days old"
        return Quote(found, True, last, bar.day, why, needs_price=True)
    if (away := far_away(now, last)) > (widest or FAR):
        why = f"the price you typed for {found} is {away:.0f}% from its last close"
        return Quote(found, True, now, day, why, typed=True)
    return Quote(found, True, now, day, typed=True)


def lot_of(ctx: Context, here: Quote, segment: str) -> int | None:
    """Units in one contract. The lot in the list of shares has no date, so it does not count."""
    if segment not in ("future", "option"):
        return 1
    today = local_day("IN")
    try:
        chain = ctx.data.chain(here.symbol)
    except DataGap:
        chain = None
    found = saved.lot(ctx, here.symbol, chain, None, today)
    return found.units if found else None


def widest_band(ctx: Context, market: str, day: date) -> tuple[Decimal | None, Decimal]:
    """The widest band any share has (None: not known) and the narrowest."""
    if market != "IN":
        return FAR, FAR
    try:
        found = [Decimal(str(v)) for v in ctx.data.rule(SHARE_BANDS, day).value]
        return max(found), min(found)
    except (DataGap, TypeError, ValueError, ArithmeticError):
        return None, Decimal(0)


def about_entry(
    entry: Decimal, last: Decimal, band: Decimal | None, widest: Decimal | None, of: str
) -> str:
    """Words for an entry that the exchange would refuse, or that may be a slip. "" when fine."""
    away = far_away(entry, last)
    if band is not None and away > band:
        return f"the entry{of} is {away:.1f}% from the last close, outside the band of {band:f}%"
    if band is None and widest is not None and away > widest:
        return f"the entry{of} is {away:.1f}% from the last close, outside every price band"
    return ""


def about_band(
    stop: Decimal | None, start: Decimal, band: Decimal | None, narrowest: Decimal, *,
    name: str = "", start_is: str = "the last close",
) -> list[str]:  # fmt: skip
    """Whether the stop can be reached within one day's price band, and when nobody knows it."""
    of = f" of {name}" if name else ""
    said = []
    if band is None:
        said.append(f"The price band{of}{' today' if name else ''} is not known. Look at the "
                    "exchange's page and enter it.")  # fmt: skip
    limit = narrowest if band is None else band
    if stop is not None and (away := far_away(stop, start)) > limit:
        said.append(f"The stop{of} is {away:.1f}% from {start_is}, so it "
                    f"{'can be' if band is None else 'is'} beyond the band of {limit:f}%. On such "
                    "a day the price may never reach it, and you may not get out there."
                    )  # fmt: skip
    return said

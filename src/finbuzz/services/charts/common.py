"""One share, one day, corrected prices: the start of everything in this lab."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.candles import candles, frame
from finbuzz.services.kit import Context, Given
from finbuzz.services.priced import corrected
from finbuzz.services.screens.common import last_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.unknown import pointed

SERVICE = "Chart & Swing Trading Lab"
__all__ = ["SERVICE", "OneShare", "Prices", "candles", "frame", "prices"]


class OneShare(Given):
    symbol: Symbol = Field(description="Exchange symbol of a share or index, such as INFY")
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    on: date | None = Field(
        None, description="The day to look from, without any later price. Empty: the last "
        "finished day",
    )  # fmt: skip


@dataclass
class Prices:
    symbol: str
    market: str
    day: date
    bars: Bars
    frame: pd.DataFrame
    notes: list[str] = field(default_factory=list)

    @property
    def currency(self) -> str:
        return self.bars.currency

    @property
    def last(self) -> float:
        return self.bars.last.close


def prices(ctx: Context, given: OneShare, sessions: int, least: int) -> Prices:
    day, notes = last_day(ctx, given.on, given.market)
    try:
        bars = corrected(ctx.data.bars(given.symbol, day - timedelta(sessions * 7 // 5 + 25), day,
                                       market=given.market, known_on=day))  # fmt: skip
    except DataGap as gap:
        raise pointed(gap) from None
    if bars.last.day != day:
        raise DataGap("no_price_that_day", f"{given.symbol} has no price on {day:%d %b %Y}. The "
                      f"last one is of {bars.last.day:%d %b %Y}", "stale")  # fmt: skip
    if len(bars.rows) < least:
        raise DataGap("short_history", f"only {len(bars.rows)} days of prices of {given.symbol} "
                      f"are known, and {least} are needed")  # fmt: skip
    return Prices(given.symbol, given.market, day, bars, frame(bars), [*notes, *bars.notes])

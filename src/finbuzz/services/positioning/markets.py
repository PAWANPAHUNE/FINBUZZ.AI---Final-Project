"""The markets with position reports, the price that stands for each, and world contracts."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal, NamedTuple

import yaml
from pydantic import Field

from finbuzz.data.contracts import DataGap, Market
from finbuzz.finance.crowds import Week, weeks
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.risk.common import recent
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

SERVICE = "Derivatives & Hedging Lab"
Place = Literal[
    "nifty50", "gold", "silver", "copper", "crude", "natgas", "dollar", "euro", "yen", "sp500",
    "nasdaq100", "ust10y", "bitcoin", "wheat", "corn", "soybean", "cotton", "sugar", "coffee",
]  # fmt: skip


class Watched(NamedTuple):
    title: str
    symbol: str = ""
    market: Market = "US"
    kind: Literal["future", "spot", "fund", "chosen", ""] = ""
    """What the price is: the future itself, the index or rate behind it, a fund on it, or one that
    the person chose."""
    flip: bool = False
    """The rate is quoted the other way round than the future."""


WATCHED: dict[str, Watched] = {
    "nifty50": Watched("Nifty 50", "NIFTY50", "IN", "spot"),
    "gold": Watched("Gold", "GOLD", "GLOBAL", "future"),
    "silver": Watched("Silver", "SILVER", "GLOBAL", "future"),
    "copper": Watched("Copper", "COPPER", "GLOBAL", "future"),
    "crude": Watched("Crude oil (WTI)", "CRUDE", "GLOBAL", "future"),
    "natgas": Watched("Natural gas", "NATGAS", "GLOBAL", "future"),
    "dollar": Watched("US dollar index", "DXY", "GLOBAL", "spot"),
    "euro": Watched("Euro", "EURUSD", "FX", "spot"),
    "yen": Watched("Japanese yen", "USDJPY", "FX", "spot", flip=True),
    "sp500": Watched("S&P 500", "SP500", "US", "spot"),
    "nasdaq100": Watched("Nasdaq 100", "NASDAQ100", "US", "spot"),
    "ust10y": Watched("US 10-year bond", "IEF", "US", "fund"),
    "bitcoin": Watched("Bitcoin", "BTC-USD", "CRYPTO", "spot"),
    "wheat": Watched("Wheat", "WEAT", "US", "fund"),
    "corn": Watched("Corn", "CORN", "US", "fund"),
    "soybean": Watched("Soybeans", "SOYB", "US", "fund"),
    "sugar": Watched("Sugar", "CANE", "US", "fund"),
    "cotton": Watched("Cotton"),
    "coffee": Watched("Coffee"),
}
WORLD = tuple(name for name in WATCHED if name != "nifty50")
KINDS = {
    "future": "The price is that of the nearest contract. Where one contract ends and the next "
    "begins it can jump, which is no real move.",
    "spot": "The price is that of the index or rate behind the future. The future trades a little "
    "above or below it, so move a stop by that difference.",
    "fund": "The price is that of a US fund on this market. It follows the future only roughly, so "
    "its price is no stop for a contract.",
    "chosen": "You chose another price to stand for this market. Whether it follows the market is "
    "not checked, and it is no stop for a contract.",
}


class Contract(NamedTuple):
    title: str
    size: Decimal
    tick: Decimal
    exchange: str
    source: str

    @property
    def bond(self) -> bool:
        return "Treasury" in self.title


CONTRACTS: dict[str, Contract] = {
    name: Contract(title, Decimal(size), Decimal(tick), exchange, page)
    for name, (title, size, tick, exchange, page) in yaml.safe_load(
        Path(__file__).with_name("contracts.yaml").read_text()
    ).items()
}


def written(price: float) -> str:
    """A price with all its decimals: a yen future at 0.0063452 is not 0.01."""
    if abs(price) >= 1000 or price == round(price, 2):
        return show(price)
    return f"{price:.7g}"


class PriceOf(Given):
    """Which price to read: that of a market, or another one that the person names."""

    symbol: Symbol | None = Field(
        None, description="Another price to read instead, such as RELIANCE or a fund. Needed for "
        "cotton and coffee"
    )  # fmt: skip
    exchange: Literal["IN", "US"] = Field("IN", description="Where that other price trades")
    on: date | None = Field(
        None, description="Look back: only what was known on this day counts. Empty: today"
    )

    def day(self) -> date:
        today = local_day("IN")
        if self.on and self.on > today:
            raise CannotDo("the day to look back to is still ahead")
        return self.on or today


class Daily(NamedTuple):
    day: date
    open: float
    high: float
    low: float
    close: float


class Prices(NamedTuple):
    title: str
    symbol: str
    market: Market
    kind: str
    days: list[Daily]

    def weeks(self, today: date) -> list[Week]:
        return weeks(self.days, today, rests=self.market != "CRYPTO")

    def notes(self, today: date | None = None) -> list[str]:
        made = [KINDS[self.kind]] if self.kind else []
        if today and self.market != "CRYPTO" and today.isoweekday() >= 6:
            week = [d.day for d in self.days if d.day > today - timedelta(today.isoweekday())]
            if week and max(week).isoweekday() < 5:
                made.append(
                    f"The last price is of {max(week):%A}: the days up to Friday were holidays, "
                    "or their prices are still missing. That week counts from Monday on."
                )
        return made


def prices(ctx: Context, place: str | None, given: PriceOf, start: date, on: date) -> Prices:
    seen = WATCHED[place] if place else Watched("")
    if given.symbol:
        title = f"{seen.title} (by the price of {given.symbol})" if place else given.symbol
        seen = Watched(title, given.symbol, given.exchange, "chosen" if place else "")
    if not seen.symbol:
        named = seen.title or "this market"
        raise DataGap("no_price_source", f"no free price of {named} is known. Name one, such as a "
                      "fund on it")  # fmt: skip
    bars = recent(
        ctx.data.bars(seen.symbol, start, on, market=seen.market, known_on=given.on), on
    )  # fmt: skip
    days = [Daily(b.day, b.open, b.high, b.low, b.close) for b in bars.rows]
    if seen.flip:
        days = [Daily(d.day, 1 / d.open, 1 / d.low, 1 / d.high, 1 / d.close) for d in days]
    return Prices(seen.title, seen.symbol, seen.market, seen.kind, days)

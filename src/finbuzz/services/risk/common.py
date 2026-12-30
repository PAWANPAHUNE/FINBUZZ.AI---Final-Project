"""What several risk capabilities share: the input of a holding, its value and its prices."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.priced import corrected, corrected_only, priced_only
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol

SERVICE = "Risk & Position Sizing"
MONEY = {"IN": "INR", "US": "USD"}
INDEX = {"IN": "NIFTY50", "US": "SPY"}
SESSIONS = 252
RECENT_DAYS = 14
"""A last price older than this is not today's value."""
MARKET = Field("IN", description="IN for India, US for the United States")
Market = Literal["IN", "US"]
Percent = Annotated[Decimal, Field(ge=0, le=100)]
Positive = Annotated[Decimal, Field(gt=0, le=Decimal("1e13"))]


class Holding(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    quantity: Decimal = Field(gt=0, le=Decimal("1e12"), description="Shares held")
    average_cost: Decimal = Field(Decimal(0), ge=0, description="Average price paid for one share")
    price: Decimal | None = Field(
        None, gt=0, description="Price now. Leave it out to use the last price from the data"
    )
    sector: str = Field("", max_length=100, description="Sector; left out, it comes from the data")


def right_money(named: Iterable[str], market: str) -> None:
    """Refuses a file whose amounts are in the money of another market: $100 is not ₹100."""
    money = MONEY[market]
    if other := {n for n in named if n} - {money}:
        raise CannotDo(
            f"the file is in {' and '.join(sorted(other))}, and the market that you chose is in "
            f"{money}. Choose the other market", "other_currency",
        )  # fmt: skip


SAMPLE = [
    {"symbol": "INFY", "quantity": 10, "average_cost": 1400, "price": 1500, "sector": "IT"},
    {"symbol": "HDFCBANK", "quantity": 20, "average_cost": 1500, "price": 1700, "sector": "Banks"},
]


def once_each(holdings: list[Holding]) -> list[Holding]:
    """The same share in two rows, such as from two brokers, becomes one."""
    found: dict[str, Holding] = {}
    for new in holdings:
        old = found.get(new.symbol)
        if old is None:
            found[new.symbol] = new
            continue
        quantity = old.quantity + new.quantity
        paid = old.quantity * old.average_cost + new.quantity * new.average_cost
        found[new.symbol] = old.model_copy(
            update={
                "quantity": quantity, "average_cost": paid / quantity,
                "price": old.price or new.price, "sector": old.sector or new.sector,
            }
        )  # fmt: skip
    return list(found.values())


def values(
    ctx: Context, holdings: list[Holding], market: str, on: date | None = None
) -> tuple[dict[str, float], date]:
    """Money in each holding now or on an earlier day, and the oldest day a price is from.

    A share without a price stops the work: leaving it out would make the others look larger.
    """
    today = day_of(on, market)
    asked = [h.symbol for h in holdings if h.price is None]
    funds = [s for s in asked if _is_fund(ctx, s, market)]
    shares = [s for s in asked if s not in funds]
    since = today - timedelta(RECENT_DAYS)
    found, gaps = (
        ctx.data.many_bars(shares, since, on, market=market, adjusted=False)
        if shares else ({}, {})
    )  # fmt: skip
    for fund in funds:
        try:
            found[fund] = ctx.data.nav(fund, since, on)
        except DataGap as gap:
            gaps[fund] = gap
    found, gaps = priced_only(found, gaps)
    if gaps:
        raise DataGap(
            "no_price", f"there is no recent price of {', '.join(sorted(gaps))}. Enter the price"
        )
    prices = {h.symbol: float(h.price or found[h.symbol].last.close) for h in holdings}
    days = [b.last.day for b in found.values()]
    ctx.own("the holdings you entered")
    return (
        {h.symbol: float(h.quantity) * prices[h.symbol] for h in holdings},
        min(days, default=today),
    )


def day_of(on: date | None, market: str) -> date:
    """The day that counts as today."""
    today = local_day(market)
    if on and on > today:
        raise CannotDo("this day is in the future", "bad_day")
    return on or today


def _is_fund(ctx: Context, symbol: str, market: str) -> bool:
    try:
        return ctx.data.instrument(symbol, market).kind == "fund"
    except DataGap:
        return False


def sectors(
    ctx: Context, holdings: list[Holding], market: str
) -> tuple[dict[str, str], list[str], list[str]]:
    """The sector of each holding, or "" when nobody knows it, the funds, and the unproven ones.

    Unproven: only the user names the sector, and nothing says whether it is a share or a fund.

    A fund holds many shares. Its label is no proof of what is in it, so it never gets a sector.
    """
    found, funds, unproven = {}, [], []
    for held in holdings:
        name = held.sector
        try:
            known = ctx.data.instrument(held.symbol, market)
        except DataGap:
            known = None
        if known and known.kind in ("etf", "fund"):
            funds.append(held.symbol)
            name = ""
        elif known and not name:
            name = known.sector
        elif name and not known:
            unproven.append(held.symbol)
        found[held.symbol] = name
    return found, funds, unproven


def is_old(bars: Bars, today: date) -> bool:
    """No trade for two weeks: what it shows is not true of today."""
    return (today - bars.last.day).days > RECENT_DAYS


def recent(bars: Bars, today: date) -> Bars:
    if is_old(bars, today):
        raise DataGap(
            "old_prices", f"the last price of {bars.symbol} is from {bars.last.day:%d %b %Y}"
        )
    return corrected(bars)


def closes(
    ctx: Context, symbols: list[str], start: date, end: date | None, market: str
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Adjusted closing prices side by side, one column for each share, and what is missing."""
    found, gaps = corrected_only(*ctx.data.many_bars(symbols, start, end, market=market))
    if not found:
        reason = next(iter(gaps.values()))
        raise DataGap(reason.reason_code, reason.reason, reason.status)
    table = pd.concat({s: b.frame()["close"] for s, b in found.items()}, axis=1)
    return table, {s: g.reason for s, g in gaps.items()}


def fits(problem: Exception) -> CannotDo:
    return CannotDo(str(problem), "input")

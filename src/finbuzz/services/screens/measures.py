"""Everything the filter can measure, with the way each figure is worked out."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from finbuzz.services.screens import by_accounts as accounts
from finbuzz.services.screens import by_price as price
from finbuzz.services.screens.measured import YEAR, Share, Unknown

__all__ = ["GROUPS", "MEASURES", "YEAR", "Measure", "Share", "measure"]


@dataclass(frozen=True)
class Measure:
    title: str
    unit: str
    of: Callable[[Share], float]
    also: tuple[str, ...] = ()
    """Other names people write."""
    how: str = ""
    """How it is worked out, so that anyone can do it again."""
    reports: bool = False
    """It needs the accounts, which are asked for one company at a time."""


BANK = " Not for banks and other finance companies."

PRICE = {
    "price": Measure("Price", "", lambda s: s.price, ("close",), "The last close"),
    "price_change_1d": Measure("Change of the day", "%", price.change(1), (
        "day change", "change"), "Close against the close before"),
    "gap": Measure("Gap at the open", "%", price.gap, ("gap up",),
                   "Open against the close before"),
    "change_from_open": Measure("Change since the open", "%", price.from_open, (
        "change from open",), "Close against the open of the same day"),
    "price_change_1w": Measure("Rise in a week", "%", price.change(5),
        ("one week return", "1 week return"), "Close against 5 sessions before"),
    "price_change_1m": Measure("Rise in a month", "%", price.change(21),
        ("one month return", "1 month return"),
        "Close against 21 sessions before"),
    "price_change_3m": Measure("Rise in three months", "%", price.change(63),
        ("3 month return",), "Close against 63 sessions before"),
    "price_change_6m": Measure("Rise in half a year", "%", price.change(126),
        ("6 month return", "half year return"),
        "Close against 126 sessions before"),
    "price_change_1y": Measure("Rise in a year", "%", price.change(YEAR),
        ("one year return", "1 year return", "return in a year"),
        "Close against 252 sessions before"),
    "price_change_this_year": Measure("Rise since the new year", "%", price.this_year, (
        "ytd return", "year to date return", "ytd"), "Close against the last close of December"),
    "below_high_1y": Measure("Below the high of a year", "%", price.below_high(YEAR), (
        "below 52 week high", "from the high"), "Close against the highest price of 252 sessions"),
    "above_low_1y": Measure("Above the low of a year", "%", price.above_low(YEAR), (
        "above 52 week low", "from the low"), "Close against the lowest price of 252 sessions"),
    "below_high_50": Measure("Below the high of 50 days", "%", price.below_high(50), (
        "below 50 day high",), "Close against the highest price of 50 sessions"),
    "above_low_50": Measure("Above the low of 50 days", "%", price.above_low(50), (
        "above 50 day low",), "Close against the lowest price of 50 sessions"),
    "below_high_20": Measure("Below the high of 20 days", "%", price.below_high(20), (
        "below 20 day high",), "Close against the highest price of 20 sessions"),
    "above_low_20": Measure("Above the low of 20 days", "%", price.above_low(20), (
        "above 20 day low",), "Close against the lowest price of 20 sessions"),
    "above_200_days": Measure("Above the average of 200 days", "%", price.above_average(200), (
        "above 200 day average", "distance from 200 dma"), "Close against the mean of 200 closes"),
    "above_50_days": Measure("Above the average of 50 days", "%", price.above_average(50), (
        "above 50 day average", "distance from 50 dma"), "Close against the mean of 50 closes"),
    "above_20_days": Measure("Above the average of 20 days", "%", price.above_average(20), (
        "above 20 day average", "distance from 20 dma"), "Close against the mean of 20 closes"),
    "rsi": Measure("RSI of 14 days", "", price.rsi, ("rsi 14",), "Wilder's formula"),
    "daily_range_1w": Measure("Daily range in a week", "%", price.day_range(5), (
        "volatility week",), "Mean of (high less low) on low over 5 sessions"),
    "daily_range_1m": Measure("Daily range in a month", "%", price.day_range(21), (
        "volatility", "volatility month"), "Mean of (high less low) on low over 21 sessions"),
    "usual_range": Measure("Usual range of a day (ATR)", "%", price.usual_range, (
        "atr", "atr percent", "average true range"), "Wilder's average of 14 days, on the close"),
    "beta": Measure("Beta against the index", "", price.beta, (),
                    "The last 252 daily moves against those of the Nifty 50, in the US of SPY"),
    "volume": Measure("Shares traded on the day", "", lambda s: s.bars.last.volume, (
        "current volume",), "Of that one day"),
    "average_volume": Measure("Shares traded on a usual day", "", price.usual_volume, (
        "avg volume",), "Mean of 20 sessions"),
    "volume_ratio": Measure("Volume against its usual", "x", price.volume_ratio, (
        "relative volume", "rel volume"), "The day against the mean of the 50 sessions before it"),
    "turnover_crore": Measure("Money traded a day, crore", "", price.turnover, (
        "turnover", "traded value"), "Mean of close times volume over 20 sessions"),
}  # fmt: skip

VALUE = {
    "pe": Measure("Price on profit", "x", accounts.price_on("net_profit"), (
        "p/e", "pe ratio", "price to earnings"), "Market value on net profit", True),
    "peg": Measure("Price on profit and its growth", "x", accounts.peg, ("peg ratio",),
        "Price on profit divided by the growth of profit in the last year, not by a forecast",
        True),
    "ps": Measure("Price on sales", "x", accounts.price_on("revenue"), (
        "p/s", "price to sales"), "Market value on sales", True),
    "pb": Measure("Price on book value", "x", accounts.price_on("equity"), (
        "p/b", "price to book"), "Market value on equity", True),
    "p_cash": Measure("Price on cash", "x", accounts.price_on("cash", "cash"), (
        "p/c", "price to cash"), "Market value on cash." + BANK, True),
    "p_fcf": Measure("Price on free cash flow", "x", accounts.price_on(
        "free_cash_flow", "cash flow"), ("p/fcf", "price to free cash flow"),
        "Market value on free cash flow." + BANK, True),
    "ev_ebitda": Measure("Whole value on EBITDA", "x", accounts.whole_on("ebitda"), (
        "ev/ebitda",), "Market value plus debt less cash, on EBITDA." + BANK, True),
    "ev_sales": Measure("Whole value on sales", "x", accounts.whole_on("revenue"), (
        "ev/sales",), "Market value plus debt less cash, on sales." + BANK, True),
    "market_cap_crore": Measure("Market value, crore", "", accounts.market_value, (
        "market cap",), "Close times all shares", True),
    "shares_crore": Measure("Number of shares, crore", "", accounts.shares, (
        "shares outstanding",), "From the accounts, with later splits and bonuses", True),
    "dividend_yield": Measure("Dividend yield", "%", accounts.dividend_yield, ("yield",),
        "Dividends of 365 days for one share of today, on the close. Of two that lie eleven months "
        "or more apart only the newer counts"),
    "dividend_growth": Measure("Growth of the dividend", "%", accounts.dividend_growth(1), (),
        "Dividends of 365 days against the 365 days before. A special dividend counts too"),
    "dividend_growth_3y": Measure("Growth of the dividend in three years", "%",
        accounts.dividend_growth(3), (), "For each year, 365 days against 365 days"),
    "payout": Measure("Part of the profit paid out", "%", accounts.payout, ("payout ratio",),
        "Dividends paid on net profit", True),
}  # fmt: skip

QUALITY = {
    "roe": Measure("Return on equity", "%", accounts.ratio(
        "net_profit", "equity", as_percent=True), (), "Net profit on equity", True),
    "roa": Measure("Return on assets", "%", accounts.ratio(
        "net_profit", "total_assets", as_percent=True), (), "Net profit on all assets", True),
    "roce": Measure("Return on capital", "%", accounts.on_capital, ("return on capital employed",),
        "Profit before interest and tax, on assets less current liabilities." + BANK, True),
    "gross_margin": Measure("Gross margin", "%", accounts.ratio(
        "gross_profit", "revenue", finance="gross margin", as_percent=True), (),
        "Gross profit on sales." + BANK, True),
    "operating_margin": Measure("Operating margin", "%", accounts.ratio(
        "ebit", "revenue", finance="operating margin", as_percent=True), (),
        "Profit before interest and tax, on sales." + BANK, True),
    "net_margin": Measure("Net margin", "%", accounts.ratio(
        "net_profit", "revenue", as_percent=True), ("profit margin",), "Net profit on sales", True),
    "debt_to_equity": Measure("Debt on equity", "x", accounts.ratio(
        "total_debt", "equity", finance="debt"), ("debt to equity", "d/e", "debt/equity"),
        "All debt on equity." + BANK, True),
    "long_debt_to_equity": Measure("Long debt on equity", "x", accounts.ratio(
        "long_term_debt", "equity", finance="debt"), ("long term debt to equity", "lt d/e"),
        "Debt of more than a year, on equity." + BANK, True),
    "current_ratio": Measure("Current ratio", "x", accounts.ratio(
        "current_assets", "current_liabilities", finance="this ratio"), (),
        "Current assets on current liabilities." + BANK, True),
    "quick_ratio": Measure("Quick ratio", "x", accounts.quick, (),
        "Current assets less stock, on current liabilities." + BANK, True),
}  # fmt: skip

GROWTH = {
    "revenue_growth": Measure("Growth of sales", "%", accounts.growth("revenue"), (
        "sales growth",), "The last year against the year before", True),
    "profit_growth": Measure("Growth of profit", "%", accounts.growth("net_profit"), (
        "earnings growth",), "The last year against the year before", True),
    "eps_growth": Measure("Growth of profit for a share", "%", accounts.each_share_growth, (),
        "Net profit on shares, the last year against the year before, bonuses counted", True),
    "revenue_growth_3y": Measure("Growth of sales in three years", "%", accounts.growth(
        "revenue", 3), ("sales growth 3y",), "For each year", True),
    "profit_growth_3y": Measure("Growth of profit in three years", "%", accounts.growth(
        "net_profit", 3), ("earnings growth 3y",), "For each year", True),
    "revenue_growth_quarter": Measure("Growth of sales in a quarter", "%", accounts.quarter_growth(
        "revenue", "sales"), ("quarterly sales growth",),
        "The newest quarter against the same quarter a year before", True),
    "eps_growth_quarter": Measure("Growth of profit for a share in a quarter", "%",
        accounts.quarter_growth("eps", "profit for a share"), ("quarterly eps growth",),
        "The newest quarter against the same quarter a year before, bonuses counted", True),
    "years_listed": Measure("Years on the exchange", "", accounts.years_listed, ("listed for",),
        "Since its first day in a saved list of the exchange"),
}  # fmt: skip

GROUPS = {"Price and volume": PRICE, "Value": VALUE, "Quality": QUALITY, "Growth and age": GROWTH}
MEASURES = {code: m for group in GROUPS.values() for code, m in group.items()}
"""Yearly figures are those of the last finished year that was public on the day."""


def measure(share: Share, name: str) -> tuple[float | None, str]:
    """The value, or None and what is missing."""
    try:
        value = MEASURES[name].of(share)
    except Unknown as missing:
        return None, str(missing)
    return (value, "") if math.isfinite(value) else (None, "it is no number")

"""Exchange rates and coins. One value a day stays one value: no open, high or low is made up."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.found import (
    Ask,
    FigureRow,
    Found,
    PriceRow,
    bar,
    broken,
    not_there,
    without_bad,
)  # fmt: skip
from finbuzz.data.outside import Outside

FX = ("USD", "EUR", "GBP", "JPY")
COINS = {"BTC-USD": "bitcoin", "ETH-USD": "ethereum", "SOL-USD": "solana", "BNB-USD": "binancecoin"}
FIRST_COIN_DAY = date(2017, 8, 1)
PAGE = 1000


@adapter("frankfurter", "rates")
def rates(ask: Ask, web: Outside) -> Found:
    """The key is the foreign currency."""
    if ask.key not in FX:
        raise not_there(f"{ask.key} is not a currency we ask for")
    start = ask.start or date(2010, 1, 1)
    reply = web.get(
        f"https://api.frankfurter.dev/v1/{start}..{date.today()}",
        {"base": ask.key, "symbols": "INR"},
    )
    return Found(figures=read_rates(reply.json(), ask.key))


def read_rates(raw: dict, currency: str) -> list[FigureRow]:
    name = f"fx.{currency.lower()}inr"
    try:
        if raw["base"] != currency or raw["amount"] != 1:
            raise broken("the exchange rate is for another amount or currency")
        return [
            FigureRow(
                market="", subject=name, name=name, period="day", value=float(held["INR"]),
                period_end=date.fromisoformat(day), known_on=date.fromisoformat(day), unit="INR",
            )
            for day, held in raw["rates"].items()
        ]  # fmt: skip
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise broken(f"the exchange rates have lost a part ({type(error).__name__})") from None


@adapter("binance", "prices")
def binance(ask: Ask, web: Outside) -> Found:
    """BTC-USD is answered with the pair against USDT, a coin that follows the dollar closely."""
    coin, _, money = ask.key.partition("-")
    if money != "USD" or not coin.isalnum():
        raise not_there(f"{ask.key} is not a pair against the dollar")
    begin = datetime.combine(max(ask.start or FIRST_COIN_DAY, FIRST_COIN_DAY), time(), UTC)
    found: list[PriceRow] = []
    while True:
        rows = web.get(
            "https://data-api.binance.vision/api/v3/klines",
            {"symbol": f"{coin}USDT", "interval": "1d", "limit": PAGE,
             "startTime": int(begin.timestamp() * 1000)},
        ).json()  # fmt: skip
        found += read_binance(rows, ask.key, datetime.now(UTC))
        if len(rows) < PAGE:
            break
        begin = datetime.fromtimestamp(rows[-1][0] / 1000, UTC) + timedelta(1)
    if not found:
        raise not_there(f"it has no prices of {ask.key}")
    return Found(prices=found)


def read_binance(rows: list, symbol: str, now: datetime) -> list[PriceRow]:
    try:
        # A day that is not over is left out. Column 5 counts coins, column 7 the money.
        over = [r for r in rows if r[6] < now.timestamp() * 1000]
        made = without_bad(
            bar(datetime.fromtimestamp(r[0] / 1000, UTC).date(), *r[1:6]) for r in over
        )
    except (IndexError, TypeError, ValueError) as error:
        raise broken(f"a coin's day has lost a part ({type(error).__name__})") from None
    return [PriceRow(market="CRYPTO", symbol=symbol, bar=b) for b in made]


@adapter("coingecko", "coin")
def coingecko(ask: Ask, web: Outside) -> Found:
    if ask.key not in COINS:
        raise not_there(f"{ask.key} is not a coin we ask for")
    reply = web.get(
        f"https://api.coingecko.com/api/v3/coins/{COINS[ask.key]}/market_chart",
        {"vs_currency": "usd", "days": 365, "interval": "daily"},
    )
    return Found(figures=read_coin(reply.json(), ask.key))


def read_coin(raw: dict, symbol: str) -> list[FigureRow]:
    name = f"crypto.{symbol.split('-')[0].lower()}usd"
    try:
        points = [(datetime.fromtimestamp(t / 1000, UTC), float(v)) for t, v in raw["prices"]]
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"the coin prices have lost a part ({type(error).__name__})") from None
    # The value at midnight closes the day before. The last point is of this moment, so it is left.
    return [
        FigureRow(
            market="", subject=name, name=name, period="day", value=v, unit="USD",
            period_end=at.date() - timedelta(1), known_on=at.date(),
        )
        for at, v in points if at.time() == time()
    ]  # fmt: skip

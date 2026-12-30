"""Daily prices from Indian brokers' data interfaces, each only with the user's own key.

Data only: no order, holding or fund address is on the list of what may be opened. Built from the
documentation; not tried with a real key.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from finbuzz.data.adapters import adapter
from finbuzz.data.found import (
    Ask,
    Found,
    PriceRow,
    Problem,
    bar,
    broken,
    not_there,
    without_bad,
)  # fmt: skip
from finbuzz.data.outside import Outside

INDIA = ZoneInfo("Asia/Kolkata")
FIRST_DAY = date(2005, 1, 1)
# How many days each gives at once.
UPSTOX_DAYS, FYERS_DAYS, ANGEL_DAYS = 3650, 366, 2000
UPSTOX_INDICES = {"NIFTY50": "NSE_INDEX|Nifty 50", "NIFTYBANK": "NSE_INDEX|Nifty Bank",
                  "SENSEX": "BSE_INDEX|SENSEX", "INDIAVIX": "NSE_INDEX|India VIX"}  # fmt: skip
FYERS_INDICES = {"NIFTY50": "NSE:NIFTY50-INDEX", "NIFTYBANK": "NSE:NIFTYBANK-INDEX",
                 "SENSEX": "BSE:SENSEX-INDEX", "INDIAVIX": "NSE:INDIAVIX-INDEX"}  # fmt: skip


def _spans(ask: Ask, days: int) -> Iterator[tuple[date, date]]:
    begin = max(ask.start or FIRST_DAY, FIRST_DAY)
    while begin <= date.today():
        end = min(begin + timedelta(days - 1), date.today())
        yield begin, end
        begin = end + timedelta(1)


def _rows(candles: object, symbol: str) -> list[PriceRow]:
    """All of them give lists: time, open, high, low, close, volume."""
    if not isinstance(candles, list):
        raise broken("the price reply has no list of days")
    try:
        made = without_bad(bar(_day(c[0]), *c[1:6]) for c in candles)
        return [PriceRow(market="IN", symbol=symbol, bar=b) for b in made]
    except (IndexError, TypeError, ValueError) as error:
        raise broken(f"a day has lost a part ({type(error).__name__})") from None


def _day(at: str | int) -> date:
    if isinstance(at, str):
        return datetime.fromisoformat(at).astimezone(INDIA).date()
    return datetime.fromtimestamp(at, UTC).astimezone(INDIA).date()


def _found(rows: list[PriceRow], symbol: str) -> Found:
    if not rows:
        raise not_there(f"it has no prices of {symbol}")
    now = datetime.now(INDIA)
    # Today's row changes until the market has closed.
    over = now.date() if now.hour >= 16 else now.date() - timedelta(1)
    return Found(prices=[r for r in rows if r.bar.day <= over], as_given=True)


@adapter("upstox", "prices")
def upstox(ask: Ask, web: Outside) -> Found:
    key = UPSTOX_INDICES.get(ask.key) or (f"NSE_EQ|{ask.isin}" if ask.isin else "")
    if not key:
        raise not_there(f"the ISIN of {ask.key} is not known yet, and it asks for that")
    head = {"Authorization": f"Bearer {web.secret('upstox_analytics_token')}"}
    rows: list[PriceRow] = []
    for begin, end in _spans(ask, UPSTOX_DAYS):
        address = f"{quote(key, safe='')}/days/1/{end}/{begin}"
        raw = web.get(f"https://api.upstox.com/v3/historical-candle/{address}", headers=head).json()
        rows += _rows((raw.get("data") or {}).get("candles"), ask.key)
    return _found(rows, ask.key)


@adapter("fyers", "prices")
def fyers(ask: Ask, web: Outside) -> Found:
    head = {"Authorization": f"{web.secret('fyers_app_id')}:{web.secret('fyers_access_token')}"}
    rows: list[PriceRow] = []
    for begin, end in _spans(ask, FYERS_DAYS):
        raw = web.get(
            "https://api-t1.fyers.in/data/history",
            {"symbol": FYERS_INDICES.get(ask.key, f"NSE:{ask.key}-EQ"), "resolution": "D",
             "date_format": 1, "range_from": begin, "range_to": end, "cont_flag": 1},
            head,
        ).json()  # fmt: skip
        if raw.get("s") == "no_data":
            continue
        rows += _rows(raw.get("candles"), ask.key)
    return _found(rows, ask.key)


@adapter("angel", "prices")
def angel(ask: Ask, web: Outside) -> Found:
    home = "https://apiconnect.angelone.in/rest/secure/angelbroking"
    head = {
        "Authorization": f"Bearer {web.secret('angel_access_token')}",
        "X-PrivateKey": web.secret("angel_api_key"), "X-UserType": "USER", "X-SourceID": "WEB",
        "X-ClientLocalIP": "127.0.0.1", "X-ClientPublicIP": "127.0.0.1",
        "X-MACAddress": "00:00:00:00:00:00", "Accept": "application/json",
    }  # fmt: skip
    wanted = f"{ask.key}-EQ"
    names = web.post(
        f"{home}/order/v1/searchScrip", {"exchange": "NSE", "searchscrip": ask.key}, head
    ).json()
    token = next(
        (n.get("symboltoken") for n in names.get("data") or [] if n.get("tradingsymbol") == wanted),
        None,
    )
    if not token:
        raise not_there(f"it has no share called {ask.key}")
    rows: list[PriceRow] = []
    for begin, end in _spans(ask, ANGEL_DAYS):
        raw = web.post(
            f"{home}/historical/v1/getCandleData",
            {"exchange": "NSE", "symboltoken": token, "interval": "ONE_DAY",
             "fromdate": f"{begin} 09:00", "todate": f"{end} 16:00"},
            head,
        ).json()  # fmt: skip
        if not raw.get("status"):
            raise Problem("refused", "it did not accept the sign-in", rest=3600, counts=True)
        rows += _rows(raw.get("data") or [], ask.key)
    return _found(rows, ask.key)

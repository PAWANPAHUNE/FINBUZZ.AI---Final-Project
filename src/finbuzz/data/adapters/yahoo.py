"""Yahoo Finance. Its prices come already corrected for splits; the real ones are worked out
again with the splits in the same reply, so that a look at the past can use only what was known."""

from __future__ import annotations

import math
import time
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from urllib.parse import quote
from zoneinfo import ZoneInfo

from finbuzz.data.adapters import adapter
from finbuzz.data.adapters.feeds import read_feed
from finbuzz.data.contracts import Bar, Slot
from finbuzz.data.found import (
    ActionRow,
    Ask,
    FigureRow,
    Found,
    InstrumentRow,
    PriceRow,
    SlotRow,
    bar,
    broken,
    not_there,
    without_bad,
)  # fmt: skip
from finbuzz.data.outside import Outside
from finbuzz.data.symbols import FROM_YAHOO, yahoo

HOST = "https://query1.finance.yahoo.com"
CURRENCY = {"IN": "INR", "US": "USD"}
# A day's bar is complete some minutes after the close.
SETTLED_SECONDS = 900
MOST_FACTOR = 1000
CLEAR_FACTOR, SAME_FACTOR = 1.3, 0.03
"""From this factor on, a split cannot be taken for a day's move, which the exchange limits to 20%.
A night changes a price by less than about 3%."""
SLOT = 300
SLOT_DAYS = 58
"""Yahoo has five-minute prices of the last 60 days."""
EXCHANGES = {
    "NSI": "IN", "BSE": "IN", "NYQ": "US", "NMS": "US", "NGM": "US", "NCM": "US", "PCX": "US",
    "ASE": "US", "BTS": "US", "CCY": "FX", "CCC": "CRYPTO",
}  # fmt: skip
KINDS = {
    "EQUITY": "share", "ETF": "etf", "INDEX": "index", "CURRENCY": "currency",
    "CRYPTOCURRENCY": "crypto", "FUTURE": "future",
}  # fmt: skip
# Yahoo's name -> ours. When two give the same figure, the first one that has it counts.
FIGURES = {
    "TotalRevenue": "revenue", "OperatingRevenue": "revenue", "GrossProfit": "gross_profit",
    "EBITDA": "ebitda", "NormalizedEBITDA": "ebitda", "EBIT": "ebit",
    "InterestExpense": "interest_expense", "NetIncome": "net_profit", "BasicEPS": "eps",
    "TotalAssets": "total_assets", "CurrentAssets": "current_assets",
    "CurrentLiabilities": "current_liabilities", "Inventory": "inventory",
    "AccountsReceivable": "receivables", "TotalDebt": "total_debt",
    "CashAndCashEquivalents": "cash", "StockholdersEquity": "equity",
    "OrdinarySharesNumber": "shares", "OperatingCashFlow": "operating_cash_flow",
    "CapitalExpenditure": "capex", "FreeCashFlow": "free_cash_flow",
    "CashDividendsPaid": "dividends_paid", "RetainedEarnings": "retained_earnings",
    "TotalLiabilitiesNetMinorityInterest": "total_liabilities", "NetPPE": "net_ppe",
    "SellingGeneralAndAdministration": "sga", "ReconciledDepreciation": "depreciation",
    "LongTermDebt": "long_term_debt",
}  # fmt: skip
# Yahoo gives no publication day, so the last day the law allows is assumed, and a few more for a
# day that falls on a weekend. India: 45 days after a quarter, 60 after a year (SEBI listing rules,
# regulation 33). US: 45 and, for small companies, 90 (forms 10-Q and 10-K). The last quarter
# comes with the year.
QUARTER_DAYS, YEAR_DAYS = 50, {"IN": 65, "US": 95}
LONGEST_DAYS = 95


@adapter("yahoo", "prices")
def prices(ask: Ask, web: Outside) -> Found:
    # Always up to now: an old price can only be put right with every later split.
    start = datetime.combine(ask.start or date(1990, 1, 1), datetime.min.time(), UTC)
    name = quote(yahoo(ask.key, ask.market), safe="")
    reply = web.get(
        f"{HOST}/v8/finance/chart/{name}",
        {"period1": int(start.timestamp()), "period2": int(time.time()), "interval": "1d",
         "events": "div,splits"},
    )  # fmt: skip
    return read_prices(reply.json(), ask.market, ask.key, time.time())


def read_prices(raw: dict, market: str, symbol: str, now: float) -> Found:
    try:
        result = raw["chart"]["result"][0]
        meta, stamps = result["meta"], result.get("timestamp") or []
        table = result["indicators"]["quote"][0]
        zone = ZoneInfo(meta["exchangeTimezoneName"])
        currency, period = meta["currency"], meta["currentTradingPeriod"]["regular"]
    except (KeyError, IndexError, TypeError) as error:
        raise broken(f"the price reply has lost a part ({type(error).__name__})") from None
    if not stamps:
        raise not_there(f"there are no prices of {symbol}")
    columns = [table.get(k) for k in ("open", "high", "low", "close", "volume")]
    if any(c is None or len(c) != len(stamps) for c in columns):
        raise broken("a price column is missing")
    if currency != CURRENCY.get(market, currency):
        raise broken(f"the prices of {symbol} came in another currency")
    splits, dividends = _actions(result.get("events") or {}, zone)
    open_until = period["end"] + SETTLED_SECONDS
    unfinished = datetime.fromtimestamp(period["start"], zone).date() if now < open_until else None
    held: dict[date, list] = {}
    before = None
    for stamp, *values in zip(stamps, *columns, strict=True):
        day = datetime.fromtimestamp(stamp, zone).date()
        if day != unfinished and None not in values[:4]:
            if market in CURRENCY and _filled(values, before):
                continue
            before = values[3]
            if market == "CRYPTO" and values[3] and values[4]:
                values[4] /= values[3]  # Yahoo counts the money, not the coins.
            held[day] = values
    since = {ex: _corrected_since(held, ex, f) for ex, f in splits} if market == "IN" else {}
    made = {
        day: _bar(day, values, _later([s for s in splits if day >= since.get(s[0], day)], day))
        for day, values in held.items()
    }
    bars = {b.day: PriceRow(market=market, symbol=symbol, bar=b)
            for b in without_bad(made.values())}  # fmt: skip
    if not bars:
        raise not_there(f"there are no finished prices of {symbol}")
    act = {"market": market, "symbol": symbol}
    return Found(
        prices=[bars[d] for d in sorted(bars)],
        actions=[ActionRow(**act, kind="split", ex_day=d, value=f) for d, f in splits]
        + [ActionRow(**act, kind="dividend", ex_day=d, value=round(v * _later(splits, d), 6))
           for d, v in dividends if v > 0],
    )  # fmt: skip


@adapter("yahoo", "minutes")
def minutes(ask: Ask, web: Outside) -> Found:
    now = int(time.time())
    name = quote(yahoo(ask.key, ask.market), safe="")
    reply = web.get(
        f"{HOST}/v8/finance/chart/{name}",
        {"period1": now - SLOT_DAYS * 86400, "period2": now, "interval": "5m"},
    )
    return read_minutes(reply.json(), ask.market, ask.key, now)


def read_minutes(raw: dict, market: str, symbol: str, now: float) -> Found:
    """Five minutes that are not over, and those in which nobody traded, are left out."""
    try:
        result = raw["chart"]["result"][0]
        stamps = result.get("timestamp") or []
        table, meta = result["indicators"]["quote"][0], result["meta"]
        currency, zone = meta["currency"], ZoneInfo(meta["exchangeTimezoneName"])
    except (KeyError, IndexError, TypeError) as error:
        raise broken(f"the minute reply has lost a part ({type(error).__name__})") from None
    if not stamps:
        raise not_there(f"there are no five-minute prices of {symbol}")
    columns = [table.get(k) for k in ("open", "high", "low", "close", "volume")]
    if any(c is None or len(c) != len(stamps) for c in columns):
        raise broken("a column of the minute prices is missing")
    if currency != CURRENCY.get(market, currency):
        raise broken(f"the minute prices of {symbol} came in another currency")
    made: dict[int, Bar | None] = {}
    for stamp, *values in zip(stamps, *columns, strict=True):
        # The last one of a running day starts at the last trade and not on the clock.
        if stamp % SLOT == 0 and stamp + SLOT <= now and None not in values[:4]:
            made[stamp] = _bar(datetime.fromtimestamp(stamp, zone).date(), values, 1)
    without_bad(made.values())
    slots = [
        Slot(start=datetime.fromtimestamp(at, UTC), **b.model_dump(exclude={"day"}))
        for at, b in sorted(made.items()) if b
    ]  # fmt: skip
    if not slots:
        raise not_there(f"there are no finished five-minute prices of {symbol}")
    return Found(slots=[SlotRow(market=market, symbol=symbol, slot=s) for s in slots])


def _actions(events: dict, zone: ZoneInfo) -> tuple[list, list]:
    def day(stamp: float) -> date:
        return datetime.fromtimestamp(stamp, zone).date()

    try:
        splits = [(day(s["date"]), s["numerator"] / s["denominator"])
                  for s in events.get("splits", {}).values()]  # fmt: skip
        if any(not 0 < factor < MOST_FACTOR for _, factor in splits):
            raise broken("a split has an impossible size")
        paid = [(day(d["date"]), float(d["amount"])) for d in events.get("dividends", {}).values()]
    except (KeyError, TypeError, ZeroDivisionError) as error:
        raise broken(f"a split or dividend has lost a part ({type(error).__name__})") from None
    return sorted(splits), sorted(paid)


def _later(splits: list[tuple[date, float]], day: date) -> float:
    total = 1.0
    for ex_day, factor in splits:
        if ex_day > day:
            total *= factor
    return total


def _filled(values: list, before: float | None) -> bool:
    """On a day without prices Yahoo repeats the last close four times, with no share traded. It
    does so on holidays, and on days on which it lost the prices of nearly every Indian share."""
    return not values[4] and set(values[:4]) == {before}


def _corrected_since(held: dict[date, list], ex_day: date, factor: float) -> date:
    """The first day that Yahoo corrected for this split. It is the first of all, but once it had
    corrected only the year of the bonus: the share then seems to fall by a third on 1 January.
    A fall by just that factor, further than any daily limit allows, shows it."""
    days = [d for d in held if d <= ex_day]
    first = days[0] if days else ex_day
    if factor < CLEAR_FACTOR or ex_day not in held:
        return first
    fell = [
        b for a, b in pairwise(days)
        if held[a][3] and held[b][0]
        and abs(math.log(held[a][3] / held[b][0] / factor)) < SAME_FACTOR
    ]  # fmt: skip
    return fell[0] if len(fell) == 1 and fell[0] != ex_day else first


def _bar(day: date, values: list, factor: float) -> Bar | None:
    """Yahoo's prices are short floats: four decimals are what is meant."""
    if not all(math.isfinite(v) for v in values if v is not None):
        return None
    return bar(day, *(round(v * factor, 4) for v in values[:4]), round((values[4] or 0) / factor))


@adapter("yahoo", "search")
def search(ask: Ask, web: Outside) -> Found:
    reply = web.get(f"{HOST}/v1/finance/search", {"q": ask.key, "quotesCount": 15, "newsCount": 0})
    return Found(instruments=read_search(reply.json()))


def read_search(raw: dict) -> list[InstrumentRow]:
    if not isinstance(quotes := raw.get("quotes"), list):
        raise broken("the search reply has no list of names")
    return [made for q in quotes if (made := _instrument(q))]


def _instrument(q: dict) -> InstrumentRow | None:
    symbol, kind = q.get("symbol", ""), KINDS.get(q.get("quoteType", ""))
    market = EXCHANGES.get(q.get("exchange", ""))
    if symbol in FROM_YAHOO:
        market, symbol = FROM_YAHOO[symbol]
    if not (symbol and kind and market) or symbol.startswith("^"):
        return None
    name = (q.get("longname") or q.get("shortname") or symbol).strip()
    if kind == "share" and (" ETF" in name.upper() or symbol.endswith("BEES.NS")):
        kind = "etf"
    return InstrumentRow(
        symbol=symbol.removesuffix(".NS").removesuffix("=X"), market=market, kind=kind, name=name,
        sector=q.get("sector", ""), industry=q.get("industry", ""),
        currency="INR" if market in ("IN", "FX") else "USD",
    )  # fmt: skip


@adapter("yahoo", "figures")
def figures(ask: Ask, web: Outside) -> Found:
    types = [f"{p}{name}" for p in ("annual", "quarterly") for name in FIGURES]
    name = quote(yahoo(ask.key, ask.market), safe="")
    reply = web.get(
        f"{HOST}/ws/fundamentals-timeseries/v1/finance/timeseries/{name}",
        {"type": ",".join(types), "period1": 946684800, "period2": int(time.time())},
    )
    return Found(figures=read_figures(reply.json(), ask.market, ask.key, date.today()))


def read_figures(raw: dict, market: str, symbol: str, today: date) -> list[FigureRow]:
    try:
        results = raw["timeseries"]["result"]
        held = {r["meta"]["type"][0]: r.get(r["meta"]["type"][0]) or [] for r in results}
    except (KeyError, IndexError, TypeError) as error:
        raise broken(f"the figures reply has lost a part ({type(error).__name__})") from None
    found: dict[tuple, FigureRow] = {}
    points = [p for t, rows in held.items() if t.startswith("annual") for p in rows if p]
    year_ends = {str(p.get("asOfDate"))[5:7] for p in points}
    for prefix, period in (("annual", "year"), ("quarterly", "quarter")):
        for theirs, ours in FIGURES.items():
            for point in filter(None, held.get(f"{prefix}{theirs}", [])):
                row = _figure(point, market, symbol, ours, period, year_ends, today)
                found.setdefault((ours, period, row.period_end), row)
    if not found:
        raise not_there(f"it has no company figures of {symbol}")
    return list(found.values())


def _figure(
    point: dict, market: str, symbol: str, name: str, period: str, year_ends: set[str], today: date
) -> FigureRow:
    try:
        end = date.fromisoformat(point["asOfDate"])
        value, currency = float(point["reportedValue"]["raw"]), point["currencyCode"]
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"a company figure has lost a part ({type(error).__name__})") from None
    # Without a yearly report in the reply, any quarter may be the last one.
    with_year = period == "year" or not year_ends or f"{end:%m}" in year_ends
    late = YEAR_DAYS.get(market, LONGEST_DAYS) if with_year else QUARTER_DAYS
    known = end + timedelta(late)
    return FigureRow(
        market=market, subject=symbol, name=name, period=period, period_end=end, value=value,
        unit="shares" if name == "shares" else currency, known_on=min(known, today), guessed=True,
    )  # fmt: skip


@adapter("yahoo", "news")
def news(ask: Ask, web: Outside) -> Found:
    reply = web.get(
        "https://feeds.finance.yahoo.com/rss/2.0/headline",
        {"s": yahoo(ask.key, ask.market), "region": "IN" if ask.market == "IN" else "US",
         "lang": "en-IN" if ask.market == "IN" else "en-US"},
    )  # fmt: skip
    return Found(news=read_feed(reply.body, symbols=(ask.key,)))

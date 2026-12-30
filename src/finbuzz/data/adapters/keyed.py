"""US prices and figures, and web search, each only with the user's own free key. Built from the
documentation; not tried with a real key."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from finbuzz.data.adapters import adapter
from finbuzz.data.adapters.feeds import moment, plain
from finbuzz.data.found import (
    Ask,
    FigureRow,
    Found,
    NewsRow,
    PriceRow,
    Problem,
    bar,
    broken,
    not_there,
    without_bad,
)  # fmt: skip
from finbuzz.data.outside import Outside

NEW_YORK = ZoneInfo("America/New_York")
FIRST_DAY = date(2016, 1, 1)
# The free plan gives all exchanges only after a quarter of an hour.
FREE_DELAY = timedelta(minutes=16)
MOST_PAGES = 50
FMP = "https://financialmodelingprep.com/stable"
FMP_FIGURES = {
    "income-statement": {
        "revenue": "revenue", "grossProfit": "gross_profit", "ebitda": "ebitda",
        "operatingIncome": "ebit", "netIncome": "net_profit", "eps": "eps",
        "interestExpense": "interest_expense", "weightedAverageShsOut": "shares",
    },
    "balance-sheet-statement": {
        "totalAssets": "total_assets", "totalCurrentAssets": "current_assets",
        "totalCurrentLiabilities": "current_liabilities", "inventory": "inventory",
        "netReceivables": "receivables", "totalDebt": "total_debt",
        "cashAndCashEquivalents": "cash", "totalStockholdersEquity": "equity",
    },
    "cash-flow-statement": {
        "operatingCashFlow": "operating_cash_flow", "capitalExpenditure": "capex",
        "freeCashFlow": "free_cash_flow",
    },
}  # fmt: skip


def _us(symbol: str, days: list[tuple]) -> list[PriceRow]:
    made = without_bad(bar(date.fromisoformat(day), *values) for day, *values in days)
    return [PriceRow(market="US", symbol=symbol, bar=b) for b in made]


@adapter("alpaca", "prices")
def alpaca(ask: Ask, web: Outside) -> Found:
    head = {"APCA-API-KEY-ID": web.secret("alpaca_api_key"),
            "APCA-API-SECRET-KEY": web.secret("alpaca_secret_key")}  # fmt: skip
    asked = {"timeframe": "1Day", "start": max(ask.start or FIRST_DAY, FIRST_DAY),
             "end": f"{datetime.now(UTC) - FREE_DELAY:%Y-%m-%dT%H:%M:%SZ}", "adjustment": "raw",
             "feed": "sip", "limit": 10000}  # fmt: skip
    rows: list[PriceRow] = []
    for _ in range(MOST_PAGES):
        raw = web.get(f"https://data.alpaca.markets/v2/stocks/{ask.key}/bars", asked, head).json()
        rows += read_alpaca(raw, ask.key)
        if not raw.get("next_page_token"):
            break
        asked = {**asked, "page_token": raw["next_page_token"]}
    if not rows:
        raise not_there(f"it has no prices of {ask.key}")
    now = datetime.now(NEW_YORK)
    over = now.date() if now.hour >= 17 else now.date() - timedelta(1)
    return Found(prices=[r for r in rows if r.bar.day <= over])


def read_alpaca(raw: dict, symbol: str) -> list[PriceRow]:
    try:
        return _us(symbol, [(b["t"][:10], b["o"], b["h"], b["l"], b["c"], b["v"])
                            for b in raw["bars"] or []])  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"a day has lost a part ({type(error).__name__})") from None


@adapter("fmp", "prices")
def fmp_prices(ask: Ask, web: Outside) -> Found:
    raw = web.get(
        f"{FMP}/historical-price-eod/full",
        {"symbol": ask.key, "from": ask.start or FIRST_DAY, "to": date.today() - timedelta(1)},
        {"apikey": web.secret("fmp_api_key")},
    ).json()
    if not isinstance(raw, list):
        raise broken("the price reply has no list of days")
    if not raw:
        raise not_there(f"it has no prices of {ask.key}")
    try:
        rows = _us(ask.key, [(r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"])
                             for r in raw])  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"a day has lost a part ({type(error).__name__})") from None
    return Found(prices=rows, as_given=True)


@adapter("fmp", "figures")
def fmp_figures(ask: Ask, web: Outside) -> Found:
    head = {"apikey": web.secret("fmp_api_key")}
    found: list[FigureRow] = []
    for report, names in FMP_FIGURES.items():
        for period, ours in (("annual", "year"), ("quarter", "quarter")):
            try:
                raw = web.get(f"{FMP}/{report}", {"symbol": ask.key, "period": period}, head).json()
            except Problem as problem:
                # The free plan may leave out quarters. Years are still an answer.
                if period == "quarter" and problem.code == "refused":
                    continue
                raise
            found += read_fmp(raw, ask.key, names, ours)
    if not found:
        raise not_there(f"it has no company figures of {ask.key}")
    return Found(figures=found)


def read_fmp(raw: list, symbol: str, names: dict[str, str], period: str) -> list[FigureRow]:
    try:
        return [
            FigureRow(
                market="US", subject=symbol, name=ours, period=period, value=float(row[theirs]),
                period_end=date.fromisoformat(row["date"]),
                known_on=date.fromisoformat(row["filingDate"]),
                unit="shares" if ours == "shares" else row["reportedCurrency"],
            )
            for row in raw for theirs, ours in names.items() if row[theirs] is not None
        ]  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"a company figure has lost a part ({type(error).__name__})") from None


@adapter("tavily", "search")
def tavily(ask: Ask, web: Outside) -> Found:
    raw = web.post(
        "https://api.tavily.com/search",
        {"query": ask.key, "topic": "news", "search_depth": "basic", "max_results": 10,
         "start_date": str(ask.start or date.today() - timedelta(30))},
        {"Authorization": f"Bearer {web.secret('tavily_api_key')}"},
    ).json()  # fmt: skip
    return Found(news=read_pages(raw))


def read_pages(raw: dict) -> list[NewsRow]:
    """A page without a day cannot be placed in time, so it is left out."""
    if not isinstance(pages := raw.get("results"), list):
        raise broken("the search reply has no list of pages")
    found = []
    for page in pages:
        at = moment(page.get("published_date") or "")
        if at and str(page.get("url", "")).startswith("https://"):
            found.append(
                NewsRow(id=page["url"][:300], title=plain(page.get("title"), 300),
                        text=plain(page.get("content")), link=page["url"], published_at=at,
                        kind="web")
            )  # fmt: skip
    return found

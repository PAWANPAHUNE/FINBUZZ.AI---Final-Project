"""A small question to each source whose answer we know roughly. A lost column, a changed unit or a
list that is no longer renewed is seen here before it reaches a result."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import NamedTuple

from finbuzz.data.found import Ask, Found, broken
from finbuzz.data.order import PRESS

CHECK = "check"
"""The dataset name of a request that only checks the source."""
EVERY = timedelta(7)


class Canary(NamedTuple):
    dataset: str
    key: str
    low: float
    high: float
    """The limits are wide on purpose. Outside them the unit or the meaning has changed."""
    market: str = ""
    name: str = ""
    """Which figure to look at. Empty: prices."""
    on: date | None = None
    """Look at this day. None: at the newest one, which may be `late` days old."""
    late: int = 10
    title: str = ""
    """The official name, where the source is asked with it."""


CANARIES = {
    # Before the 1:1 bonus of September 2018. A price near 517 would mean that we lost the bonus.
    "yahoo": Canary("prices", "INFY", 1000, 1070, "IN", on=date(2018, 1, 1)),
    "nse_files": Canary("cash", "INFY", 100, 20000, "IN"),
    "mfapi": Canary("values", "120505", 20, 2000, "FUND"),
    "amfi": Canary("values", "120505", 20, 2000, "FUND"),
    "mospi": Canary("cpi", "", -5, 25, name="in.cpi_yoy", late=80),
    "treasury": Canary("yields", "", 0.1, 20, name="us.10y"),
    "cftc": Canary("positions", "gold", 1e4, 5e6, name="cot.gold.open_interest", late=30),
    "bls": Canary("labor", "", 1, 25, name="us.unemployment", late=100),
    "nyfed": Canary("funds", "", 0, 20, name="us.fed_funds"),
    "rbi_rates": Canary("rates", "", 1, 20, name="in.10y"),
    "nsdl": Canary("flows", "", -1e5, 1e5, name="in.fpi_equity_net"),
    "frankfurter": Canary("rates", "USD", 50, 200, name="fx.usdinr"),
    "binance": Canary("prices", "BTC-USD", 1e3, 1e7, "CRYPTO"),
    "coingecko": Canary("coin", "BTC-USD", 1e3, 1e7, name="crypto.btcusd"),
    "sec": Canary("figures", "AAPL", 5e10, 5e12, "US", "revenue", late=500),
    "alpaca": Canary("prices", "AAPL", 10, 5000, "US"),
    "fmp": Canary("prices", "AAPL", 10, 5000, "US"),
    "upstox": Canary("prices", "INFY", 100, 20000, "IN"),
}
MEMBERS = {"index_history": Canary("members", "NIFTY50", 48, 52, "IN", late=120)}
FEEDS = {"nse_feed": Canary("news", "actions", 1, 1e4, late=30),
         "google_news": Canary("news", "RELIANCE", 1, 1e4, "IN",
                                title="Reliance Industries Limited"),
         **{paper: Canary("news", "", 1, 1e4) for paper in PRESS},
         "rbi_feed": Canary("news", "press", 1, 1e4, late=30),
         "sebi_feed": Canary("news", "", 1, 1e4, late=30)}  # fmt: skip
ALL = CANARIES | MEMBERS | FEEDS
SHORT = timedelta(40)


def question(source: str) -> Ask:
    asked, today = ALL[source], date.today()
    start = asked.on or today - max(timedelta(asked.late), SHORT)
    return Ask(source, asked.dataset, asked.market, asked.key, start, None, name=asked.title)


def judge(source: str, found: Found) -> str:
    """A short text for the Sources page. Raises when the answer is not what was agreed. Nothing of
    the reply is in it: the page and a model may see it, whatever the source's terms are."""
    asked = ALL[source]
    if source in MEMBERS:
        rows = [(m.known_to, 1.0) for m in found.members if m.until is None]
        day, value = max((d for d, _ in rows), default=date.min), float(len(rows))
    elif source in FEEDS:
        day = max((n.published_at.date() for n in found.news), default=date.min)
        value = float(len(found.news))
    else:
        day, value = _one(asked, found)
    if not asked.low <= value <= asked.high:
        raise broken(
            f"the check of {asked.name or asked.key} is outside {asked.low:g} to {asked.high:g}: "
            "its unit or meaning may have changed"
        )
    if asked.on is None and day < date.today() - timedelta(asked.late):
        raise broken(f"its newest answer is over {asked.late} days old, so it is no longer renewed")
    return "answered as agreed"


def _one(asked: Canary, found: Found) -> tuple[date, float]:
    rows: Iterable[tuple[date, float]]
    if asked.name:
        rows = [(f.period_end, f.value) for f in found.figures if f.name == asked.name]
    else:
        rows = [(r.bar.day, r.bar.close) for r in found.prices]
    rows = [r for r in rows if asked.on in (None, r[0])]
    if not rows:
        raise broken(f"the check found no {asked.name or 'price of ' + asked.key}")
    return max(rows)

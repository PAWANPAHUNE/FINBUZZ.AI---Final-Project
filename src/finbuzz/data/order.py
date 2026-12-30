"""Which source is asked first, which next, and when an answer is new enough."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

INDIA, NEW_YORK = ZoneInfo("Asia/Kolkata"), ZoneInfo("America/New_York")

PRICES: dict[str, tuple[str, ...]] = {
    "IN": ("yahoo", "nse_files", "upstox", "fyers", "angel"),
    "US": ("yahoo", "alpaca", "fmp"),
    "CRYPTO": ("yahoo", "binance"),
    "FX": ("yahoo",),
    "GLOBAL": ("yahoo",),
}
"""Yahoo is first because it is the only one that also gives every split and dividend."""
SPLITS_FROM = "yahoo"
FIGURES = {"IN": ("nse_files", "yahoo"), "US": ("sec", "fmp", "yahoo")}
SAVED = frozenset({"nse_files", "you"})
"""Never asked during a question: they hold what the daily pass fetched and what the user saved."""
COMES = ("Finbuzz fetches NSE's daily files by itself each evening after 18:30, and at first those "
         "of the last three months, a few at a time")  # fmt: skip
NOW = 'To have it at once, choose "Get today\'s files now" on the page Sources'
PRESS = ("economic_times", "mint", "businessline", "cnbctv")
COMPANY_FEEDS = (
    ("nse_feed", "announcements"), ("nse_feed", "results"), ("nse_feed", "board_meetings"),
    ("nse_feed", "actions"), *((paper, "") for paper in PRESS),
)  # fmt: skip
"""They tell of many companies at once; each item is given the shares it plainly names."""
NEWS_FEEDS = (
    ("rbi_feed", "press"), ("rbi_feed", "notifications"), ("sebi_feed", ""), *COMPANY_FEEDS,
)  # fmt: skip
"""Source and which of its feeds."""

# When a day's price is final, in the market's own time.
CLOSES = {
    "IN": (time(16, 30), INDIA), "US": (time(16, 30), NEW_YORK), "FX": (time(17, 30), NEW_YORK),
    "GLOBAL": (time(17, 30), NEW_YORK), "CRYPTO": (time(0, 15), UTC),
}  # fmt: skip


class Path(NamedTuple):
    source: str
    dataset: str
    key: str = ""
    every: timedelta = timedelta(hours=12)
    by_month: bool = False
    """The newest value and each month are questions of their own."""


DAY = timedelta(1)
_MOSPI = {
    "cpi": ("in.cpi_yoy", "in.cpi_index_2012", "in.cpi_index_2024"),
    "food_cpi": ("in.food_cpi_yoy", "in.food_cpi_index_2012", "in.food_cpi_index_2024"),
    "iip": ("in.iip_yoy", "in.iip_index_2011_12", "in.iip_index_2022_23"),
    "gdp": ("in.gdp_real", "in.gdp_nominal", "in.gdp_real_yoy", "in.gdp_nominal_yoy"),
}
RATES, FLOWS = Path("rbi_rates", "rates"), Path("nsdl", "flows", by_month=True)
COT_PARTS = ("", ".commercial_net", ".small_net", ".spec_long", ".spec_short", ".open_interest")


def _series() -> dict[str, Path]:
    from finbuzz.data.adapters import flows, rbi
    from finbuzz.data.adapters.america import BLS, CONTRACTS, YIELDS
    from finbuzz.data.adapters.money import COINS, FX

    return {
        **{n: Path("mospi", d, every=DAY) for d, names in _MOSPI.items() for n in names},
        **{n: Path("treasury", "yields") for n in YIELDS.values()},
        **{n: Path("bls", "labor", every=DAY) for n, _ in BLS.values()},
        "us.fed_funds": Path("nyfed", "funds"),
        **dict.fromkeys(rbi.SERIES, RATES),
        **dict.fromkeys(flows.SERIES, FLOWS),
        **{f"cot.{k}{p}": Path("cftc", "positions", k) for k in CONTRACTS for p in COT_PARTS},
        **{f"fx.{c.lower()}inr": Path("frankfurter", "rates", c) for c in FX},
        **{f"crypto.{c.split('-')[0].lower()}usd": Path("coingecko", "coin", c) for c in COINS},
    }


MONTHS_BACK = 2
"""Enough for sums of a month at any day of it."""
SETTLED = timedelta(8)
"""So long after its end a month may still be corrected."""


def months(today: date) -> dict[str, date | None]:
    """The months to ask for, newest first, and since which day an answer is final. None: the month
    goes on."""
    found: dict[str, date | None] = {f"{today:%Y-%m}": None}
    first = today.replace(day=1)
    for _ in range(MONTHS_BACK):
        end, first = first, (first - DAY).replace(day=1)
        found[f"{first:%Y-%m}"] = end + SETTLED
    return found


def series() -> dict[str, Path]:
    """Every economic series a source answers. Others come from the rule book or a saved file."""
    return _series()


def over(market: str, now: datetime) -> date:
    """The newest calendar day that is over in this market. In the evening in India, New York's day
    is not."""
    at, zone = CLOSES.get(market, CLOSES["IN"])
    here = now.astimezone(zone)
    if market == "CRYPTO":  # Its day ends at midnight, some minutes before the price is final.
        return here.date() - (DAY if here.time() >= at else 2 * DAY)
    return here.date() if here.time() >= at else here.date() - DAY


def settled(market: str, day: date, now: datetime) -> tuple[date, datetime]:
    """The newest weekday up to `day` whose prices are final, and since when."""
    at, zone = CLOSES[market]
    while True:
        # A coin's day ends at midnight, so its price is final on the next day.
        final = datetime.combine(day + DAY if market == "CRYPTO" else day, at, zone)
        if final <= now and (market == "CRYPTO" or day.weekday() < 5):
            return day, final
        day -= DAY

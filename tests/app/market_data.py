"""SYNTHETIC: a small Indian market with an index, its members and its sectors. For tests only."""

from __future__ import annotations

import random
from datetime import date

from finbuzz.data.contracts import Bar
from finbuzz.services.registry import get

from .fake_data import ALL_RIGHTS, FakeData, weekdays
from .service_help import run_capability

START = date(2023, 1, 2)
SECTORS = {"NIFTYIT": 6, "NIFTYBANK": 6, "NIFTYFMCG": 6, "NIFTYPHARMA": 6, "NIFTYENERGY": 6}
NO_HOLIDAYS = "calendar.in.holidays"


def names() -> list[str]:
    return [f"{sector[5:]}{n}" for sector, count in SECTORS.items() for n in range(count)]


def small_market(
    days: int = 420, trends: dict[str, float] | None = None, wiggle: float = 0.6,
    data: FakeData | None = None, rights=ALL_RIGHTS,
) -> FakeData:  # fmt: skip
    """`trends`: percent a day for each sector. The clock stands on the last day."""
    trends = trends or {}
    fake = data or FakeData(today=weekdays(START, days)[-1], rights=rights)
    for n, name in enumerate(names()):
        sector = "NIFTY" + name.rstrip("0123456789")
        fake.share(name, start=START, days=days, trend=trends.get(sector, 0.05), wiggle=wiggle,
                   seed=n + 1, sector=sector)  # fmt: skip
    fake.index("NIFTY50", names(), since=START)
    for sector in SECTORS:
        fake.index(sector, [s for s in names() if s.startswith(sector[5:])], since=START)
    index_prices(fake, "NIFTY50", days, 7)
    for n, sector in enumerate(SECTORS):
        index_prices(fake, sector, days, 20 + n, trends.get(sector, 0.05))
    return fake


def index_prices(
    fake: FakeData, name: str, days: int, seed: int, trend: float = 0.05, wild: float = 0.9,
    market="IN",
) -> None:  # fmt: skip
    """An index whose volume changes from day to day, as a real one's does."""
    chance = random.Random(seed)
    price, rows = 100.0, []
    for day in weekdays(START, days):
        before, price = price, price * (1 + (trend + chance.gauss(0, wild)) / 100)
        rows.append(Bar(day=day, open=before, high=max(before, price) * 1.002,
                        low=min(before, price) * 0.998, close=price,
                        volume=1e6 * chance.uniform(0.7, 1.4)))  # fmt: skip
    fake.share(name, start=START, closes=[1.0], kind="index", market=market)
    fake.bars_of(name, rows, market)


def run_on_last_day(db, user, capability_id: str, given: dict, *, data: FakeData, **more) -> dict:
    """As `run_capability`, for the last day of the made-up market unless `on` says another."""
    takes = get(capability_id).takes.model_fields
    day = {"on": str(data.today)} if "on" in takes else {}
    return run_capability(db, user, capability_id, {**day, **given}, data=data, **more)

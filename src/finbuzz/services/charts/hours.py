"""One trading day in steps of five minutes: when it opens and closes, and its chart."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pandas as pd
import pandas_market_calendars

from finbuzz.data.contracts import Slot
from finbuzz.services import saving
from finbuzz.services.candles import candles
from finbuzz.services.kit import Chart

CLOSE = {"IN": time(15, 30), "US": time(16, 0)}


def hours(day: date, market: str) -> tuple[datetime, datetime]:
    """The normal hours. New York closes early on some days, and its own calendar says when."""
    zone = saving.ZONES[market]
    if market == "US":
        table = pandas_market_calendars.get_calendar("NYSE").schedule(day, day)
        if len(table):
            opens, closes = table.iloc[0][["market_open", "market_close"]]
            return (opens.to_pydatetime().astimezone(zone),
                    closes.to_pydatetime().astimezone(zone))  # fmt: skip
    return (datetime.combine(day, saving.OPENS[market], zone),
            datetime.combine(day, CLOSE[market], zone))  # fmt: skip


def day_chart(
    title: str, rows: Sequence[Slot], zone: ZoneInfo, money: str, *,
    lines: Mapping[str, Sequence[float]] | None = None, marks: list[dict] | None = None,
) -> Chart:  # fmt: skip
    """Candles named by the time they start. Each line has one value for each of `rows`."""
    held = pd.DataFrame([s.model_dump() for s in rows], columns=list(Slot.model_fields))
    held.index = pd.to_datetime(held.pop("start"), utc=True)
    drawn = {name: pd.Series(list(v), held.index) for name, v in (lines or {}).items()}
    made = candles(title, held, money, drawn, marks)
    return made.model_copy(update={"x": [f"{s.start.astimezone(zone):%H:%M}" for s in rows]})

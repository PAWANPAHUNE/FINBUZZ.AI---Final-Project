"""Daily prices as a table and as a chart."""

from __future__ import annotations

import pandas as pd

from finbuzz.data.contracts import Bars
from finbuzz.services.kit import Chart

SIDES = ("open", "high", "low", "close")


def frame(bars: Bars) -> pd.DataFrame:
    return pd.DataFrame(
        [[r.open, r.high, r.low, r.close, r.volume] for r in bars.rows],
        columns=[*SIDES, "volume"], index=pd.DatetimeIndex([r.day for r in bars.rows]),
    ).astype(float)  # fmt: skip


def candles(
    title: str, shown: pd.DataFrame, unit: str, lines: dict[str, pd.Series] | None = None,
    marks: list[dict] | None = None,
) -> Chart:  # fmt: skip
    """Candles with lines over them. A day without a value of a line stays empty."""
    series = {name: [round(v, 4) for v in shown[name]] for name in SIDES}
    for name, values in (lines or {}).items():
        held = values.reindex(shown.index)
        series[name] = [None if pd.isna(v) else round(v, 4) for v in held]
    return Chart(title=title, kind="candles", x=[d.date() for d in shown.index], series=series,
                 unit=unit, marks=marks or [])  # fmt: skip

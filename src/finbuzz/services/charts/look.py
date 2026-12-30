"""A chart of a share with its trend, its levels and what would change the picture."""

from __future__ import annotations

from typing import Literal

import pandas as pd
from pydantic import Field

from finbuzz.finance import indicators, patterns
from finbuzz.finance.patterns import Level
from finbuzz.services.charts.common import SERVICE, OneShare, Prices, candles, prices
from finbuzz.services.kit import Answer, Chart, Context, Fact, Table, capability
from finbuzz.services.words import show

SESSIONS, LEAST = 780, 30
SHOWN = {"day": 130, "week": 104}
AVERAGES = {"day": (50, 200), "week": (10, 40)}
"""The weekly pair covers the same time as the daily one."""
MOST_LEVELS = 3
SIDEWAYS = {"up": "in an uptrend", "down": "in a downtrend", "sideways": "without a clear trend",
            "not known": "too new on the exchange to name a trend"}  # fmt: skip


class ChartInput(OneShare):
    each: Literal["day", "week"] = Field("day", description="One candle for each day or each week")


@capability(
    id="charts.look", service=SERVICE, title="Chart with trend and levels",
    does="Candles with averages, the levels where the price turned before, momentum, volume, and "
    "what would change the picture. Everything is calculated from prices, nothing is read from a "
    "picture", items=("skill:technical-analyst",), example={"symbol": "INFY"},
)  # fmt: skip
def look(ctx: Context, given: ChartInput) -> Answer:
    held = prices(ctx, given, SESSIONS, LEAST)
    bars, notes = held.frame, list(held.notes)
    if given.each == "week":
        bars = patterns.weekly(bars)
        notes.append("The last candle is the week so far.")
    short, long = AVERAGES[given.each]
    lines = {f"average of {n} {given.each}s": indicators.sma(bars["close"], n)
             for n in (short, long)}  # fmt: skip
    way = patterns.trend(bars["close"], short, long)
    wide = indicators.atr(bars).iloc[-1]
    found = patterns.levels(bars, wide / 2) if pd.notna(wide) else []
    below, above = patterns.around(found, held.last)
    below, above = below[:MOST_LEVELS], above[:MOST_LEVELS]
    marks = [{"y": round(x.price, 2), "label": show(round(x.price, 2), held.currency)}
             for x in (*below, *above)]  # fmt: skip
    shown = bars.iloc[-SHOWN[given.each] :]
    momentum = indicators.rsi(bars["close"])
    facts, data = _state(held, bars, momentum, wide, given.each)
    if way == "not known":
        notes.append(f"A trend needs {long} {given.each}s of prices.")
    if not found:
        notes.append("No level was found: the price has not turned clearly yet.")
    notes.append("A level is a price where at least one turn happened. It tells where others may "
                 "act, not where the price will go.")  # fmt: skip
    tables = [_levels(below, above, held)] if found else []
    return Answer(
        headline=f"{held.symbol} closed at {show(held.last, held.currency)} on "
        f"{held.day:%d %b %Y}, {SIDEWAYS[way]}.",
        facts=facts,
        charts=[
            candles(f"One candle for each {given.each}", shown, held.currency, lines, marks),
            Chart(title="Momentum (RSI)", x=[d.date() for d in shown.index],
                  series={"RSI": _plain(momentum.reindex(shown.index))},
                  marks=[{"y": 70, "label": "70"}, {"y": 30, "label": "30"}]),
            Chart(title="Shares traded", kind="bar", x=[d.date() for d in shown.index],
                  series={"Volume": [int(v) for v in shown["volume"]]}),
        ],
        tables=[*tables, _changes(below, above, held)] if found else [],
        notes=notes, output_class="calculation", as_of=held.day, market=held.market,
        data={"symbol": held.symbol, "day": held.day, "close": held.last, "trend": way, **data,
              "support": [x.price for x in below], "resistance": [x.price for x in above]},
    )  # fmt: skip


def _plain(values: pd.Series) -> list[float | None]:
    return [None if pd.isna(v) else round(float(v), 2) for v in values]


def _state(held: Prices, bars, momentum, wide, each: str) -> tuple[list[Fact], dict]:
    year = indicators.year_range(held.frame).iloc[-1]
    volume = indicators.volume_ratio(bars).iloc[-1]
    rsi = momentum.iloc[-1]

    def known(value: float, times: float = 1) -> float | None:
        return None if pd.isna(value) else round(float(value) * times, 2)

    data = {"rsi": known(rsi), "usual_move": known(wide), "year_high": known(year["high"]),
            "year_low": known(year["low"]), "below_year_high_pct": known(year["below_high"], 100),
            "volume_ratio": known(volume)}  # fmt: skip
    facts = [
        Fact(label="Momentum (RSI)", value=data["rsi"],
             how="above 70 is stretched upward, below 30 downward"),
        Fact(label=f"Usual move of a {each} (ATR)", value=data["usual_move"], unit=held.currency),
        Fact(label="Highest price of the year", value=data["year_high"], unit=held.currency),
        Fact(label="Distance from it", value=data["below_year_high_pct"], unit="%"),
        Fact(label=f"Volume against its usual {each}", value=data["volume_ratio"], unit="times"),
    ]  # fmt: skip
    return facts, data


def _levels(below: list[Level], above: list[Level], held: Prices) -> Table:
    sides = [("above", x) for x in reversed(above)] + [("below", x) for x in below]
    rows = [[side, round(x.price, 2), round(100 * (x.price / held.last - 1), 2), x.touches,
             x.last.date()] for side, x in sides]  # fmt: skip
    return Table(title="Levels, highest first", rows=rows,
                 columns=["Side", "Price", "From the close", "Turns there", "Last known turn"],
                 units=["", held.currency, "%", "", ""])  # fmt: skip


def _changes(below: list[Level], above: list[Level], held: Prices) -> Table:
    def text(found: list[Level], n: int) -> str:
        return show(round(found[n].price, 2), held.currency) if len(found) > n else "none known"

    up, down = text(above, 0), text(below, 0)
    return Table(
        title="What would change the picture", columns=["If it closes", "Next level", "Wrong if"],
        rows=[[f"above {up}", text(above, 1), f"it closes back below {up}"],
              [f"below {down}", text(below, 1), f"it closes back above {down}"]],
    )  # fmt: skip

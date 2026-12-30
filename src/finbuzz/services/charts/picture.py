"""A chart read from a picture, beside the same values calculated from prices.

Code measures the picture in the closed box; no model sees it. The prices decide: where the picture
and they differ, the picture was misread or shows something else.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.files import pictures, reader, store
from finbuzz.finance import indicators, patterns
from finbuzz.services.candles import SIDES, candles
from finbuzz.services.charts.common import SERVICE, OneShare, prices
from finbuzz.services.files import SOME_ID, FileInput
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Table, capability
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

NEAR = 0.5
"""Percent. Closer than this counts as the same value."""
FITS = 0.95
SHORT, LONG = 20, 50
EARLIER = 5
CLOSE = 6
"""Dots from candle to candle. Below this single candles are read wrongly now and then."""


class PictureInput(FileInput):
    symbol: Symbol | None = Field(
        None, description="Exchange symbol of the share in the picture, to compare it with prices. "
        "Empty: the picture is only read",
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    last_day: date | None = Field(
        None, description="Day of the last candle in the picture. Needed for the comparison"
    )
    first_day: date | None = Field(
        None, description="First day in the picture. Needed only when it shows a line, because "
        "days cannot be counted there",
    )  # fmt: skip
    each: Literal["day", "week"] = Field("day", description="One candle for each day or each week")


@capability(
    id="charts.from_picture", service=SERVICE, title="Read a chart from a picture",
    does="Reads the price scale and the candles or the line in a screenshot of a chart, and "
    "compares every value with the calculated prices of the share", private=True, slow=True,
    items=("skill:technical-analyst", "X-DIV-06"), example={"file": SOME_ID},
)  # fmt: skip
def from_picture(ctx: Context, given: PictureInput) -> Answer:
    if given.symbol and not given.last_day:
        raise CannotDo("type the day of the last candle in the picture. Without it the picture "
                       "cannot be compared with prices", "day_missing")  # fmt: skip
    ctx.progress("Measuring the picture in a closed box")
    try:
        held = store.read(ctx.db, ctx.tenant_id, given.file)
        ctx.source(store.source(held.about))
        found = pictures.read(held.content)
    except store.NoFile as error:
        raise CannotDo(str(error), "no_file") from None
    except reader.Unreadable as error:
        raise CannotDo(str(error), "unreadable") from None
    read, notes = _table(found), _said(found)
    if held.content.startswith(b"\xff\xd8"):
        notes.append("The picture is a JPEG, which blurs thin lines, so single candles can be "
                     "misread. A screenshot saved as PNG is read better.")  # fmt: skip
    if not given.symbol:
        return _alone(found, read, notes)
    if found.kind == "line" and not given.first_day:
        raise CannotDo("the picture shows a line, in which days cannot be counted. Type the first "
                       "day in the picture too", "day_missing")  # fmt: skip
    return _compared(ctx, given, found, read, notes)


def _table(found: pictures.Picture) -> pd.DataFrame:
    """One row for each candle or dot. Open and close are empty when the colours do not tell."""
    rows = pd.DataFrame([r.model_dump() for r in found.rows]).set_index("place")
    return rows[list(SIDES)].astype(float)


def _said(found: pictures.Picture) -> list[str]:
    notes = [
        "A program measured the picture. No model saw it, and no word in it was used.",
        f"One dot of this picture is {found.dot:.2f}% of the price, so no value can be read more "
        "closely than that.",
        f"{found.marks} of the {found.seen} prices written at its edge lie on one scale"
        + (", whose steps grow with the price." if found.scale == "log" else "."),
    ]
    if found.kind == "candles" and found.rows[-1].close is None:
        notes.append("Which colour stands for a rise is not clear, so no opening and closing "
                     "prices are given.")  # fmt: skip
    if found.kind == "candles" and found.apart < CLOSE:
        notes.append("The candles stand very close together, so single ones can be misread. Show "
                     "fewer days, or make the picture larger.")  # fmt: skip
    if found.kind == "line":
        notes.append(
            "The line shows closing prices only. Highest and lowest are those of the line. For "
            "each day counts how far the line passes by its closing price."
        )
    return notes


def _known(value: float) -> float | None:
    return None if pd.isna(value) else round(float(value), 2)


def _lost(found: pictures.Picture) -> str:
    if not found.empty:
        return ""
    return f" {found.empty} candle{'s' if found.empty > 1 else ''} could not be read."


def _alone(found: pictures.Picture, read: pd.DataFrame, notes: list[str]) -> Answer:
    low, high, last = _known(read["low"].min()), _known(read["high"].max()), read["close"].iloc[-1]
    what = f"{len(read)} candles" if found.kind == "candles" else "a line"
    facts = [Fact(label="Highest price", value=high), Fact(label="Lowest price", value=low),
             Fact(label="Last close", value=_known(last))]  # fmt: skip
    if found.kind == "candles":
        facts.append(Fact(label="Candles", value=len(read)))
    return Answer(
        headline=f"The picture shows {what} between {show(low)} and {show(high)}.{_lost(found)} "
        "Nothing was compared with real prices.",
        facts=facts, charts=[_again(found, read)],
        notes=[*notes, "Type the share and the day of the last candle to compare."],
        status="partial" if found.empty else "ok",
        reason_code="candles_missing" if found.empty else "",
        data={"kind": found.kind, "high": high, "low": low, "close": _known(last),
              "candles": len(read)},
    )  # fmt: skip


def _again(found: pictures.Picture, read: pd.DataFrame) -> Chart:
    x = [int(p) + 1 for p in read.index]
    if found.kind == "candles" and read["close"].notna().all():
        return Chart(title="What was read from the picture", kind="candles", x=x,
                     series={n: [round(v, 4) for v in read[n]] for n in SIDES})  # fmt: skip
    shown = {"close": "close"} if found.kind == "line" else {"high": "highest", "low": "lowest"}
    return Chart(title="What was read from the picture", x=x,
                 series={said: [round(v, 4) for v in read[n]]
                         for n, said in shown.items()})  # fmt: skip


# Beside the prices


def _compared(ctx: Context, given: PictureInput, found: pictures.Picture, read: pd.DataFrame,
              notes: list[str]) -> Answer:  # fmt: skip
    places = int(read.index[-1]) + 1
    if found.kind == "line":
        assert given.first_day and given.last_day
        if given.first_day >= given.last_day:
            raise CannotDo("the first day in the picture must lie before the last one")
        wanted = (given.last_day - given.first_day).days
    else:
        wanted = places * (7 if given.each == "week" else 1)
    share = OneShare(symbol=given.symbol, market=given.market, on=given.last_day)
    held = prices(ctx, share, wanted + 5 * EARLIER, 1)
    right = patterns.weekly(held.frame) if given.each == "week" else held.frame
    if found.kind == "line":
        read, places = _by_day(read, right, pd.Timestamp(given.first_day))
    if len(right) < places:
        raise DataGap("short_history", f"the picture shows {places} {given.each}s and only "
                      f"{len(right)} are known for {held.symbol}")  # fmt: skip
    shown = right.iloc[-places:]
    off = _off(read, shown, found.kind)
    values = off.stack()
    near = max(NEAR, 2 * found.dot)
    away = int((values.abs() > near).sum())
    fits = away <= (1 - FITS) * len(values)
    if not fits:
        notes += _why(read, right, places, found, given.each, near)
    unit, said = held.currency, f"{len(values) - away} of {len(values)} values lie within {near:g}%"
    table = _side_by_side(read, shown, found.kind, held.currency)
    status = "ok" if fits and not found.empty else "partial"
    drawn = read.set_index(shown.index[read.index.astype(int)])
    charts = [candles("What was read from the picture", drawn, unit)] if (
        found.kind == "candles" and read["close"].notna().all()) else []  # fmt: skip
    return Answer(
        headline=(
            f"The picture {'fits' if fits else 'does not fit'} the prices of {held.symbol} from "
            f"{shown.index[0]:%d %b %Y} to {held.day:%d %b %Y}: {said}.{_lost(found)}"
        ),
        facts=[
            Fact(label="Values compared", value=len(values)),
            Fact(label=f"Values more than {near:g}% away", value=away),
            Fact(label="Middle distance", value=round(float(values.abs().median()), 3), unit="%"),
            Fact(label="Largest distance", value=round(float(values.abs().max()), 2), unit="%"),
            Fact(label="Candles" if found.kind == "candles" else "Days of the line",
                 value=len(read)),
        ],
        tables=[table], charts=charts,
        notes=[*notes, "The calculated prices count. The picture is only as good as its reading.",
               *held.notes],
        status=status, reason_code="" if status == "ok" else "candles_missing" if fits
        else "picture_does_not_fit",
        as_of=held.day, market=held.market,
        data={"symbol": held.symbol, "fits": fits, "values": len(values), "away": away,
              "first_day": shown.index[0].date(), "last_day": shown.index[-1].date(),
              "rows": {r[0]: r[1:] for r in table.rows}},
    )  # fmt: skip


def _by_day(read: pd.DataFrame, right: pd.DataFrame, first: pd.Timestamp):
    """The line at each day of the exchange. The days stand at equal distances."""
    days = int((right.index >= first).sum())
    if days < 2:
        raise DataGap("short_history", "no prices are known for the days in the picture")
    dots = [round(i * (len(read) - 1) / (days - 1)) for i in range(days)]
    # Between two dots the line can rise steeply: high and low are where it passes at that day.
    near = read.assign(high=read["high"].rolling(3, center=True, min_periods=1).max(),
                       low=read["low"].rolling(3, center=True, min_periods=1).min())  # fmt: skip
    return near.iloc[dots].reset_index(drop=True), days


def _off(read: pd.DataFrame, shown: pd.DataFrame, kind: str) -> pd.DataFrame:
    """How far each read value lies from the calculated one, in percent."""
    beside = shown.reset_index(drop=True).reindex(read.index)
    if kind == "line":  # How far the line passes by the closing price.
        passed = beside["close"].clip(read["low"], read["high"])
        return ((passed / beside["close"] - 1) * 100).to_frame("close")
    names = [n for n in SIDES if read[n].notna().any()]
    return (read[names] / beside[names] - 1) * 100


def _why(read, right, places: int, found: pictures.Picture, each: str, near: float) -> list[str]:
    for back in range(1, min(EARLIER, len(right) - places) + 1):
        before = right.iloc[-places - back : -back]
        off = _off(read, before, found.kind).stack().abs()
        if (off <= near).mean() >= FITS:
            return [f"It does fit when the last candle is of {before.index[-1]:%d %b %Y}. Type "
                    "that day."]  # fmt: skip
    times = 1 + _off(read, right.iloc[-places:], found.kind).stack() / 100
    usual = float(times.median())
    if ((times / usual - 1).abs() * 100 <= near).mean() >= FITS:
        return [f"The picture shows prices {show(round(usual, 3))} times as high on every {each}. "
                "So looks a chart from before a split or bonus, or one that is corrected in "
                "another way."]  # fmt: skip
    return ["Look whether the share and the last day are right, and whether one candle is a day or "
            "a week."]  # fmt: skip


def _side_by_side(read: pd.DataFrame, shown: pd.DataFrame, kind: str, unit: str) -> Table:
    highs, lows = ("close", "close") if kind == "line" else ("high", "low")
    pairs = [
        ("Highest price", read["high"].max(), shown[highs].max()),
        ("Lowest price", read["low"].min(), shown[lows].min()),
        ("First close", read["close"].iloc[0], shown["close"].iloc[0]),
        ("Last close", read["close"].iloc[-1], shown["close"].iloc[-1]),
    ]
    if kind == "candles" and read["close"].notna().all():
        for name, a, b in zip(("Nearest level below", "Nearest level above"),
                              _levels(read), _levels(shown), strict=True):  # fmt: skip
            pairs.append((name, a, b))
    rows: list[list] = [
        [
            name,
            _known(a),
            _known(b),
            None if pd.isna(a) or pd.isna(b) else round(100 * (a / b - 1), 2),
        ]
        for name, a, b in pairs
    ]
    if read["close"].notna().all():
        trends = [patterns.trend(t["close"].reset_index(drop=True), SHORT, LONG)
                  for t in (read, shown)]  # fmt: skip
        rows.append([f"Trend by the averages of {SHORT} and {LONG}", *trends, None])
    return Table(title="Read and calculated", rows=rows,
                 columns=["Value", "Read from the picture", "Calculated from prices", "Distance"],
                 units=["", unit, unit, "%"])  # fmt: skip


def _levels(bars: pd.DataFrame) -> tuple[float, float]:
    """The same rule for both sides: a turn, and half a usual move around it."""
    dated = bars[list(SIDES)].set_axis(pd.date_range("2000-01-01", periods=len(bars)))
    wide = indicators.atr(dated).iloc[-1]
    if pd.isna(wide):
        return float("nan"), float("nan")
    below, above = patterns.around(patterns.levels(dated, wide / 2), dated["close"].iloc[-1])
    first = [x[0].price if x else float("nan") for x in (below, above)]
    return first[0], first[1]

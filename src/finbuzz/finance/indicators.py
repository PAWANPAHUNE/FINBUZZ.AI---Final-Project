"""Chart indicators on daily bars, oldest first.

Each value uses its own day and earlier days only. Days before an indicator has enough history
are missing (NaN), never zero. Frames have the columns open, high, low, close, volume.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

YEAR = pd.DateOffset(years=1)


def sma(values: pd.Series, length: int) -> pd.Series:
    return values.rolling(length).mean()


def _smooth(values: pd.Series, length: int, weight: float) -> pd.Series:
    """Exponential smoothing whose first value is the plain average of the first `length` ones."""
    held = values.to_numpy(dtype=float)
    out = np.full(len(held), np.nan)
    known = np.flatnonzero(~np.isnan(held))
    if len(known) >= length:
        at = known[0] + length - 1
        out[at] = held[known[0] : at + 1].mean()
        for i in range(at + 1, len(held)):
            out[i] = out[i - 1] + weight * (held[i] - out[i - 1])
    return pd.Series(out, index=values.index)


def ema(values: pd.Series, length: int) -> pd.Series:
    return _smooth(values, length, 2 / (length + 1))


def wilder(values: pd.Series, length: int) -> pd.Series:
    """Wilder's average: each new day counts for one part in `length`."""
    return _smooth(values, length, 1 / length)


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    """Wilder's RSI. 100 when there was no fall at all, 50 when the price never moved."""
    change = close.diff()
    up, down = wilder(change.clip(lower=0), length), wilder(-change.clip(upper=0), length)
    total = up + down
    return (100 * up / total.where(total > 0)).where(total != 0, 50.0).where(total.notna())


def true_range(bars: pd.DataFrame) -> pd.Series:
    """The first day has no earlier close, so it is that day's high minus low."""
    before = bars["close"].shift()
    parts = [bars["high"] - bars["low"], (bars["high"] - before).abs(),
             (bars["low"] - before).abs()]  # fmt: skip
    return pd.concat(parts, axis=1).max(axis=1)


def atr(bars: pd.DataFrame, length: int = 14) -> pd.Series:
    return wilder(true_range(bars), length)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    smooth = ema(line, signal)
    return pd.DataFrame({"macd": line, "signal": smooth, "histogram": line - smooth})


def bollinger(close: pd.Series, length: int = 20, width: float = 2.0) -> pd.DataFrame:
    """Bands use the population spread, as John Bollinger defined them."""
    middle, spread = sma(close, length), close.rolling(length).std(ddof=0)
    lower, upper = middle - width * spread, middle + width * spread
    room = (upper - lower).where(upper > lower)
    return pd.DataFrame(
        {"lower": lower, "middle": middle, "upper": upper, "percent_b": (close - lower) / room,
         "bandwidth": (upper - lower) / middle}
    )  # fmt: skip


def adx(bars: pd.DataFrame, length: int = 14) -> pd.DataFrame:
    """Wilder's trend strength with its two direction lines."""
    up, down = bars["high"].diff(), -bars["low"].diff()
    plus = up.where((up > down) & (up > 0), 0.0).where(up.notna())
    minus = down.where((down > up) & (down > 0), 0.0).where(down.notna())
    # The first day has no earlier day to compare with, so it is left out of all three.
    spread = true_range(bars).where(up.notna())
    size = wilder(spread, length)
    size = size.where(size > 0)
    plus_di, minus_di = 100 * wilder(plus, length) / size, 100 * wilder(minus, length) / size
    total = plus_di + minus_di
    apart = (100 * (plus_di - minus_di).abs() / total.where(total > 0)).where(total != 0, 0.0)
    return pd.DataFrame(
        {"adx": wilder(apart.where(total.notna()), length), "plus_di": plus_di,
         "minus_di": minus_di}
    )  # fmt: skip


def obv(bars: pd.DataFrame) -> pd.Series:
    """Volume added on days that rise and taken off on days that fall. It starts at zero."""
    return (np.sign(bars["close"].diff()).fillna(0) * bars["volume"]).cumsum()


def vwap(bars: pd.DataFrame, length: int | None = None) -> pd.Series:
    """Average price weighted by volume, from the first bar or over the last `length` bars.

    On daily bars it uses (high + low + close) / 3, so it is close to the exchange's own figure,
    not equal to it.
    """
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3
    money, volume = typical * bars["volume"], bars["volume"]
    if length is None:
        money, volume = money.cumsum(), volume.cumsum()
    else:
        money, volume = money.rolling(length).sum(), volume.rolling(length).sum()
    return money / volume.where(volume > 0)


def relative_strength(close: pd.Series, benchmark: pd.Series, length: int) -> pd.Series:
    """How much more than the benchmark it grew over `length` bars: 0.05 is five percent more."""
    both = pd.concat([close, benchmark], axis=1, join="inner").dropna()
    mine, theirs = both.iloc[:, 0], both.iloc[:, 1]
    return (mine / mine.shift(length)) / (theirs / theirs.shift(length)) - 1


def floor_pivots(high: float, low: float, close: float) -> dict[str, float]:
    """Classic pivot levels for the next day, from one finished day."""
    pivot, span = (high + low + close) / 3, high - low
    return {
        "pivot": pivot, "r1": 2 * pivot - low, "s1": 2 * pivot - high, "r2": pivot + span,
        "s2": pivot - span, "r3": high + 2 * (pivot - low), "s3": low - 2 * (high - pivot),
    }  # fmt: skip


def swings(bars: pd.DataFrame, side: int = 3) -> pd.DataFrame:
    """Turning points: a high above (or a low below) `side` bars on both sides.

    A turn is only known `side` bars later, so its price stands on that later day.
    """
    out = {}
    for name, column, better in (("high", "high", np.greater), ("low", "low", np.less)):
        held = bars[column].to_numpy(dtype=float)
        found = np.full(len(held), np.nan)
        for at in range(side, len(held) - side):
            around = np.r_[held[at - side : at], held[at + 1 : at + side + 1]]
            if better(held[at], around).all():
                found[at + side] = held[at]
        out[name] = found
    return pd.DataFrame(out, index=bars.index)


def year_range(bars: pd.DataFrame) -> pd.DataFrame:
    """Highest and lowest price of the last calendar year, known after a full year of prices."""
    full = bars.index >= bars.index[0] + YEAR
    high, low = bars["high"].rolling("365D").max(), bars["low"].rolling("365D").min()
    made = pd.DataFrame({"high": high.where(full), "low": low.where(full)})
    made["below_high"] = bars["close"] / made["high"] - 1
    made["above_low"] = bars["close"] / made["low"] - 1
    return made


def volume_ratio(bars: pd.DataFrame, length: int = 50) -> pd.Series:
    """Today's volume against the average of the days before it."""
    usual = bars["volume"].rolling(length).mean().shift()
    return bars["volume"] / usual.where(usual > 0)

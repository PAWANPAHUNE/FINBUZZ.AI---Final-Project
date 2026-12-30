"""How many shares take part in a market's move. Method and thresholds of the original
market-breadth-analyzer, chosen on the S&P 500.

A reading uses its own day and earlier days only. A part without data is left out and the others
count for more; the original writes a neutral 50 in some places, which looks like a real reading.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

import pandas as pd
from scipy.signal import find_peaks

FAST, SLOW, OWN_AVERAGE = 8, 200, 200
FLIP = 0.001
"""The slow line must turn by so much before its trend counts as turned."""
APART, PROMINENCE, DEEP_PROMINENCE, DEEP = 50, 0.015, 0.02, 0.4
CYCLE_DAYS = 120
BACK = 5
LEVELS = ((0.70, 95), (0.60, 80), (0.50, 65), (0.40, 50), (0.30, 35), (0.20, 20))
GAPS = ((0.15, 95), (0.10, 80), (0.05, 65), (0.00, 50), (-0.05, 35), (-0.10, 20))
RANKS = ((80, 90), (60, 70), (40, 50), (20, 30))
WEIGHTS = {"level": 0.25, "crossover": 0.20, "cycle": 0.20, "bearish": 0.15, "percentile": 0.10,
           "divergence": 0.10}  # fmt: skip
ZONES = ((80, "Strong"), (60, "Healthy"), (40, "Neutral"), (20, "Weakening"), (0, "Critical"))


class Part(NamedTuple):
    score: float | None
    """None: this part could not be worked out."""
    says: str


def banded(value: float, bands: Sequence[tuple[float, float]], below: float) -> float:
    """The score of the first band whose start the value reaches."""
    return next((score for start, score in bands if value >= start), below)


def zone(score: float, zones: Sequence[tuple[float, str]] = ZONES) -> str:
    return next(name for start, name in zones if score >= start)


def weighted(parts: Mapping[str, Part], weights: Mapping[str, float]) -> float | None:
    """The average of the parts that are there, each with its weight. None without any."""
    there = {n: p.score for n, p in parts.items() if p.score is not None}
    total = sum(weights[n] for n in there)
    return round(sum(s * weights[n] / total for n, s in there.items()), 1) if total else None


@dataclass(frozen=True)
class Taking:
    """How many members are above their average on each day, and how many could be judged."""

    share: pd.Series
    counted: pd.Series
    members: pd.Series


def own_days(closes: pd.DataFrame, work: Callable[[pd.Series], pd.Series]) -> pd.DataFrame:
    """Works on the days on which each share has a price, so one missing day is not a gap of 200."""
    made = {s: work(closes[s].dropna()) for s in closes}
    return pd.DataFrame(made, index=closes.index, columns=closes.columns, dtype=float)


def above_average(closes: pd.DataFrame, member: pd.DataFrame, length: int = OWN_AVERAGE) -> Taking:
    """`closes`: corrected prices, one column for each share. `member`: was it in the index then?

    A share without a price on a day, or without enough earlier prices, is not judged.
    """
    average = own_days(closes, lambda c: c.rolling(length).mean())
    judged = member & closes.notna() & average.notna()
    count = judged.sum(axis=1)
    share = (judged & (closes > average)).sum(axis=1) / count.where(count > 0)
    return Taking(share, count, member.sum(axis=1))


def lines(share: pd.Series, price: pd.Series) -> pd.DataFrame:
    """The breadth index with its fast and slow line, its trend and its turning points."""
    fast = share.ewm(span=FAST, adjust=False).mean()
    slow = share.ewm(span=SLOW, adjust=False).mean()
    made = pd.DataFrame({"price": price, "raw": share, "fast": fast, "slow": slow})
    made["trend"] = _trend(slow)
    made["peak"] = _marks(slow, PROMINENCE)
    made["trough"] = _marks(-slow, PROMINENCE)
    made["deep"] = _marks(-fast.where(fast < DEEP, DEEP), DEEP_PROMINENCE)
    return made


def _trend(slow: pd.Series) -> list[int]:
    """1 rising, -1 falling, 0 not yet clear. It turns only after a move of `FLIP`."""
    made, now = [], 0
    top = bottom = float(slow.iloc[0])
    for value in slow:
        top, bottom = max(top, value), min(bottom, value)
        if now != 1 and value >= bottom + FLIP:
            now, top = 1, value
        elif now != -1 and value <= top - FLIP:
            now, bottom = -1, value
        made.append(now)
    return made


def _marks(values: pd.Series, prominence: float) -> pd.Series:
    """Turning points as far as they can be known at the end of the series."""
    found, _ = find_peaks(values.to_numpy(), distance=APART, prominence=prominence)
    return pd.Series([n in set(found) for n in range(len(values))], index=values.index)


def _way(rows: pd.DataFrame) -> float:
    return rows["fast"].iloc[-1] - rows["fast"].iloc[-1 - BACK]


def level(rows: pd.DataFrame) -> Part:
    if len(rows) <= BACK or not rows["trend"].iloc[-1]:
        return Part(None, "too few days")
    now, change, up = rows["fast"].iloc[-1], _way(rows), rows["trend"].iloc[-1] == 1
    extra = 0
    if change < 0:
        extra = -10 if now > 0.60 else 5 if now < 0.40 else 0
    elif change > 0 and now < 0.60:
        extra = 5
    base = round(0.70 * banded(now, LEVELS, 5) + 0.30 * (80 if up else 20))
    way = "rising" if change > 0 else "falling" if change < 0 else "flat"
    return Part(max(0, min(100, base + extra)), f"fast line {way}, slow line "
                f"{'rising' if up else 'falling'}")  # fmt: skip


def crossover(rows: pd.DataFrame) -> Part:
    if len(rows) <= BACK:
        return Part(None, "too few days")
    gap, rising = rows["fast"].iloc[-1] - rows["slow"].iloc[-1], _way(rows) > 0
    extra = 10 if gap < 0 and rising else -10 if gap > 0 and not rising else 0
    says = "fast line above the slow one" if gap >= 0 else "fast line below the slow one"
    says += {10: ", recovering", -10: ", weakening", 0: ""}[extra]
    return Part(max(0, min(100, banded(gap, GAPS, 5) + extra)), says)


# After a trough or a peak: up to so many days, the score when rising and when not.
AFTER = {
    "trough": ((20, 85, 30), (60, 75, 35), (CYCLE_DAYS, 65, 40)),
    "peak": ((20, 60, 20), (60, 45, 15), (CYCLE_DAYS, 50, 10)),
}


def cycle(rows: pd.DataFrame) -> Part:
    recent = rows.tail(CYCLE_DAYS)
    if len(rows) < 10:
        return Part(None, "too few days")
    for since in range(len(recent)):
        row = recent.iloc[-1 - since]
        kind = "peak" if row["peak"] else "trough" if row["trough"] or row["deep"] else ""
        if not kind:
            continue
        rising = _way(rows) > 0
        up, down = next((a, b) for most, a, b in AFTER[kind] if since <= most)
        extra = 10 if kind == "trough" and row["deep"] else 0
        way = "rising" if rising else "not rising"
        score = min(100, (up if rising else down) + extra)
        return Part(score, f"{since} days after a {kind}, {way}")
    return Part(None, f"no turning point in {CYCLE_DAYS} days")


def in_pink_zone(rows: pd.DataFrame) -> pd.Series:
    """The slow line falls and the fast one is below it."""
    return (rows["trend"] == -1) & (rows["fast"] < rows["slow"])


def bearish(rows: pd.DataFrame) -> Part:
    """The warning flag of the original's data. Without that flag this part cannot be scored: how
    its author works it out is not published."""
    if "bearish" not in rows or not rows["trend"].iloc[-1]:
        return Part(None, "the rule behind the original's warning flag is not published")
    now, up, warns = rows["fast"].iloc[-1], rows["trend"].iloc[-1] == 1, rows["bearish"].iloc[-1]
    if warns:
        score = (30 if up else 10) + (15 if now > 0.50 else -5 if now < 0.25 else 0)
    else:
        score = (85 if up else 50) - (10 if in_pink_zone(rows).iloc[-1] else 0)
    return Part(score, "warning flag on" if warns else "no warning flag")


def percentile(
    rows: pd.DataFrame, average_peak: float | None = None, average_trough: float | None = None
) -> Part:
    """Where today's fast line stands among all days that are there."""
    if len(rows) < SLOW:
        return Part(None, "too few days to compare with")
    now = rows["fast"].iloc[-1]
    rank = 100 * (rows["fast"] < now).sum() / len(rows)
    extra = 0
    if average_peak is not None and now >= average_peak * 0.95:
        extra = -10
    elif average_trough is not None and now <= average_trough * 1.05:
        extra = 10
    return Part(banded(rank, RANKS, 10) + extra, f"higher than on {rank:.0f}% of the days")


def _window(rows: pd.DataFrame, days: int) -> tuple[int, str]:
    first, last = rows.iloc[-days], rows.iloc[-1]
    move, change = 100 * (last["price"] / first["price"] - 1), last["fast"] - first["fast"]
    if move > 3 and change < -0.05:
        return 10, "the index rises while fewer shares take part"
    if move > 1 and change < -0.03:
        return 25, "the index rises while somewhat fewer shares take part"
    if move < -3 and change > 0.05:
        return 80, "the index falls while more shares take part"
    if move < -1 and change > 0.03:
        return 65, "the index falls while somewhat more shares take part"
    if abs(move) < 0.5 and abs(change) < 0.01:
        return 50, "hardly any movement"
    if (move > 0) == (change > 0):
        return (70, "both rise") if move > 0 else (30, "both fall")
    return 50, "mixed"


def divergence(rows: pd.DataFrame) -> Part:
    """The index against the breadth, over 60 and over 20 days."""
    if len(rows) < 60 or rows["price"].tail(60).isna().any():
        return Part(None, "fewer than 60 days with a price of the index")
    (long, says), (short, _) = _window(rows, 60), _window(rows, 20)
    early = "; the last 20 days warn first" if short <= 25 and long >= 50 else ""
    return Part(round(0.6 * long + 0.4 * short, 1), says + early)


def health(
    rows: pd.DataFrame, average_peak: float | None = None, average_trough: float | None = None
) -> tuple[float | None, dict[str, Part]]:
    parts = {
        "level": level(rows), "crossover": crossover(rows), "cycle": cycle(rows),
        "bearish": bearish(rows), "percentile": percentile(rows, average_peak, average_trough),
        "divergence": divergence(rows),
    }  # fmt: skip
    return weighted(parts, WEIGHTS), parts


def averages(rows: pd.DataFrame) -> tuple[float | None, float | None]:
    """The average height of the peaks of the slow line, and of the deep troughs of the fast one."""
    peaks, troughs = rows.loc[rows["peak"], "slow"], rows.loc[rows["deep"], "fast"]
    return (float(peaks.mean()) if len(peaks) else None,
            float(troughs.mean()) if len(troughs) else None)  # fmt: skip

"""Which part of the shares is in an uptrend, and how healthy that is. The written rule and the
thresholds of the original uptrend-analyzer, chosen on about 2,800 US shares since 2023."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import NamedTuple

import pandas as pd

from finbuzz.finance.breadth import Part, own_days, weighted

ABOVE_LOW = 1.30
YEAR, MONTH = 252, 20
HIGH, LOW = 0.37, 0.097
"""The original's marks for "too hot" and "washed out"."""
WIDE = 0.40
FULL = 11
"""The original counts 11 sectors. Another number of sectors is counted in proportion."""
WEIGHTS = {"overall": 0.30, "sectors": 0.25, "rotation": 0.15, "momentum": 0.20,
           "percentile": 0.10}  # fmt: skip
ZONES = ((80, "Strong Bull"), (60, "Bull"), (40, "Neutral"), (20, "Cautious"), (0, "Bear"))
PENALTIES = {"late_cycle": 5, "high_spread": 3, "divergence": 3}
SEVERAL = 1
_FLAT = 1e-9
"""A change of an average this small is no change."""
Points = Sequence[tuple[float, float]]
"""Lines between points: value and score."""
RATIO: Points = ((0, 0), (LOW, 9), (LOW, 10), (0.25, 39), (0.25, 40), (HIGH, 69), (HIGH, 70),
                 (0.50, 89), (0.50, 90), (0.60, 100))  # fmt: skip
SPREAD: Points = ((0.15, 100), (0.35, 60), (0.45, 30), (0.55, 0))
LEAD: Points = ((-0.25, 0), (-0.15, 19), (-0.15, 20), (-0.05, 44), (-0.05, 45), (0.05, 69),
                (0.05, 70), (0.15, 89), (0.15, 90), (0.25, 100))  # fmt: skip
SLOPE: Points = ((-0.03, 0), (-0.02, 9), (-0.02, 10), (-0.01, 34), (-0.01, 35), (0, 54), (0, 55),
                 (0.01, 74), (0.01, 75), (0.02, 94), (0.02, 95), (0.03, 100))  # fmt: skip
FASTER = ((0.005, 90), (0.001, 75), (-0.001, 50), (-0.005, 25))
COUNTS = ((10, 100), (8, 80), (6, 60), (4, 40), (2, 20))


class Groups(NamedTuple):
    cyclical: tuple[str, ...]
    defensive: tuple[str, ...]
    commodity: tuple[str, ...]


US_GROUPS = Groups(
    ("Technology", "Consumer Cyclical", "Communication Services", "Financial", "Industrials"),
    ("Utilities", "Consumer Defensive", "Healthcare", "Real Estate"),
    ("Energy", "Basic Materials"),
)
# Property companies in India sell flats and move with the cycle. The US ones collect rent.
INDIA_GROUPS = Groups(
    ("NIFTYIT", "NIFTYAUTO", "NIFTYBANK", "NIFTYPSUBANK", "NIFTYREALTY", "NIFTYMEDIA",
     "NIFTYINFRA"),
    ("NIFTYFMCG", "NIFTYPHARMA"),
    ("NIFTYENERGY", "NIFTYMETAL"),
)  # fmt: skip


class Found(NamedTuple):
    score: float | None
    parts: dict[str, Part]
    warnings: list[str]


def between(value: float, points: Points) -> float:
    """The score on the lines between the points. At a step, the upper side counts."""
    if value < points[0][0]:
        return points[0][1]
    start, low = max((p for p in points if p[0] <= value), key=points.index)
    end = next((p for p in points if p[0] > value), None)
    return low if end is None else low + (value - start) / (end[0] - start) * (end[1] - low)


def states(closes: pd.DataFrame, member: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """For each day and share: can it be judged, and is it in an uptrend by the written rule?

    Above its averages of 20 and 200 days, the 50-day average above the 200-day one, at least 30%
    above the lowest close of a year, and higher than four weeks before.
    """
    short, middle, long = (own_days(closes, lambda c, n=n: c.rolling(n).mean())
                           for n in (20, 50, 200))  # fmt: skip
    lowest = own_days(closes, lambda c: c.rolling(YEAR, min_periods=200).min())
    before = own_days(closes, lambda c: c.shift(MONTH))
    judged = member & closes.notna() & long.notna()
    up = (
        (closes > short) & (closes > long) & (middle > long)
        & (closes >= ABOVE_LOW * lowest) & (closes > before)
    )  # fmt: skip
    return judged, judged & up


def ratio(judged: pd.DataFrame, up: pd.DataFrame) -> pd.Series:
    count = judged.sum(axis=1)
    return up.sum(axis=1) / count.where(count > 0)


def with_trend(share: pd.Series) -> pd.DataFrame:
    average = share.rolling(10).mean()
    slope = average.diff()
    return pd.DataFrame({"ratio": share, "average": average, "slope": slope, "up": slope > 0})


def summary(sectors: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """The last day of each sector."""
    last = {n: r.iloc[-1] for n, r in sectors.items() if len(r) and r.iloc[-1].notna().all()}
    made = pd.DataFrame(last, index=["ratio", "average", "slope", "up"]).T
    return made.astype({"ratio": float, "average": float, "slope": float, "up": bool})


def overall(whole: pd.DataFrame) -> Part:
    last = whole.iloc[-1]
    push = 5 if last["slope"] > 0 else -5 if last["slope"] < 0 else 0
    return Part(max(0, min(100, between(last["ratio"], RATIO) + push)),
                "rising" if last["slope"] > 0 else "not rising")  # fmt: skip


def sectors_score(last: pd.DataFrame) -> Part:
    if len(last) < 2:
        return Part(None, "no sectors are known")
    up = int(last["up"].sum())
    count = next((s for n, s in COUNTS if up * FULL / len(last) >= n), 0)
    spread = float(last["ratio"].max() - last["ratio"].min())
    return Part(0.6 * count + 0.4 * between(spread, SPREAD), f"{up} of {len(last)} sectors rise")


def sector_health(sectors: Mapping[str, tuple[float, float]]) -> int:
    """The original's `sector_uptrend_health_v1`, which its exposure coach reads from its sector
    analyst: each sector's part of shares in an uptrend on the bands above, 5 added or taken off for
    the change of its 10-day average, all sectors counted equally.

    `sectors`: that part and that change for each one. All sectors of the market must be there."""
    each = [
        min(100, max(0, between(ratio, RATIO) + 5 * ((slope > _FLAT) - (slope < -_FLAT))))
        for ratio, slope in sectors.values()
    ]
    return round(math.fsum(each) / len(each))


def rotation(last: pd.DataFrame, groups: Groups) -> tuple[Part, list[str]]:
    held = [last.loc[[n for n in names if n in last.index]] for names in groups]
    cyclical, defensive, commodity = (g["ratio"].mean() if len(g) else None for g in held)
    if cyclical is None or defensive is None:
        return Part(None, "cyclical or defensive sectors are missing"), []
    score, warnings = between(cyclical - defensive, LEAD), []
    if commodity is not None and commodity > max(cyclical, defensive):
        warnings.append("late_cycle")
        score -= 10 if commodity - max(cyclical, defensive) > 0.10 else 5
    if any(_apart(g) for g in held[:2]):
        warnings.append("divergence")
        score -= 5
    lead = "cyclical" if cyclical > defensive else "defensive"
    return Part(max(0, min(100, score)), f"{lead} sectors lead"), warnings


def _apart(group: pd.DataFrame) -> bool:
    """Do the sectors of one group move in different ways?"""
    ratios = group["ratio"].astype(float)
    if len(ratios) < 2:
        return False
    return (ratios.std(ddof=0) > 0.08 or ratios.max() - ratios.min() > 0.20
            or group["up"].nunique() > 1)  # fmt: skip


def momentum(whole: pd.DataFrame, last: pd.DataFrame) -> Part:
    smooth = whole["slope"].ewm(span=3, adjust=False).mean()
    now = between(float(smooth.iloc[-1]), SLOPE)
    size = 10 if len(smooth) >= 20 else 5
    faster, says = 50.0, "speed unknown"
    if len(smooth) >= 2 * size:
        change = smooth.iloc[-size:].mean() - smooth.iloc[-2 * size : -size].mean()
        faster = next((s for start, s in FASTER if change > start), 10)
        says = "speeding up" if faster > 50 else "slowing down" if faster < 50 else "steady"
    if not len(last):
        return Part((0.5 * now + 0.3 * faster) / 0.8, says)
    rising = 100 * (last["slope"] > 0).mean()
    return Part(0.5 * now + 0.3 * faster + 0.2 * rising, says)


def percentile(whole: pd.DataFrame) -> Part:
    held, now = whole["ratio"], whole["ratio"].iloc[-1]
    rank = 100 * ((held < now).sum() + 0.5 * (held == now).sum()) / len(held)
    return Part(rank, f"among {len(held)} days")


def health(whole: pd.DataFrame, last: pd.DataFrame, groups: Groups) -> Found:
    """`whole`: every day from `with_trend`, without gaps. `last`: the sectors now."""
    turned, warnings = rotation(last, groups)
    if len(last) and float(last["ratio"].max() - last["ratio"].min()) > WIDE:
        warnings.append("high_spread")
    warnings = [w for w in PENALTIES if w in warnings]
    parts = {
        "overall": overall(whole), "sectors": sectors_score(last), "rotation": turned,
        "momentum": momentum(whole, last), "percentile": percentile(whole),
    }  # fmt: skip
    raw = weighted(parts, WEIGHTS)
    off = sum(PENALTIES[w] for w in warnings) - (SEVERAL if len(warnings) > 1 else 0)
    return Found(None if raw is None else max(0, round(raw - off, 1)), parts, warnings)

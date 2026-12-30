"""Sectors in the business cycle, the heat and age of a theme, and flows of money.

Methods of sector-analyst and theme-detector (claude-trading-skills), chosen on US data.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Literal, NamedTuple

import pandas as pd


class Phase(NamedTuple):
    leaders: tuple[str, ...]
    laggards: tuple[str, ...]


Phases = Mapping[str, Phase]
US_PHASES: Phases = {
    "early": Phase(("Technology", "Consumer Cyclical", "Industrials", "Financial"),
                   ("Utilities", "Consumer Defensive", "Healthcare")),
    "mid": Phase(("Technology", "Industrials", "Consumer Cyclical", "Energy"),
                 ("Utilities", "Consumer Defensive")),
    "late": Phase(("Energy", "Basic Materials", "Healthcare"),
                  ("Technology", "Consumer Cyclical", "Industrials")),
    "recession": Phase(("Utilities", "Consumer Defensive", "Healthcare"),
                       ("Technology", "Consumer Cyclical", "Industrials", "Financial")),
}  # fmt: skip
# Indian software lives on orders from abroad, so it leads less in a recovery at home. Banks, cars
# and property feel lower rates first. Our own translation of the table above.
INDIA_PHASES: Phases = {
    "early": Phase(("NIFTYBANK", "NIFTYAUTO", "NIFTYREALTY", "NIFTYINFRA"),
                   ("NIFTYFMCG", "NIFTYPHARMA")),
    "mid": Phase(("NIFTYINFRA", "NIFTYAUTO", "NIFTYIT", "NIFTYENERGY"),
                 ("NIFTYFMCG", "NIFTYPHARMA")),
    "late": Phase(("NIFTYENERGY", "NIFTYMETAL", "NIFTYPHARMA"),
                  ("NIFTYAUTO", "NIFTYREALTY", "NIFTYIT")),
    "recession": Phase(("NIFTYFMCG", "NIFTYPHARMA"),
                       ("NIFTYBANK", "NIFTYAUTO", "NIFTYREALTY", "NIFTYMETAL")),
}  # fmt: skip
FEWEST_SECTORS = 6


class InCycle(NamedTuple):
    name: str
    sureness: Literal["low", "moderate", "high"]
    scores: dict[str, float]


def phase(last: pd.DataFrame, phases: Phases, *, middle_twice: bool = False) -> InCycle | None:
    """`last`: one row for each sector with `ratio` (part in an uptrend) and `up`.

    The original counts the sectors in the middle as leaders and as laggards. `middle_twice` does
    that too, for the comparison.
    """
    count = len(last)
    if count < FEWEST_SECTORS:
        return None
    order = list(last.sort_values("ratio", ascending=False, kind="stable").index)
    half = count // 2
    top = set(order[: half + 1] if middle_twice else order[:half])
    low = set(order[half:] if middle_twice else order[count - half :])
    scores = {}
    for name, (leaders, laggards) in phases.items():
        ways = [bool(last.at[s, "up"]) for s in leaders if s in last.index]
        ways += [not last.at[s, "up"] for s in laggards if s in last.index]
        found = (0.4 * sum(s in top for s in leaders) / len(leaders)
                 + 0.3 * sum(s in low for s in laggards) / len(laggards)
                 + 0.3 * (sum(ways) / len(ways) if ways else 0))  # fmt: skip
        scores[name] = round(found * 100, 1)
    ranked = sorted(scores.values(), reverse=True)
    gap = ranked[0] - ranked[1]
    sure: Literal["low", "moderate", "high"] = (
        "high" if gap > 20 else "moderate" if gap > 10 else "low"
    )
    return InCycle(max(scores, key=lambda n: scores[n]), sure, scores)


# Themes

SPANS = {"week": 5, "month": 21, "quarter": 63, "half": 126, "year": 252}
_SPAN_WEIGHTS = {"week": 0.10, "month": 0.25, "quarter": 0.35, "half": 0.30}
HEAT = {"strength": 0.35, "busy": 0.20, "uptrend": 0.25, "taking_part": 0.20}
AGE = {"lasting": 0.25, "hot": 0.25, "near_high": 0.25, "price": 0.15, "funds": 0.10}
_STAGES = ((20, "Emerging"), (40, "Accelerating"), (60, "Trending"), (80, "Mature"))


def moved(moves: Mapping[str, float | None]) -> float | None:
    """The moves of a week, a month, three and six months as one, in per cent."""
    if any(moves.get(n) is None for n in _SPAN_WEIGHTS):
        return None
    return sum((moves[n] or 0) * w for n, w in _SPAN_WEIGHTS.items())


def strength(move: float) -> float:
    """50 at a move of 15% either way."""
    return 100 / (1 + math.exp(-2 * (math.log(1 + abs(move)) - math.log(16))))


def busy(lately: float | None, before: float | None) -> float | None:
    """Volume of 20 days against that of 60. 100 from twice as much."""
    if lately is None or not before:
        return None
    return min(100.0, math.sqrt(max(0.0, lately / before - 0.8)) / math.sqrt(1.2) * 100)


def rising(share: float, average: float, slope: float, up: bool) -> float:
    """From the part of the shares in an uptrend, 0 to 1. For a falling theme turned round."""
    score = min(80.0, share * 100) + 10 * (share > average) + 10 * (slope > 0)
    return score if up else 100 - score


def taking_part(share: float) -> float:
    """From the part of the shares that move the same way, 0 to 1."""
    return share**2.5 * 80


def _known(parts: Mapping[str, float | None], weights: Mapping[str, float]) -> float | None:
    held = {n: v for n, v in parts.items() if v is not None}
    total = sum(weights[n] for n in held)
    return sum(v * weights[n] for n, v in held.items()) / total if total else None


def heat(parts: Mapping[str, float | None]) -> float | None:
    return _known(parts, HEAT)


def lasting(moves: Mapping[str, float | None], rising: bool) -> float:
    spans = [moves.get(n) for n in ("month", "quarter", "half", "year")]
    return 25.0 * sum(m is not None and (m > 2 if rising else m < -2) for m in spans)


def crowded(count: int, whole: int) -> float:
    """Half of the shares at an extreme is 100."""
    return min(100.0, 200 * count / whole)


def age(parts: Mapping[str, float | None]) -> float | None:
    return _known(parts, AGE)


def stage(score: float) -> str:
    return next((name for most, name in _STAGES if score < most), "Exhausting")


# Flows

WEEK, MONTH = 5, 21


class Flow(NamedTuple):
    last: float
    week: float | None
    month: float | None
    streak: int
    """Days in a row with buying, or with selling as a negative count."""
    lean: float | None
    """Net of the month against everything that moved, -1 only selling to 1 only buying."""


def flow(net: pd.Series) -> Flow:
    values = net.dropna()
    last = float(values.iloc[-1])
    streak = 0
    for value in values.iloc[::-1]:
        if value == 0 or (value > 0) != (last > 0):
            break
        streak += 1 if last > 0 else -1
    month = values.tail(MONTH) if len(values) >= MONTH else None
    moved_ = month.abs().sum() if month is not None else 0
    return Flow(
        last, float(values.tail(WEEK).sum()) if len(values) >= WEEK else None,
        None if month is None else float(month.sum()), streak,
        float(month.sum() / moved_) if month is not None and moved_ else None,
    )  # fmt: skip


def lean_score(lean: float) -> int:
    """What the original exposure-coach makes of a net flow."""
    return 90 if lean > 0.5 else 70 if lean > 0 else 40 if lean > -0.5 else 20

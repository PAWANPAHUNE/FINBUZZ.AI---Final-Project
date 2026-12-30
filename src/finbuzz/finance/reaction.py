"""Did the price fail to follow news that should have pleased the crowd? (upstream
`news-reaction-failure-analyzer`)

Pure chance leaves about 69 of 100 news without a clear move. So "it did not react" proves nothing:
the price must have moved against the crowd, over several separate news, by more than chance.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import stdev

from finbuzz.finance.crowds import Side, State, Sure

SESSIONS = 3
STEP = 0.5
AGAINST, SURELY = 1.45, 1.645
LEAST = 3
LOOK, FEWEST = 60, 20


@dataclass(frozen=True)
class Event:
    name: str
    at: int
    """Place of its first trading day in the list of closes."""
    move: float
    """Move over three sessions, in usual moves. Above zero it paid the crowd."""


def usual_move(closes: Sequence[float], at: int) -> float | None:
    """Spread of the daily changes of the 60 days before the news. None with fewer than 20."""
    first = max(1, at - LOOK)
    changes = [closes[i] / closes[i - 1] - 1 for i in range(first, at)]
    return stdev(changes) if len(changes) >= FEWEST else None


def moved(closes: Sequence[float], at: int, side: Side) -> float | None:
    """The move of three sessions, the day of the news counted, in usual moves of that length."""
    end, usual = at + SESSIONS - 1, usual_move(closes, at)
    if at < 1 or end >= len(closes) or not usual:
        return None
    raw = (closes[end] / closes[at - 1] - 1) / (usual * math.sqrt(SESSIONS))
    return raw if side == "long" else -raw


def separate(events: Sequence[Event]) -> list[list[Event]]:
    """News whose three days touch count once, or one move would be counted several times."""
    groups: list[list[Event]] = []
    for event in sorted(events, key=lambda e: e.at):
        if groups and event.at < groups[-1][-1].at + SESSIONS:
            groups[-1].append(event)
        else:
            groups.append([event])
    return groups


@dataclass(frozen=True)
class Reaction:
    state: State
    why: str
    """failed, paid_the_crowd, mixed, too_few_news"""
    groups: int
    drift: float | None = None
    paid: float | None = None
    """Part of the news after which the crowd was paid, from 0 to 1."""
    sure: Sure = "medium"


def judge(events: Sequence[Event], least: int = LEAST, against: float = AGAINST) -> Reaction:
    # The first of a group stands for it: its three days start with the group.
    moves = [group[0].move for group in separate(events)]
    count = len(moves)
    if count < least or not count:
        return Reaction("unknown", "too_few_news", count)
    drift = math.sqrt(count) * sum(moves) / count
    paid = sum(m >= STEP for m in moves) / count
    if drift <= -against and paid <= 0.25:
        clear = drift <= -SURELY and count >= 4 and any(m <= -STEP for m in moves)
        return Reaction("yes", "failed", count, drift, paid, "high" if clear else "medium")
    said = "paid_the_crowd" if drift >= against or paid >= 0.5 else "mixed"
    return Reaction("no", said, count, drift, paid)

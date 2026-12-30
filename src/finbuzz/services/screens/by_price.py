"""Measures from daily prices and volumes. They need no accounts, so they are asked first."""

from __future__ import annotations

from collections.abc import Callable

from finbuzz.finance import indicators, risk
from finbuzz.services.screens.measured import CRORE, YEAR, Share, Unknown, over, percent

Of = Callable[[Share], float]
MONTHS = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": YEAR}
MOST_OF_A_YEAR = 240
WARM = 60
"""An average that starts from its first value needs some days until the start no longer counts."""


def change(sessions: int) -> Of:
    return lambda s: 100 * (s.price / s.before(sessions) - 1)


def this_year(s: Share) -> float:
    old = [r.close for r in s.bars.rows if r.day.year < s.day.year]
    if not old:
        raise Unknown("no price of the year before")
    return 100 * (s.price / old[-1] - 1)


def gap(s: Share) -> float:
    before, today = s.last(2)
    return 100 * (today.open / before.close - 1)


def from_open(s: Share) -> float:
    return 100 * (s.price / s.bars.last.open - 1)


def above_average(sessions: int) -> Of:
    return lambda s: 100 * (s.price / (sum(r.close for r in s.last(sessions)) / sessions) - 1)


def below_high(sessions: int) -> Of:
    return lambda s: 100 * (1 - s.price / max(r.high for r in s.last(sessions)))


def above_low(sessions: int) -> Of:
    return lambda s: 100 * (s.price / min(r.low for r in s.last(sessions)) - 1)


def day_range(sessions: int) -> Of:
    return lambda s: sum(percent(r.high - r.low, r.low, "its low")
                         for r in s.last(sessions)) / sessions  # fmt: skip


def usual_range(s: Share) -> float:
    s.last(WARM)
    return 100 * float(indicators.atr(s.bars.frame()).iloc[-1]) / s.price


def rsi(s: Share) -> float:
    s.last(WARM)
    return float(indicators.rsi(s.bars.frame()["close"]).iloc[-1])


def turnover(s: Share) -> float:
    return sum(r.close * r.volume for r in s.last(20)) / 20 / CRORE


def usual_volume(s: Share) -> float:
    return sum(r.volume for r in s.last(20)) / 20


def volume_ratio(s: Share) -> float:
    usual = sum(r.volume for r in s.last(51)[:-1]) / 50
    return over(s.bars.last.volume, usual, "its usual volume")


def beta(s: Share) -> float:
    """Over the last 252 moves between days that both have. A day that one lacks shifts nothing."""
    s.last(YEAR + 1)
    index = s.index_closes()
    mine = s.bars.frame()["close"]
    both = mine.index.intersection(index.index)[-YEAR - 1 :]
    if len(both) <= MOST_OF_A_YEAR:
        raise Unknown(f"the index has only {len(both)} of these days")
    try:
        return risk.beta(mine[both].pct_change()[1:], index[both].pct_change()[1:])
    except ValueError as few:
        raise Unknown(str(few)) from None

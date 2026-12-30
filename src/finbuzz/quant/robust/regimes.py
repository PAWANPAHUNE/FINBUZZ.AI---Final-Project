"""How the rules did in three kinds of market, told from the index alone.

- `calm rise`: the index closed above its 200-day average, and moved little.
- `wild rise`: above it, and moved much.
- `fall`: below it.

Much and little: the spread of its last 60 daily changes against the middle one of all days of the
test. That middle is only known afterwards, so this describes a test and is no rule to trade by. A
day counts by what the index showed on the evening before: a day must not choose its own kind.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from finbuzz.quant.robust import grown

AVERAGE, SPREAD = 200, 60
REGIMES = ("calm rise", "wild rise", "fall")
LEAST = 40
"""Trading days that a kind of market needs before it says anything."""


@dataclass(frozen=True)
class Regime:
    days: int
    change: float
    average: float | None
    """The change of the average share on the same days."""
    ahead: float | None
    """The change without the part that goes along with the average share. None when that is not
    known, or when there were too few such days."""


def by_regime(
    returns: np.ndarray, index_close: np.ndarray, average: np.ndarray | None = None,
    rest: np.ndarray | None = None,
) -> dict[str, Regime]:  # fmt: skip
    """`index_close` ends on the last day of `returns` and may begin earlier; it should, by 200
    days, because without them a day belongs to no kind. `average` and `rest`: the average share
    and what is left without it, on the same days as `returns`."""
    kinds = _kinds(np.asarray(index_close, dtype=float), len(returns))
    made = {}
    for n, name in enumerate(REGIMES):
        there = kinds == n
        count = int(there.sum())
        made[name] = Regime(
            days=count, change=grown(returns[there]) if count else 0.0,
            average=None if average is None or not count else grown(average[there]),
            ahead=None if rest is None or count < LEAST else grown(rest[there]),
        )  # fmt: skip
    return made


def _kinds(close: np.ndarray, days: int) -> np.ndarray:
    """0, 1, 2 for REGIMES and -1 where nobody can say."""
    if len(close) < days:
        raise ValueError("the index needs a close for each day of the test")
    close = _filled(close)
    rising, spread = np.full(len(close), np.nan), np.full(len(close), np.nan)
    changes = np.r_[np.nan, close[1:] / close[:-1] - 1]
    for n in range(len(close)):
        if n + 1 >= AVERAGE and np.isfinite(close[n + 1 - AVERAGE : n + 1]).all():
            rising[n] = close[n] > close[n + 1 - AVERAGE : n + 1].mean()
        if n >= SPREAD and np.isfinite(changes[n + 1 - SPREAD : n + 1]).all():
            spread[n] = changes[n + 1 - SPREAD : n + 1].std(ddof=1)
    # The evening before each day.
    rising, spread = (np.r_[np.nan, held[:-1]][-days:] for held in (rising, spread))
    known = np.isfinite(rising) & np.isfinite(spread)
    kinds = np.full(days, -1)
    if known.any():
        is_wild = spread > np.median(spread[known])
        kinds[known] = np.where(rising[known] == 0, 2, np.where(is_wild[known], 1, 0))
    return kinds


def _filled(close: np.ndarray) -> np.ndarray:
    """A day without a close of the index keeps the one before."""
    held = close.copy()
    for n in range(1, len(held)):
        if not np.isfinite(held[n]):
            held[n] = held[n - 1]
    return held

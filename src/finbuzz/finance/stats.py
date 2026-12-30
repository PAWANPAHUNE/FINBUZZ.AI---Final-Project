"""Is a result more than luck? Tests that allow for few values, runs and many tries."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy import stats as _scipy

LEAST = 20
MOST_BLOCKS = 20
EULER = 0.5772156649015329


def _values(values: Sequence[float] | np.ndarray, least: int = LEAST) -> np.ndarray:
    held = np.asarray(values, dtype=float)
    if len(held) < least:
        raise ValueError(f"needs at least {least} values, has {len(held)}")
    if not np.isfinite(held).all():
        raise ValueError("a value is missing")
    if np.ptp(held) == 0:
        raise ValueError("the values never change")
    return held


@dataclass(frozen=True)
class Interval:
    value: float
    low: float
    high: float


def bootstrap(
    values: Sequence[float], measure: Callable[[np.ndarray], float], *, confidence: float = 0.95,
    block: int = 1, rounds: int = 5000, seed: int = 7,
) -> Interval:  # fmt: skip
    """The range of a measure when the same values are drawn again and again.

    `block` keeps so many neighbours together, for values that depend on the ones before them. The
    seed is fixed, so the same input always gives the same answer.
    """
    held = _values(values)
    if not 1 <= block <= len(held) // 2 or not 0.5 < confidence < 1:
        raise ValueError("the block or the confidence is out of range")
    chance = np.random.default_rng(seed)
    count = math.ceil(len(held) / block)
    drawn = []
    for _ in range(rounds):
        # Blocks may run over the end and go on at the start, so every value counts the same.
        starts = chance.integers(0, len(held), count)
        places = (starts[:, None] + np.arange(block)).ravel()[: len(held)] % len(held)
        drawn.append(measure(held[places]))
    edge = (1 - confidence) / 2
    low, high = np.quantile(drawn, [edge, 1 - edge])
    return Interval(float(measure(held)), float(low), float(high))


@dataclass(frozen=True)
class Test:
    mean: float
    t: float
    p: float
    """Chance of a mean this far from zero, on either side, if the true mean is zero."""


def mean_test(values: Sequence[float], lags: int | None = None) -> Test:
    """t-test of the mean with Newey-West errors, which allow for runs and changing volatility.

    Without `lags` the usual rule counts: 4 x (n / 100)^(2/9), rounded down.
    """
    held = _values(values)
    n = len(held)
    lags = int(4 * (n / 100) ** (2 / 9)) if lags is None else lags
    if not 0 <= lags < n:
        raise ValueError("the number of lags is out of range")
    off = held - held.mean()
    total = float(off @ off)
    for lag in range(1, lags + 1):
        total += 2 * (1 - lag / (lags + 1)) * float(off[lag:] @ off[:-lag])
    t = float(held.mean()) / math.sqrt(total / n**2)
    return Test(float(held.mean()), t, float(2 * _scipy.norm.sf(abs(t))))


def false_discoveries(chances: Sequence[float], rate: float = 0.05) -> list[bool]:
    """Benjamini-Hochberg: which findings to keep so that few of the kept ones are luck."""
    held = np.asarray(chances, dtype=float)
    if len(held) == 0 or not ((held >= 0) & (held <= 1)).all():
        raise ValueError("each chance must be between 0 and 1")
    order = np.argsort(held, kind="stable")
    good = held[order] <= rate * np.arange(1, len(held) + 1) / len(held)
    last = int(np.flatnonzero(good)[-1]) + 1 if good.any() else 0
    kept = np.zeros(len(held), dtype=bool)
    kept[order[:last]] = True
    return kept.tolist()


def autocorrelation(values: Sequence[float], lags: int = 10) -> list[float]:
    """How much each value follows the one 1, 2, .. steps before it."""
    held = _values(values)
    if not 1 <= lags < len(held):
        raise ValueError("the number of lags is out of range")
    off = held - held.mean()
    return [float(off[k:] @ off[:-k] / (off @ off)) for k in range(1, lags + 1)]


def sharpe_chance(sharpe: float, count: int, skew: float, kurtosis: float, above: float) -> float:
    """Chance that the true Sharpe ratio is above `above` (Bailey and Lopez de Prado).

    All ratios are for one period, not yearly. `kurtosis` is 3 for a bell curve.
    """
    spread = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if count < 2 or spread <= 0:
        raise ValueError("too few values, or a skew and kurtosis that do not fit together")
    return float(_scipy.norm.cdf((sharpe - above) * math.sqrt(count - 1) / math.sqrt(spread)))


def best_by_luck(tries: int, spread: float) -> float:
    """The best Sharpe ratio to expect from so many worthless strategies.

    `spread` is the standard deviation of the ratios of all tries.
    """
    if tries < 2 or spread <= 0:
        raise ValueError("needs at least two tries whose ratios differ")
    return spread * float(
        (1 - EULER) * _scipy.norm.ppf(1 - 1 / tries)
        + EULER * _scipy.norm.ppf(1 - 1 / (tries * math.e))
    )


def deflated_sharpe(returns: Sequence[float], tries: int, spread: float) -> float:
    """Chance that the ratio of the chosen strategy is real after counting everything tried."""
    held = _values(returns)
    sharpe = float(held.mean() / held.std(ddof=1))
    skew = float(_scipy.skew(held))
    kurtosis = float(_scipy.kurtosis(held, fisher=False))
    return sharpe_chance(sharpe, len(held), skew, kurtosis, best_by_luck(tries, spread))


def overfitting(returns: np.ndarray, blocks: int = 16) -> float:
    """Chance that choosing the best of these strategies chose luck (0.5 is pure luck).

    Combinatorially symmetric cross-validation (Bailey, Borwein, Lopez de Prado and Zhu, "The
    probability of backtest overfitting"). Each column holds the returns of one strategy that was
    tried, on the same days; every try must be there, also the bad ones. The days are cut into
    blocks. For each way to take half of them, the strategy with the best Sharpe ratio there is
    ranked by its ratio in the other half. The answer is how often it ends in the lower half.
    Days that fill no whole block are left out at the start.
    """
    table = np.asarray(returns, dtype=float)
    if table.ndim != 2 or table.shape[1] < 2:
        raise ValueError("needs the returns of at least two strategies, one in each column")
    if blocks < 2 or blocks % 2 or blocks > MOST_BLOCKS:
        raise ValueError(f"the number of blocks must be even, from 2 to {MOST_BLOCKS}")
    size = len(table) // blocks
    if size < 2 or len(table) < LEAST:
        raise ValueError(f"{len(table)} days are too few for {blocks} blocks")
    if not np.isfinite(table).all():
        raise ValueError("a value is missing")
    if (np.ptp(table, axis=0) == 0).any():
        raise ValueError("the returns of a strategy never change")
    cut = table[len(table) - size * blocks :].reshape(blocks, size, -1)
    sums, squares = cut.sum(axis=1), (cut**2).sum(axis=1)
    days = size * blocks // 2
    lower = count = 0
    for chosen in combinations(range(blocks), blocks // 2):
        inside, squared = sums[list(chosen)].sum(axis=0), squares[list(chosen)].sum(axis=0)
        best = int(np.argmax(_ratios(inside, squared, days)))
        outside = _ratios(sums.sum(axis=0) - inside, squares.sum(axis=0) - squared, days)
        rank = int((outside < outside[best]).sum()) + 1
        lower += rank / (table.shape[1] + 1) <= 0.5
        count += 1
    return lower / count


def _ratios(sums: np.ndarray, squares: np.ndarray, days: int) -> np.ndarray:
    """Sharpe ratio of each strategy for one period. One that did not trade at all gets 0."""
    means = sums / days
    spread = (squares - days * means**2) / (days - 1)
    still = spread <= 1e-12 * squares / days
    return np.where(still, np.sign(means) * np.where(means == 0, 0.0, 1e9),
                    means / np.sqrt(np.where(still, 1.0, spread)))  # fmt: skip

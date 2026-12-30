"""Risk of a price or a portfolio. Returns are fractions: 0.01 is one percent."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

Numbers = Sequence[float] | np.ndarray | pd.Series
LEAST_FOR_TAIL = 20


class TooShort(ValueError):
    """Not enough values, or values that never change. The text says which."""


def _array(values: Numbers, least: int) -> np.ndarray:
    held = np.asarray(values, dtype=float)
    if len(held) < least:
        raise TooShort(f"needs at least {least} values, has {len(held)}")
    if not np.isfinite(held).all():
        raise ValueError("a value is missing")
    return held


def _spread(values: np.ndarray) -> float:
    """Sample standard deviation. Values that are all the same give exactly zero."""
    return 0.0 if np.ptp(values) == 0 else float(values.std(ddof=1))


def _moving(spread: float) -> float:
    if spread == 0:
        raise TooShort("the values never change, so this ratio is not defined")
    return spread


def volatility(returns: Numbers, periods: float) -> float:
    """Yearly volatility: the spread of the returns times the root of the periods in a year."""
    return _spread(_array(returns, 2)) * math.sqrt(periods)


def downside(returns: Numbers, periods: float, target: float = 0.0) -> float:
    """Yearly spread of the returns below the target. Every period counts, good ones as zero."""
    short = np.minimum(_array(returns, 1) - target, 0)
    return float(math.sqrt(np.mean(short**2)) * math.sqrt(periods))


@dataclass(frozen=True)
class Drawdown:
    depth: float
    """The worst fall from a high, as a fraction below zero. Zero when it never fell."""
    peak: date
    trough: date
    back: date | None
    """The first day at or above the old high, or None when it has not come back yet."""


def drawdowns(values: pd.Series) -> pd.Series:
    """How far each day is below the highest value so far."""
    return values / values.cummax() - 1


def max_drawdown(values: pd.Series) -> Drawdown:
    held = _array(values, 1)
    if (held <= 0).any():
        raise ValueError("a drawdown needs values above zero")
    under = drawdowns(values)
    low = int(under.to_numpy().argmin())
    high = int(held[: low + 1].argmax())
    after = np.flatnonzero(held[low:] >= held[high])
    days = [pd.Timestamp(d).date() for d in values.index]
    back = days[low + int(after[0])] if len(after) else None
    return Drawdown(float(under.iloc[low]), days[high], days[low], back)


def worst_fall(returns: Numbers) -> float:
    """The worst fall of money that had these returns. A fall on the first day counts too."""
    grown = np.cumprod(1 + _array(returns, 1))
    if (grown <= 0).any():
        raise ValueError("a return of -100% or less leaves nothing to follow")
    line = np.concatenate([[1.0], grown])
    return float((line / np.maximum.accumulate(line) - 1).min())


def _tail(count: int, confidence: float) -> int:
    if not 0.5 < confidence < 1:
        raise ValueError("the confidence must be between 0.5 and 1")
    # Rounded first: 100 x 0.05 is a little more than 5 in a computer.
    return max(1, math.ceil(round(count * (1 - confidence), 9)))


def var_historical(returns: Numbers, confidence: float = 0.95) -> float:
    """The loss that was reached or passed in the worst (1 - confidence) of the periods."""
    held = np.sort(_array(returns, LEAST_FOR_TAIL))
    return float(-held[_tail(len(held), confidence) - 1])


def shortfall_historical(returns: Numbers, confidence: float = 0.95) -> float:
    """The average loss in those worst periods."""
    held = np.sort(_array(returns, LEAST_FOR_TAIL))
    return float(-held[: _tail(len(held), confidence)].mean())


def var_normal(returns: Numbers, confidence: float = 0.95) -> float:
    """The same loss if returns followed a bell curve. Real markets have worse tails."""
    from scipy.stats import norm

    held = _array(returns, LEAST_FOR_TAIL)
    return float(-(held.mean() + norm.ppf(1 - confidence) * _spread(held)))


def shortfall_normal(returns: Numbers, confidence: float = 0.95) -> float:
    from scipy.stats import norm

    held = _array(returns, LEAST_FOR_TAIL)
    tail = norm.pdf(norm.ppf(1 - confidence)) / (1 - confidence)
    return float(-(held.mean() - _spread(held) * tail))


def _pair(a: pd.Series, b: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Only days on which both have a value."""
    both = pd.concat([a, b], axis=1, join="inner").dropna()
    return _array(both.iloc[:, 0], LEAST_FOR_TAIL), _array(both.iloc[:, 1], LEAST_FOR_TAIL)


def beta(returns: pd.Series, market: pd.Series) -> float:
    mine, theirs = _pair(returns, market)
    _moving(_spread(theirs))
    cov = np.cov(mine, theirs, ddof=1)
    return float(cov[0, 1] / cov[1, 1])


def correlation(a: pd.Series, b: pd.Series) -> float:
    x, y = _pair(a, b)
    _moving(_spread(x) * _spread(y))
    return float(np.corrcoef(x, y)[0, 1])


def tracking_error(returns: pd.Series, benchmark: pd.Series, periods: float) -> float:
    mine, theirs = _pair(returns, benchmark)
    return volatility(mine - theirs, periods)


def sharpe(returns: Numbers, periods: float, yearly_risk_free: float = 0.0) -> float:
    """Extra return over a safe one for each unit of volatility, both yearly."""
    extra = _array(returns, 2) - _per_period(yearly_risk_free, periods)
    return float(extra.mean() * math.sqrt(periods) / _moving(_spread(extra)))


def sortino(returns: Numbers, periods: float, yearly_risk_free: float = 0.0) -> float:
    """Like Sharpe, but only falls below the safe return count as risk."""
    extra = _array(returns, 2) - _per_period(yearly_risk_free, periods)
    return float(extra.mean() * periods / _moving(downside(extra, periods)))


def _per_period(yearly: float, periods: float) -> float:
    return (1 + yearly) ** (1 / periods) - 1


def calmar(yearly_return: float, worst: float) -> float:
    """Yearly return for each unit of the worst fall."""
    return yearly_return / abs(_moving(worst))


def concentration(weights: Numbers) -> float:
    """HHI from 0 to 1: the sum of squared shares of the total. 1 means one holding."""
    held = _array(weights, 1)
    if (held < 0).any() or held.sum() == 0:
        raise ValueError("concentration needs weights of zero or more")
    return float(((held / held.sum()) ** 2).sum())


def days_to_exit(quantity: float, usual_volume: float, share_of_volume: float) -> int:
    """Whole trading days to sell while being only this part of the usual daily volume."""
    if usual_volume <= 0 or not 0 < share_of_volume <= 1:
        raise ValueError("needs a volume above zero and a part between 0 and 1")
    return math.ceil(round(quantity / (usual_volume * share_of_volume), 9))


def portfolio_returns(weights: Numbers, returns: pd.DataFrame) -> pd.Series:
    """Weights stay fixed over the period: this asks about today's mix, not about the past."""
    return pd.Series(returns.to_numpy() @ _array(weights, 1), index=returns.index)


def risk_shares(weights: Numbers, returns: pd.DataFrame) -> np.ndarray:
    """How much of the portfolio's volatility comes from each holding. They add up to 1."""
    held = _array(weights, 1)
    cov = np.atleast_2d(np.cov(returns.to_numpy(), rowvar=False, ddof=1))
    total = float(held @ cov @ held)
    if total <= 0:
        raise TooShort("the portfolio did not move in this period")
    return held * (cov @ held) / total

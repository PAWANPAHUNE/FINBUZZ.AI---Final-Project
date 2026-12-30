"""Is the result of a test more than luck? What all parts of that question share.

`Bench` runs variations of one strategy on the same prices, each only once, and keeps nothing of a
run but the daily changes of the account. `average_share` is what a coin toss among the same shares
would have had, and `beyond` is what is left of a strategy when that is taken out of it: a rule that
only holds shares while all shares rise is no better than any other rule that holds them.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

import numpy as np

from finbuzz.quant import engine, spec
from finbuzz.quant.engine import Charge, Tested
from finbuzz.quant.prices import Prices
from finbuzz.quant.spec import Strategy
from finbuzz.services.risk.common import SESSIONS

LEAST = 20
"""Fewer days give no ratio, as in finance.stats."""


@dataclass(frozen=True)
class Ran:
    """What is kept of one run: a number for each day of it."""

    days: tuple[date, ...]
    returns: np.ndarray
    """The change of the account on each day. 0 on the first one, on which nothing is held yet."""
    trades: int
    """Purchases that were sold again."""

    @property
    def change(self) -> float:
        return grown(self.returns)

    @property
    def sharpe(self) -> float | None:
        return ratio(self.returns)

    @classmethod
    def of(cls, tested: Tested) -> Ran:
        return cls(tuple(tested.days), np.r_[0.0, tested.returns.to_numpy(dtype=float)],
                   finished(tested))  # fmt: skip


def finished(tested: Tested) -> int:
    """A purchase that was sold in parts is one, as in quant.measures."""
    held = {(p.symbol, p.opened) for p in tested.held}
    return len({(t.symbol, t.opened.day) for t in tested.trades} - held)


class Bench:
    """Every variation goes over the same days with the same money. `prices` begin with the test
    and end with it, so no variation can see a day that the test did not."""

    def __init__(
        self, strategy: Strategy, prices: Prices, bill: Charge, *, cash: Decimal,
        on_run: Callable[[], object] | None = None,
    ) -> None:  # fmt: skip
        self.strategy, self.prices, self.bill, self.cash = strategy, prices, bill, cash
        self.days = prices.days[prices.first :]
        self._on_run = on_run or (lambda: None)
        self._done: dict[tuple, Ran] = {}

    def run(
        self, strategy: Strategy | None = None, start: date | None = None,
        end: date | None = None, bill: Charge | None = None,
    ) -> Ran:  # fmt: skip
        """`bill`: other charges than those of the test. Only the usual ones are remembered."""
        held = strategy or self.strategy
        key = spec.digest(held), start or self.days[0], end or self.days[-1]
        if bill is None and key in self._done:
            return self._done[key]
        self._on_run()
        made = Ran.of(engine.run(held, self.prices, cash=self.cash, bill=bill or self.bill,
                                 start=start, end=end))  # fmt: skip
        if bill is None:
            self._done[key] = made
        return made

    def keep(self, tested: Tested) -> Ran:
        """The test itself was run already, with all its trades."""
        made = Ran.of(tested)
        self._done[spec.digest(self.strategy), made.days[0], made.days[-1]] = made
        return made


# Ratios


def grown(returns: np.ndarray) -> float:
    return float(np.prod(1 + np.asarray(returns, dtype=float)) - 1)


def yearly(returns: np.ndarray) -> float:
    """The steady yearly rate behind these days."""
    held = np.asarray(returns, dtype=float)
    whole = 1 + grown(held)
    return whole ** (SESSIONS / len(held)) - 1 if whole > 0 else -1.0


def day_ratio(returns: np.ndarray) -> float | None:
    """Mean by spread of one day. None for a line that never moves: it has no ratio, not zero."""
    held = np.asarray(returns, dtype=float)
    if len(held) < LEAST or not np.isfinite(held).all() or np.ptp(held) == 0:
        return None
    return float(held.mean() / held.std(ddof=1))


def ratio(returns: np.ndarray) -> float | None:
    """The same for a year: the Sharpe ratio, with a safe return of zero."""
    held = day_ratio(returns)
    return None if held is None else held * math.sqrt(SESSIONS)


# The average share


def average_share(prices: Prices) -> np.ndarray:
    """The change of the average member on each day of the test, dividends included: each share
    counts the same, and only those that could be bought on the evening before. A day on which a
    share did not trade is a day on which it did not move. 0 while there was no member: then nobody
    could buy anything."""
    first, last = prices.first, len(prices.days)
    seen = _held(prices.close)
    made = np.zeros(last - first)
    for n in range(max(first, 1), last):
        before, now = seen[n - 1], seen[n]
        inside = prices.members[n - 1] & np.isfinite(before)
        if not inside.any():
            continue
        moved = now / before - 1
        for symbol, actions in prices.on(n).items():
            at = prices.column[symbol]
            real = prices.price[n, at] / prices.close[n, at]
            if np.isfinite(real):
                paid = sum(a.value for a in actions if a.kind == "dividend")
                moved[at] += paid / real / before[at]
        # On the first day the account holds nothing, whatever the shares do.
        made[n - first] = moved[inside].mean() if n > first else 0.0
    return made


def _held(close: np.ndarray) -> np.ndarray:
    """The last known close of each share on each day."""
    rows = np.where(np.isfinite(close), np.arange(len(close))[:, None], 0)
    newest = np.maximum.accumulate(rows, axis=0)
    return np.take_along_axis(close, newest, axis=0)


@dataclass(frozen=True)
class Beyond:
    returns: np.ndarray
    """The change of each day without the part that goes along with the average share."""
    part: float
    """How much of the average share is in the account: 0.5 moves half as much as it does."""


def beyond(returns: np.ndarray, average: np.ndarray) -> Beyond | None:
    """`part` is the least-squares slope over the same days, so holding any shares by a coin toss
    leaves nothing but its charges. None when the average share is not known on every day."""
    own, all_ = np.asarray(returns, dtype=float), np.asarray(average, dtype=float)
    if own.shape != all_.shape or len(own) < LEAST or not np.isfinite(all_).all():
        return None
    off = all_ - all_.mean()
    moved = float(off @ off)
    part = float(off @ (own - own.mean())) / moved if moved > 0 else 0.0
    return Beyond(own - part * all_, part)


def doubled(strategy: Strategy) -> Strategy:
    """With twice the slippage. The part of a day's volume that may be bought stays."""
    slip = min(2 * strategy.costs.slippage_bps, 1000)
    return strategy.model_copy(
        update={"costs": strategy.costs.model_copy(update={"slippage_bps": slip})}
    )


def twice(bill: Charge) -> Charge:
    def made(side: str, price: Decimal, quantity: int, day: date):
        held = bill(side, price, quantity, day)
        return replace(held, lines={name: 2 * money for name, money in held.lines.items()})

    return made

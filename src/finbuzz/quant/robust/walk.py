"""Walk-forward: choose the numbers on the days that were, then measure them on the days after.

The days are cut into one part more than there are folds. The first part is only learned from. For
each part after it, the values that had the best Sharpe ratio on all days before it are chosen, and
the account is run through that part with them. So every figure of a fold comes from days that the
choice did not see.

A run that ends on a day has the same account until then as a run that goes on, because no rule
looks ahead. So each combination is run once over all days, and what a fold may learn from is the
beginning of that line. `test_a_shorter_run_is_the_beginning_of_a_longer_one` holds this.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from finbuzz.quant.engine import Charge
from finbuzz.quant.prices import Prices
from finbuzz.quant.robust import LEAST, Bench, Ran, day_ratio, grown, numbers, ratio
from finbuzz.quant.spec import Strategy
from finbuzz.services.kit import CannotDo

MOST = 300
"""Combinations. Each one is a whole test."""
FOLDS = 5


@dataclass(frozen=True)
class Fold:
    learned_to: date
    start: date
    end: date
    params: dict[str, float]
    """Those that were chosen."""
    before: float | None
    """Their Sharpe ratio on the days learned from. None: the account never moved there."""
    after: float | None
    """And on the days of the fold."""
    change: float
    rows: tuple[int, int]
    """The days of the fold among all days of the test."""


@dataclass(frozen=True)
class Tried:
    strategy: Strategy
    ran: Ran


@dataclass(frozen=True)
class Walked:
    folds: list[Fold]
    returns: np.ndarray
    """The days of all folds, one after the other. Each fold begins with cash."""
    tried: list[Tried]
    """Every combination, the strategy itself first."""

    @property
    def rows(self) -> tuple[int, int]:
        return self.folds[0].rows[0], self.folds[-1].rows[1]

    @property
    def change(self) -> float:
        return grown(self.returns)

    @property
    def before(self) -> float | None:
        """The usual Sharpe ratio on the days that were learned from."""
        known = [f.before for f in self.folds if f.before is not None]
        return sum(known) / len(known) if known else None

    @property
    def after(self) -> float | None:
        return ratio(self.returns)


def walk_forward(
    strategy: Strategy, prices: Prices, bill: Charge, *, cash: Decimal, folds: int = FOLDS,
    tune: dict[str, list[float]] | None = None, bench: Bench | None = None,
    on_run: Callable[[], object] | None = None,
) -> Walked:  # fmt: skip
    """`tune`: the values that each named number may take. Without it, 20% to each side of every
    number of the rules. The caller counts what comes back in `tried`: each one was looked at."""
    combos = choices(strategy, tune)
    bench = bench or Bench(strategy, prices, bill, cash=cash, on_run=on_run)
    parts = cut(len(bench.days), folds)
    tried = [Tried(one, bench.run(one)) for one in combos]
    made, stitched = [], []
    for begin, end in parts:
        best = tried[best_of([t.ran.returns[:begin] for t in tried])]
        ran = bench.run(best.strategy, start=bench.days[begin], end=bench.days[end - 1])
        stitched.append(ran.returns)
        made.append(Fold(
            learned_to=bench.days[begin - 1], start=bench.days[begin], end=bench.days[end - 1],
            params=dict(best.strategy.params), before=ratio(best.ran.returns[:begin]),
            after=ran.sharpe, change=ran.change, rows=(begin, end),
        ))  # fmt: skip
    return Walked(made, np.concatenate(stitched), tried)


def choices(strategy: Strategy, tune: dict[str, list[float]] | None = None) -> list[Strategy]:
    """Everything a walk will run. Refused before anything runs when that is too much."""
    if tune is not None and (n := numbers.count([*tune.values()])) > MOST:
        raise CannotDo(
            f"these values make {n} combinations, and at most {MOST} are tried: each one is a "
            "whole test, and the more there are, the more luck is in the best one", "too_many",
        )  # fmt: skip
    return numbers.combinations(numbers.dials(strategy), tune)


def cut(days: int, folds: int = FOLDS) -> list[tuple[int, int]]:
    """The first and the last row, not included, of each fold."""
    size = days // (folds + 1)
    if folds < 1 or size < LEAST:
        raise CannotDo(
            f"{days} trading days are too few to walk through in {folds} steps: each step needs "
            f"at least {LEAST} days, and so does what it learns from", "too_short",
        )  # fmt: skip
    # What is left over belongs to the first part, which is only learned from.
    begin = days - size * folds
    return [(begin + n * size, begin + (n + 1) * size) for n in range(folds)]


def best_of(lines: Sequence[np.ndarray]) -> int:
    """The place of the best Sharpe ratio. An account that never moved counts as zero, and the
    first of equal ones wins, which is the strategy as it was written."""
    scores = [day_ratio(line) or 0.0 for line in lines]
    return int(np.argmax(np.round(scores, 12)))

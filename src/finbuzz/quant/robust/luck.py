"""How likely is it that a result is luck?

Two questions are asked of the daily changes, and the worse answer counts:

1. Is the account's own gain more than luck? Only the days on which it moved are used: an account
   that waits in cash has many days of exactly nothing.
2. Is what is left more than luck, when the part that goes along with the average share is taken
   out (`robust.beyond`)? Without this, any rule that holds shares while all shares rise would
   pass, a coin toss too.

The answer is 1 minus the deflated Sharpe ratio (Bailey and Lopez de Prado, 2014;
`finance.stats.deflated_sharpe`): the chance that the true ratio is no better than the best that so
many worthless strategies would show. It counts every try, how long and how uneven the days were.

How good that best one would be is `spread x f(tries)`. Two things are settled here:

- `spread` is that of the ratios of all tries, but at most what luck alone makes of so many days,
  1 / root(days). What lies above that is a real difference, such as a rule that trades itself to
  death, and is no luck that a good result must be charged with.
- Trying more must never make a result look better. Twenty tries that are nearly alike would press
  the spread down. So the best is worked out after the 2nd, the 3rd, .. and the last try, and the
  highest counts: the best of many is at least the best of the first few of them.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import psycopg
from scipy.stats import norm

from finbuzz.finance import stats
from finbuzz.quant import store
from finbuzz.quant.robust import SESSIONS, beyond, day_ratio, ratio, yearly
from finbuzz.quant.store import SHARPE

FORMULA = "1 minus the deflated Sharpe ratio (Bailey and Lopez de Prado)"
BLOCK = 20
"""Days kept together when they are drawn again, about a month."""
ROUNDS = 2000
BLOCKS = 10
"""Parts of the days for the test of the choice among the combinations."""


@dataclass(frozen=True)
class Tries:
    """What was tried before anybody looked at this result."""

    ratios: tuple[float | None, ...]
    """The Sharpe ratio of one day of each try, oldest first. None where it is not known."""
    of_family: int
    """Those of this strategy alone."""
    looks: int = 0
    """Looks at unseen days. They count, but their ratio is of other and far fewer days: beside the
    others it would tell how a stretch of days went, and not how much luck there was to choose."""

    @property
    def count(self) -> int:
        return len(self.ratios) + self.looks


class Shape(NamedTuple):
    """All that the formula needs to know of a line of daily changes. It is kept with a check, so
    that the chance of luck can be worked out again when more was tried."""

    ratio: float
    """The Sharpe ratio of one day."""
    days: int
    skew: float
    kurtosis: float


@dataclass(frozen=True)
class Chances:
    chance: float | None
    """The worse of the two. None: it could not be worked out."""
    own: float | None
    rest: float | None
    best: float
    """The yearly Sharpe ratio that the best of so many worthless strategies would show."""


@dataclass(frozen=True)
class Luck:
    chance: float | None
    """None: it could not be worked out, and `why` says so."""
    own: float | None
    rest: float | None
    """After the average share is taken out. None when that share is not known."""
    tries: int
    of_family: int
    best: float
    """The yearly Sharpe ratio that the best of so many worthless strategies would show."""
    sharpe: float | None
    rest_sharpe: float | None
    part: float | None
    """How much of the average share is in the account."""
    days: int
    moved: int
    """Days on which the account moved. The first question uses these."""
    yearly: stats.Interval | None
    """The yearly change, and the range that holds it in 95 of 100 draws of the same days."""
    rest_yearly: stats.Interval | None
    overfit: float | None
    """How often the best combination of one half of the days was in the lower half in the other."""
    shapes: tuple[Shape | None, Shape | None]
    """Of the days on which the account moved, and of what is left without the average share."""
    why: str = ""


def counted(conn: psycopg.Connection, family: str | None = None, own: str = "") -> Tries:
    """Every try of the space, or only those of one family. `own`: the family to name beside."""
    # As an array, so that no figure leaves the table without what it was made from.
    row = conn.execute(
        "SELECT coalesce(array_agg((summary ->> %(key)s)::float8 ORDER BY id) "
        "FILTER (WHERE kind <> 'holdout'), '{}') AS ratios, "
        "count(*) FILTER (WHERE kind = 'holdout') AS looks "
        "FROM quant_tries WHERE %(f)s::text IS NULL OR family = %(f)s",
        {"key": SHARPE, "f": family},
    ).fetchone()
    return Tries(tuple(row["ratios"]), store.tries(conn, family or own or None), row["looks"])


def chance(
    returns: np.ndarray, conn: psycopg.Connection, family: str | None = None, *,
    average: np.ndarray | None = None, others: Sequence[np.ndarray] = (), own: str = "",
) -> Luck:  # fmt: skip
    """The tries counted are those of the whole space unless a family is named."""
    return measure(returns, counted(conn, family, own), average=average, others=others)


def measure(
    returns: np.ndarray, tries: Tries, *, average: np.ndarray | None = None,
    others: Sequence[np.ndarray] = (),
) -> Luck:  # fmt: skip
    """`average`: the average share on the same days. `others`: the daily changes of every
    combination that was tried on these days, the strategy itself among them."""
    line = np.asarray(returns, dtype=float)
    moved = line[line != 0]
    left = None if average is None else beyond(line, average)
    (own, why), rest = _shape(moved), _shape(left.returns)[0] if left else None
    found = chances((own, rest), len(line), tries)
    return Luck(
        chance=found.chance, own=found.own, rest=found.rest, tries=tries.count,
        of_family=tries.of_family, best=found.best,
        sharpe=ratio(line), rest_sharpe=ratio(left.returns) if left else None,
        part=left.part if left else None, days=len(line), moved=len(moved),
        yearly=_range(line), rest_yearly=_range(left.returns) if left else None,
        overfit=_overfit(others), shapes=(own, rest), why=why,
    )  # fmt: skip


def shapes(
    returns: np.ndarray, average: np.ndarray | None = None
) -> tuple[Shape | None, Shape | None]:  # fmt: skip
    """What to keep of a check: `chances` works the rest out from it."""
    line = np.asarray(returns, dtype=float)
    left = None if average is None else beyond(line, average)
    return _shape(line[line != 0])[0], _shape(left.returns)[0] if left else None


def chances(shapes: Sequence[Shape | None], days: int, tries: Tries) -> Chances:
    """`days`: those of the whole test. The spread of the ratios of whole accounts is wider for
    the days on which this one moved, because these are fewer."""
    own, rest = shapes
    after, spread = _hurdle(tries.ratios, days, tries.looks)
    wider = spread * math.sqrt(days / own.days) if own else spread
    held = _chance(own, after, wider), _chance(rest, after, spread)
    known = [c for c in held if c is not None]
    return Chances(max(known) if held[0] is not None else None, *held,
                   _best(after, spread) * math.sqrt(SESSIONS))  # fmt: skip


def _shape(line: np.ndarray) -> tuple[Shape | None, str]:
    held = day_ratio(line)
    if held is None:
        return None, "the account hardly ever moved"
    off = (line - line.mean()) / line.std()
    made = Shape(held, len(line), float((off**3).mean()), float((off**4).mean()))
    try:
        stats.sharpe_chance(*made, 0.0)
    except ValueError as problem:
        return None, f"it cannot be worked out: {problem}"
    return made, ""


def _chance(shape: Shape | None, after: int, spread: float) -> float | None:
    """1 minus finance.stats.deflated_sharpe, from the shape of the line in place of the line."""
    return None if shape is None else 1 - stats.sharpe_chance(*shape, _best(after, spread))


def _hurdle(
    ratios: Sequence[float | None], days: int, looks: int = 0
) -> tuple[int, float]:  # fmt: skip
    """After how many tries the best by luck is highest, and the spread of the ratios then. (n, 0)
    when nothing was chosen from."""
    ran = np.arange(1, len(ratios) + 1)
    count = ran + looks
    known = np.array([np.nan if r is None else r for r in ratios], dtype=float)
    there = np.isfinite(known)
    seen, held = np.cumsum(there), np.where(there, known, 0.0)
    # Around the first ones, so that large sums do not eat small differences.
    held = np.where(there, held - (held[there].mean() if there.any() else 0.0), 0.0)
    noise = 1 / math.sqrt(max(days - 1, 1))
    with np.errstate(all="ignore"):
        square = np.cumsum(held**2) - np.where(seen > 0, np.cumsum(held) ** 2 / seen, 0.0)
        # A try whose ratio nobody knows counts as far off as luck alone would put it.
        spread = np.sqrt((np.maximum(square, 0) + (ran - seen) * noise**2) / (ran - 1))
    spread = np.minimum(np.where(spread < 1e-9, 0.0, spread), noise)
    if len(count) < 2:
        return 1, 0.0
    best = spread[1:] * _times(count[1:])
    at = int(np.argmax(best)) + 1
    return int(count[at]), float(spread[at])


def _times(count: np.ndarray) -> np.ndarray:
    """f(tries) of finance.stats.best_by_luck, for many counts at once."""
    return (1 - stats.EULER) * norm.ppf(1 - 1 / count) + stats.EULER * norm.ppf(
        1 - 1 / (count * math.e)
    )


def _best(after: int, spread: float) -> float:
    return stats.best_by_luck(after, spread) if spread > 0 else 0.0


def _range(line: np.ndarray) -> stats.Interval | None:
    if len(line) < 2 * BLOCK or np.ptp(line) == 0:
        return None
    return stats.bootstrap(line, yearly, block=BLOCK, rounds=ROUNDS)


def _overfit(others: Sequence[np.ndarray]) -> float | None:
    """Combinations that gave the very same account are one."""
    alike = {np.round(line, 12).tobytes(): line for line in others if np.ptp(line) > 0}
    if len(alike) < 2:
        return None
    try:
        return stats.overfitting(np.column_stack([*alike.values()]), BLOCKS)
    except ValueError:
        return None


def expected(returns: np.ndarray, days: int, seed: int = 7) -> tuple[float, float] | None:
    """The change over so many days that 95 of 100 draws from the tested days would give."""
    line = np.asarray(returns, dtype=float)
    if len(line) < 2 * BLOCK or days < 1 or np.ptp(line) == 0:
        return None
    chance_ = np.random.default_rng(seed)
    begins = chance_.integers(0, len(line), (ROUNDS, math.ceil(days / BLOCK)))
    places = (begins[:, :, None] + np.arange(BLOCK)).reshape(ROUNDS, -1)[:, :days] % len(line)
    low, high = np.quantile(np.prod(1 + line[places], axis=1) - 1, [0.025, 0.975])
    return float(low), float(high)

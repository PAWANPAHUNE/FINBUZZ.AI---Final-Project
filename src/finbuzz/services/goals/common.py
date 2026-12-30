"""What the goal services share: assumptions that are named as such, and round figures."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np

from finbuzz.services.funds.common import values
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.priced import corrected
from finbuzz.services.saving import local_day

SERVICE = "Personal Finance & Retirement"
GROWS, SWINGS, PRICES = 9, 12, 6
ASSUMED = (
    f"Finbuzz starts with {GROWS}% growth, {SWINGS}% swing and {PRICES}% rise of prices a year. "
    "These are cautious round figures and not a measurement or a forecast. Put in your own."
)
GROWS_HELP = "Growth a year you assume, in percent, after costs and tax"
SWINGS_HELP = (
    "How much a year may differ from that, in percent. A deposit has almost none, a mix of shares "
    "and bonds about 10, shares alone 15 to 20"
)
LIKE_HELP = (
    "Or take the swing from the past of a fund (its AMFI number) or an index such as NIFTY50. The "
    "growth stays your own assumption"
)
YEARS_BACK, LEAST_MONTHS = 10, 36
THE_SUM_YOU_PAY = datetime(2026, 12, 26, 18, 30, tzinfo=UTC)
"""Since then the futures of an answer are those of the sum that you pay. Before, they were those of
the sum that would be enough."""


THE_WHOLE_SUM = datetime(2026, 12, 30, 5, 5, tzinfo=UTC)
"""Since then all of the sum that you pay is invested in the futures, also what no goal needs."""


def swing(ctx: Context, given: float | None, like: str) -> tuple[float, str]:
    """As a fraction, with one sentence on where it comes from."""
    like = like.strip().upper()
    if given is not None and like:
        raise CannotDo("enter a swing, or a fund or index to take it from, but not both")
    if not like:
        used = SWINGS if given is None else float(given)
        return used / 100, f"The swing of {used:g}% a year is an assumption."
    today = local_day("IN")
    start = today - timedelta(YEARS_BACK * 365)
    if like.isdigit():
        line = values(ctx, like, start, today)
    else:
        if ctx.data.instrument(like).kind != "index":
            raise CannotDo(f"{like} is no index. Enter an index or the number of a fund")
        line = corrected(ctx.data.bars(like, start, today)).frame()["close"]
    months = np.log(line.resample("ME").last().dropna()).diff().dropna()
    if len(months) < LEAST_MONTHS:
        raise CannotDo(f"{like} has only {len(months)} months of values; {LEAST_MONTHS} are needed")
    found = float(months.std() * 12**0.5)
    return found, (f"The swing of {found * 100:.1f}% a year was measured on {len(months)} months "
                   f"of {like}. The years to come can be wilder.")  # fmt: skip


def two(value: float) -> float:
    return round(float(value), 2)


def money(value: float) -> float:
    """A plan is no more exact than a rupee."""
    return float(round(value))


CLOSE = 0.5
"""Half a rupee: closer than that two payments are the same."""


def of_hundred(share: float) -> int:
    """Never 100 or 0 unless it was every future."""
    return min(max(round(share * 100), 1 if share > 0 else 0), 99 if share < 1 else 100)

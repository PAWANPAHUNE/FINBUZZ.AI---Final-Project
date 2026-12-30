"""Quarterly and yearly profit per share of one company, the same share all along."""

from __future__ import annotations

from datetime import date

from finbuzz.data.contracts import Action, DataGap, Figure
from finbuzz.services.kit import Context

OLD_DAYS = 200
"""A quarter that ended longer ago has a newer one that must have been published since."""
NEEDED = {"quarter": 5, "year": 4}
STEP = {"quarter": 365.25 / 4, "year": 365.25}
NAMES = ("eps", "revenue", "net_profit")
CLOSE = 0.12


def statements(
    ctx: Context, symbol: str, market: str, day: date, periods: tuple[str, ...] = (*NEEDED,)
) -> dict[str, list[dict]]:
    """`quarter` and `year`: statements of the original's shape, newest first and without holes."""
    held = ctx.data.figures(symbol, market=market, known_on=day, names=list(NAMES))
    shared = [a for a in ctx.data.actions(symbol, market=market, known_on=day)
              if a.kind in ("split", "bonus")]  # fmt: skip
    return {p: _of(p, [f for f in held if f.period == p], shared, day) for p in periods}


def _of(period: str, rows: list[Figure], shared: list[Action], day: date) -> list[dict]:
    for name in NAMES:
        if len({f.unit for f in rows if f.name == name}) > 1:
            raise DataGap("two_currencies", "its results are in more than one currency")
    ends: dict[date, dict[str, float]] = {}
    for f in rows:
        ends.setdefault(f.period_end, {})[f.name] = f.value
    newest = sorted(ends, reverse=True)
    word, needed = {"quarter": "quarters", "year": "years"}[period], NEEDED[period]
    if len(newest) < needed:
        raise DataGap("few_periods", f"results of {len(newest)} {word} are known, {needed} needed")
    if period == "quarter" and (day - newest[0]).days > OLD_DAYS:
        raise DataGap("old_results", f"the newest known quarter ended on {newest[0]:%d %b %Y}")
    for n, end in enumerate(newest[:needed]):
        if abs((newest[0] - end).days - n * STEP[period]) > 20:
            raise DataGap("missing_period", f"one of the last {needed} {word} is missing")
        if not {"eps", "revenue"} <= ends[end].keys():
            raise DataGap("missing_figure", f"profit per share or sales of {end:%b %Y} is missing")
    used = {e: ends[e] for e in newest[:needed]}
    factors = _factors(used, shared)
    return [{"date": e.isoformat(), "eps": used[e]["eps"] / factors[e],
             "revenue": used[e]["revenue"]} for e in used]  # fmt: skip


def _factors(used: dict[date, dict[str, float]], shared: list[Action]) -> dict[date, float]:
    """By how much each profit per share must be divided.

    Some sources already restate old figures after a split and some do not. The number of shares
    behind a figure, profit divided by profit per share, tells which it is.
    """
    first, made = min(used), {}
    total = 1.0
    for a in shared:
        if a.ex_day > first:
            total *= a.value
    if total == 1:
        return dict.fromkeys(used, 1.0)
    counts = {e: _shares(f) for e, f in used.items()}
    now = counts[max(used)]
    since = _after(shared, max(used))
    if not now or None in counts.values():
        raise DataGap("unclear_split", "a split or bonus falls between the results, and it is not "
                      "clear whether the old profits per share include it")  # fmt: skip
    for end, count in counts.items():
        between = _after(shared, end) / since
        if abs(now / count / between - 1) <= CLOSE:
            made[end] = between
        elif abs(now / count - 1) <= CLOSE:
            made[end] = 1.0
        else:
            raise DataGap("unclear_split", "a split or bonus falls between the results, and the "
                          "number of shares does not fit it")  # fmt: skip
    return made


def _after(shared: list[Action], end: date) -> float:
    factor = 1.0
    for a in shared:
        if a.ex_day > end:
            factor *= a.value
    return factor


def _shares(held: dict[str, float]) -> float | None:
    profit, each = held.get("net_profit"), held["eps"]
    return profit / each if profit and each and profit / each > 0 else None

"""Looks for figures from the future in the prices of a test, before anybody believes its result.

On a few evenings the same rules are asked twice: once on the prices that the test uses, and once
on prices that end on that evening, as somebody had them then. Every answer must be the same. Who
was a member and when a share was split is compared for all days.

It finds a rule that reaches behind its evening, prices corrected for a split that was still to
come, and members of a later day. It cannot find a source that wrote tomorrow's price under today:
both sides would read it. `universe.load` puts each price on the day that its source names, and a
split that the prices themselves contradict leaves the share out.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from datetime import date

import numpy as np

from finbuzz.data.contracts import BESIDE
from finbuzz.quant.engine import SHARES_CHANGE, answer, of_market
from finbuzz.quant.formula import View
from finbuzz.quant.prices import SAME, Prices, splits
from finbuzz.quant.spec import STOP_RANGE, Strategy

NEARLY = 1e-7
"""Figures closer than this part of themselves are the same. Computers round in the last digits."""
CHANGES = (*SHARES_CHANGE, *BESIDE)
"""All that old prices are corrected for."""
MOST_NAMED = 3


def same_when_cut(strategy: Strategy, prices: Prices, sample: int = 12, seed: int = 7) -> list[str]:
    """What was different, in plain words. Empty: no figure from the future was found. `sample`
    evenings are asked, always the same ones for the same `seed`."""
    rows = range(prices.first, len(prices.days))
    chosen = sorted(random.Random(seed).sample(rows, min(sample, len(rows))))
    return [*_members(prices), *_splits(prices), *_answers(strategy, prices, chosen)]


# Who was a member


def _members(prices: Prices) -> list[str]:
    """The days on which somebody counts as a member who was none by the list of that day."""
    known, wrong = sorted(prices.roster), []
    for n in range(prices.first, len(prices.days)):
        day = prices.days[n]
        newest = max((d for d in known if d <= day), default=None)
        listed = prices.roster[newest] if newest else frozenset()
        held = {prices.symbols[at] for at in np.flatnonzero(prices.members[n])}
        if strange := sorted(held - listed):
            wrong.append(f"{_text(day)}: {_some(strange)} counted as a member and was none")
        elif lost := sorted((listed & set(prices.symbols)) - held):
            wrong.append(f"{_text(day)}: {_some(lost)} was a member and did not count")
    return wrong[:MOST_NAMED]


# Splits


def _splits(prices: Prices) -> list[str]:
    """The prices show by themselves on which day their correction changes. It must be the ex-day,
    and nothing may be corrected for a split after the last day."""
    wrong = []
    for symbol in prices.symbols:
        told = _told(prices, symbol)
        shown = splits(prices, symbol)
        for day in sorted(told.keys() | shown.keys()):
            if not np.isclose(told.get(day, 1.0), shown.get(day, 1.0), rtol=NEARLY, atol=0):
                wrong.append(
                    f"{symbol}: the old prices are corrected for a split on {_text(day)} "
                    f"by {shown.get(day, 1.0):.6g}, and it was {told.get(day, 1.0):.6g}"
                )
        if not np.isclose(_left_over(prices, symbol), 1.0, rtol=NEARLY, atol=0):
            wrong.append(f"{symbol}: its prices are corrected for a split after the last day")
    return wrong[:MOST_NAMED]


def _told(prices: Prices, symbol: str) -> dict[date, float]:
    """What the sources say, on the first day after it with a price: there the prices show it."""
    at = prices.column[symbol]
    traded = [prices.days[n] for n in np.flatnonzero(np.isfinite(prices.close[:, at]))]
    found: dict[date, float] = {}
    for action in prices.actions.get(symbol, ()):
        if action.kind in CHANGES and traded and action.ex_day > traded[0]:
            day = next((d for d in traded if d >= action.ex_day), None)
            if day:
                found[day] = found.get(day, 1.0) * action.value
    return found


def _left_over(prices: Prices, symbol: str) -> float:
    """The correction of the last price there is, without the splits that came after it."""
    at = prices.column[symbol]
    traded = np.flatnonzero(np.isfinite(prices.close[:, at]))
    if not len(traded):
        return 1.0
    last = traded[-1]
    by = float(prices.price[last, at] / prices.close[last, at])
    for action in prices.actions.get(symbol, ()):
        if action.kind in CHANGES and prices.days[last] < action.ex_day <= prices.days[-1]:
            by /= action.value
    return by


# The answers of the rules


def _answers(strategy: Strategy, prices: Prices, chosen: list[int]) -> list[str]:
    wrong = []
    for n in chosen:
        now, then = prices.view(n), prices.cut(n).view(n)
        if now.day != then.day or now.symbols != then.symbols:
            wrong.append(f"{_text(prices.days[n])}: the evening shows another day or other shares")
            continue
        a, b = (np.asarray(view.series("index_close"), dtype=float) for view in (now, then))
        if not np.array_equal(a, b, equal_nan=True):
            wrong.append(f"{_text(now.day)}: the closes of the index are other ones when the days "
                         "after it are taken away")  # fmt: skip
            continue
        for name, rule in strategy.market_rules().items():
            if of_market(strategy, rule, now) != of_market(strategy, rule, then):
                wrong.append(f"{_text(now.day)}: {name} gives another answer when the days after "
                             "it are taken away")  # fmt: skip
        for name, rule in _rules(strategy):
            if differ := _different(strategy, rule, now, then):
                wrong.append(f"{_text(now.day)}: {name} gives another answer for {_some(differ)} "
                             "when the days after it are taken away")  # fmt: skip
    return wrong[:MOST_NAMED]


def _rules(strategy: Strategy) -> Iterator[tuple[str, str]]:
    yield from strategy.rules().items()
    if strategy.exit.ranges:
        # In money of the day: the range itself is corrected, and so is the price it is set beside.
        yield "the average range of the stop", f"{STOP_RANGE} / close"


def _different(strategy: Strategy, rule: str, now: View, then: View) -> list[str]:
    with np.errstate(all="ignore"):
        a, b = (np.asarray(answer(strategy, rule, view), dtype=float) for view in (now, then))
    same = np.isclose(a, b, rtol=NEARLY, atol=SAME, equal_nan=True)
    return [now.symbols[n] for n in np.flatnonzero(~same)]


def _some(names: list[str]) -> str:
    more = f" and {len(names) - MOST_NAMED} more" if len(names) > MOST_NAMED else ""
    return ", ".join(names[:MOST_NAMED]) + more


def _text(day: date) -> str:
    return f"{day:%d %b %Y}"

"""The same rules under worse conditions: twice the costs, other numbers, another first day."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from finbuzz.quant.robust import Bench, Ran, doubled, numbers, twice
from finbuzz.quant.robust.numbers import Dial, Dials
from finbuzz.quant.spec import BadStrategy, Strategy

PERCENT = (10, 20)
STARTS = 12
APART = 21
"""Trading days from one later start to the next, about a month. So twelve of them see every part
of a year, and each day of the week."""
MOST_OF_TEST = 0.5
"""Later starts take at most this part of a short test away."""


@dataclass(frozen=True)
class Nudge:
    dial: Dial
    percent: float
    """How far it was meant to move. A whole number moves by at least one."""
    value: float
    strategy: Strategy


@dataclass(frozen=True)
class Nudged:
    nudge: Nudge
    ran: Ran


@dataclass(frozen=True)
class Later:
    start: date
    ran: Ran


def doubled_costs(bench: Bench) -> Ran:
    """Charges and slippage twice. How much of a day's volume may be bought stays as it was."""
    return bench.run(doubled(bench.strategy), bill=twice(bench.bill))


def nudges(held: Dials, percent: Sequence[float] = PERCENT) -> list[Nudge]:
    """Each number moved up and down, one at a time. Two steps to the same value are one, and a
    value that the rules cannot use is left out."""
    made = []
    for dial in held.held:
        seen = {dial.value}
        for by in sorted({-p for p in percent} | {*percent}):
            value = numbers.moved(dial, by)
            if value in seen or value <= 0 < dial.value:
                continue
            seen.add(value)
            try:
                made.append(Nudge(dial, by, value, numbers.with_dial(held.strategy, dial, value)))
            except BadStrategy:
                continue
    return made


def nudged(bench: Bench, held: Dials, percent: Sequence[float] = PERCENT) -> list[Nudged]:
    return [Nudged(one, bench.run(one.strategy)) for one in nudges(held, percent)]


def starts(days: Sequence[date], count: int = STARTS) -> list[date]:
    apart = min(APART, int(len(days) * MOST_OF_TEST) // count)
    return [days[n * apart] for n in range(1, count + 1)] if apart else []


def later_start(bench: Bench, count: int = STARTS) -> list[Later]:
    """The same rules with the same money, begun on other days. Everything ends on the same day."""
    return [Later(day, bench.run(start=day)) for day in starts(bench.days, count)]

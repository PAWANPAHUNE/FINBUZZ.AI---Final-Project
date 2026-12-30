"""Whole shares that keep every limit after charges and come as near to a goal as can be.

A linear solver (HiGHS, in scipy) proposes; exact decimals decide. Charges round to paise and
rupees, so the solver works with two straight lines around them:

- first with charges anywhere between the lines. Nothing real is shut out, so its best value is a
  bound: no plan can do better. If that very plan holds in exact decimals, it is the best one.
- if not, with the line that is worse for each limit. That plan holds, and small exact steps make
  it better. What is left between it and the bound is told as the gap.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

CASH = "cash"
GOALS = ("least_change", "targets", "lowest_risk", "fewest_orders")
Goal = Literal["least_change", "targets", "lowest_risk", "fewest_orders"]
TAIL = 0.1
"""The worst tenth of the weeks counts as the risk."""
SCALE = 1000.0
"""Money is given to the solver in thousandths of everything, which keeps its numbers near one."""
ZERO, HUNDRED = Decimal(0), Decimal(100)
PAD = Decimal(2)
"""More than the rounding of all charges of one order."""
NEAR = 0.001
"""A plan within a thousandth of everything from the bound is not solved a second time."""
SAME = 1e-7
"""Two values this near, as a part of everything, are the same."""


@dataclass(frozen=True)
class Asset:
    key: str
    price: Decimal
    now: int = 0
    buy: bool = True
    sell: bool = True


@dataclass(frozen=True)
class Rule:
    """`most` and `least` are percent of everything after charges, or a number of holdings.

    `members` are keys of assets and fixed holdings, and CASH.
    """

    label: str
    members: frozenset[str]
    most: Decimal | None = None
    least: Decimal | None = None
    count: bool = False


@dataclass(frozen=True)
class Aim:
    """These together should be this percent of everything. Both are taken before charges."""

    members: frozenset[str]
    percent: Decimal


Charge = Callable[[str, Decimal, int], Decimal]


@dataclass(frozen=True)
class Case:
    assets: tuple[Asset, ...]
    fixed: Mapping[str, Decimal]
    """Money in what is not traded."""
    cash: Decimal
    rules: tuple[Rule, ...]
    charge: Charge
    """All charges of one order: side, price, quantity."""

    @property
    def total(self) -> Decimal:
        held = sum((a.price * a.now for a in self.assets), ZERO)
        return self.cash + held + sum(self.fixed.values(), ZERO)


@dataclass(frozen=True)
class Settled:
    """Exactly what is left when every order is done."""

    worth: dict[str, Decimal]
    cash: Decimal
    charges: Decimal
    turnover: Decimal

    @property
    def total(self) -> Decimal:
        return self.cash + sum(self.worth.values(), ZERO)


@dataclass(frozen=True)
class Found:
    quantities: dict[str, int]
    value: float
    """What the goal measures, in money or as a number of orders. Less is better."""
    bound: float
    """No plan within the limits has less."""
    proven: bool
    seconds: float = 0

    @property
    def gap(self) -> float:
        return max(self.value - self.bound, 0.0)


class Clash(ValueError):
    """No plan keeps all the limits. `labels` are limits that cannot be kept together."""

    def __init__(self, labels: list[str]) -> None:
        super().__init__(f"these limits cannot be kept together: {'; '.join(labels)}")
        self.labels = labels


class NoTime(ValueError):
    """The solver ran out of time. That is no proof that nothing exists."""


# Exact


def settle(case: Case, quantities: Mapping[str, int]) -> Settled:
    worth, cash, charges, turnover = dict(case.fixed), case.cash, ZERO, ZERO
    for a in case.assets:
        step = quantities[a.key] - a.now
        worth[a.key] = a.price * quantities[a.key]
        if step:
            turnover += a.price * abs(step)
            charges += case.charge("buy" if step > 0 else "sell", a.price, abs(step))
        cash -= a.price * step
    return Settled(worth, cash - charges, charges, turnover)


def broken(case: Case, held: Settled) -> list[str]:
    """Names of the limits that this breaks, tested without any tolerance."""
    found = ["the money there is"] if held.cash < 0 else []
    total = held.total
    for rule in case.rules:
        if rule.count:
            amount = Decimal(sum(1 for m in rule.members if held.worth.get(m)))
            most, least = rule.most, rule.least
        else:
            amount = HUNDRED * sum((_worth(held, m) for m in rule.members), ZERO)
            most = None if rule.most is None else rule.most * total
            least = None if rule.least is None else rule.least * total
        if (most is not None and amount > most) or (least is not None and amount < least):
            found.append(rule.label)
    return found


def _worth(held: Settled, member: str) -> Decimal:
    return held.cash if member == CASH else held.worth.get(member, ZERO)


def measure(
    case: Case, held: Settled, quantities: Mapping[str, int], goal: Goal,
    aims: Sequence[Aim] = (), weeks: np.ndarray | None = None,
) -> float:  # fmt: skip
    if goal == "least_change":
        return float(held.turnover)
    if goal == "fewest_orders":
        return float(sum(quantities[a.key] != a.now for a in case.assets))
    if goal == "targets":
        total = case.total
        before = replace(held, cash=held.cash + held.charges)
        return float(sum((abs(sum((_worth(before, m) for m in aim.members), ZERO)
                              - aim.percent * total / HUNDRED) for aim in aims), ZERO))  # fmt: skip
    return tail_loss(np.array([float(held.worth[a.key]) for a in case.assets]), weeks)


def tail_loss(money: np.ndarray, weeks: np.ndarray) -> float:
    """Average loss over the worst tenth of the weeks."""
    losses = np.sort(-(weeks @ money))[::-1]
    return float(losses[: _tail(len(losses))].mean())


def _tail(count: int) -> int:
    return max(1, math.ceil(count * TAIL))


# The linear program


@dataclass(frozen=True)
class _Line:
    """low + rate x quantity <= charges <= high + rate x quantity, for one order that is made."""

    rate: float
    low: float
    high: float


def _line(case: Case, asset: Asset, side: str, most: int) -> _Line:
    if most <= 0:
        return _Line(0, 0, 0)
    sizes = sorted({1, most, *(round(most ** (n / 40)) for n in range(41))})
    bills = {n: case.charge(side, asset.price, n) for n in sizes}
    half = max(most // 2, 1)
    rate = (bills[most] - case.charge(side, asset.price, half)) / (most - half) \
        if most > half else ZERO  # fmt: skip
    over = [bills[n] - rate * n for n in sizes]
    pad = PAD if any(bills.values()) else ZERO
    return _Line(float(rate), float(max(min(over) - pad, -rate)), float(max(over) + pad))


class _Program:
    """Collects variables and rows. Columns: buy, sell, any buy, any sell, held, charges, more."""

    def __init__(self, case: Case, *, careful: bool, whole: bool = True) -> None:
        self.case, self.careful = case, careful
        self.unit = SCALE / float(case.total)
        n = self.n = len(case.assets)
        self.price = np.array([float(a.price) for a in case.assets]) * self.unit
        self.most_buy = [int(case.total / a.price) if a.buy else 0 for a in case.assets]
        self.most_sell = [a.now if a.sell else 0 for a in case.assets]
        self.buys = [_line(case, a, "buy", m) for a, m in
                     zip(case.assets, self.most_buy, strict=True)]  # fmt: skip
        self.sells = [_line(case, a, "sell", m) for a, m in
                      zip(case.assets, self.most_sell, strict=True)]  # fmt: skip
        self.charges = 5 * n
        self.size = 5 * n + 1
        self.high = [*self.most_buy, *self.most_sell, *[1] * (3 * n), np.inf]
        self.low = [0.0] * self.size
        self.whole = [1 if whole else 0] * (5 * n) + [0]
        self.rows: list[tuple[dict[int, float], float, float]] = []
        self.goal: dict[int, float] = {}
        self._orders()
        for rule in case.rules:
            self._rule(rule)

    def add(self, count: int, low: float) -> int:
        first = self.size
        self.size += count
        self.low += [low] * count
        self.high += [np.inf] * count
        self.whole += [0] * count
        return first

    def row(self, terms: dict[int, float], low: float = -np.inf, high: float = np.inf) -> None:
        self.rows.append((terms, low, high))

    def _orders(self) -> None:
        n = self.n
        for i, asset in enumerate(self.case.assets):
            self.row({i: 1, 2 * n + i: -max(self.most_buy[i], 1)}, high=0)
            self.row({n + i: 1, 3 * n + i: -max(self.most_sell[i], 1)}, high=0)
            self.row({i: 1, 2 * n + i: -1}, low=0)
            self.row({n + i: 1, 3 * n + i: -1}, low=0)
            self.row({2 * n + i: 1, 3 * n + i: 1}, high=1)
            top = asset.now + self.most_buy[i]
            self.row({i: 1, n + i: -1, 4 * n + i: -max(top, 1)}, high=-asset.now)
            self.row({i: 1, n + i: -1, 4 * n + i: -1}, low=-asset.now)
        for upper in (False, True):
            terms = self._paid(upper)
            self.row({**{k: -v for k, v in terms.items()}, self.charges: 1},
                     **({"high": 0} if upper else {"low": 0}))  # fmt: skip
        # What is spent is there: cash, less purchases, plus sales, less charges.
        spent = {i: self.price[i] for i in range(n)}
        spent |= {n + i: -self.price[i] for i in range(n)}
        self._with_charges(spent, 1.0, high=float(self.case.cash) * self.unit)

    def _paid(self, upper: bool) -> dict[int, float]:
        n, terms = self.n, {}
        for i in range(n):
            for start, line in ((0, self.buys[i]), (n, self.sells[i])):
                terms[start + i] = line.rate * self.unit
                terms[2 * n + start + i] = (line.high if upper else line.low) * self.unit
        return terms

    def _with_charges(self, terms: dict[int, float], times: float, *, low: float = -np.inf,
                      high: float = np.inf) -> None:  # fmt: skip
        """A row that also has `times` the charges in it."""
        if not self.careful:
            self.row({**terms, self.charges: times}, low, high)
            return
        for bound, upper in ((high, times > 0), (low, times < 0)):
            if math.isinf(bound):
                continue
            made = dict(terms)
            for column, value in self._paid(upper).items():
                made[column] = made.get(column, 0.0) + times * value
            self.row(made, **({"high": bound} if bound is high else {"low": bound}))

    def _amount(self, members: frozenset[str]) -> tuple[dict[int, float], float, float]:
        """Their money as: terms, a constant, and how often the charges count in it."""
        with_cash = CASH in members
        terms, fixed = {}, sum((v for k, v in self.case.fixed.items() if k in members), ZERO)
        constant = float(fixed) * self.unit
        for i, asset in enumerate(self.case.assets):
            weight = (asset.key in members) - with_cash
            if weight:
                terms[i] = weight * self.price[i]
                terms[self.n + i] = -weight * self.price[i]
            if asset.key in members:
                constant += asset.now * self.price[i]
        if with_cash:
            constant += float(self.case.cash) * self.unit
        return terms, constant, -1.0 if with_cash else 0.0

    def _rule(self, rule: Rule) -> None:
        if rule.count:
            fixed = sum(1 for k, v in self.case.fixed.items() if k in rule.members and v)
            terms = {4 * self.n + i: 1.0 for i, a in enumerate(self.case.assets)
                     if a.key in rule.members}  # fmt: skip
            self.row(terms, -np.inf if rule.least is None else float(rule.least) - fixed,
                     np.inf if rule.most is None else float(rule.most) - fixed)  # fmt: skip
            return
        terms, constant, times = self._amount(rule.members)
        for percent, side in ((rule.most, "high"), (rule.least, "low")):
            if percent is not None:
                part = float(percent) / 100
                self._with_charges(terms, times + part, **{side: part * SCALE - constant})

    # Goals

    def aim(self, goal: Goal, aims: Sequence[Aim], weeks: np.ndarray | None) -> None:
        n = self.n
        if goal == "least_change":
            self.goal = {i: self.price[i % n] for i in range(2 * n)}
        elif goal == "fewest_orders":
            self.goal = dict.fromkeys(range(2 * n, 4 * n), 1.0)
        elif goal == "targets":
            first = self.add(len(aims), 0.0)
            for k, one in enumerate(aims):
                terms, constant, _ = self._amount(one.members)
                wanted = float(one.percent) / 100 * SCALE - constant
                self.row({**terms, first + k: -1.0}, high=wanted)
                self.row({**terms, first + k: 1.0}, low=wanted)
                self.goal[first + k] = 1.0
        else:
            self._risk(weeks)

    def _risk(self, weeks: np.ndarray) -> None:
        """Average of the worst weeks as a linear program (Rockafellar and Uryasev, 2000)."""
        count, n = len(weeks), self.n
        level, over = self.add(1, -np.inf), self.add(count, 0.0)
        now = np.array([a.now for a in self.case.assets]) * self.price
        for week, moved in enumerate(weeks):
            terms = {i: float(moved[i]) * self.price[i] for i in range(n)}
            terms |= {n + i: -v for i, v in list(terms.items())}
            self.row({**terms, level: 1.0, over + week: 1.0}, low=-float(moved @ now))
        self.goal = {level: 1.0} | {over + w: 1 / _tail(count) for w in range(count)}

    def run(self, seconds: float) -> tuple[np.ndarray | None, float, bool]:
        """The plan, a value that none can beat, and whether the solver finished."""
        lines = np.zeros((len(self.rows), self.size))
        for k, (terms, _, _) in enumerate(self.rows):
            for column, value in terms.items():
                lines[k, column] = value
        cost = np.zeros(self.size)
        for column, value in self.goal.items():
            cost[column] = value
        done = milp(
            cost, integrality=self.whole, bounds=Bounds(self.low, self.high),
            constraints=LinearConstraint(lines, [r[1] for r in self.rows],
                                         [r[2] for r in self.rows]),
            options={"time_limit": seconds, "mip_rel_gap": 1e-9},
        )  # fmt: skip
        if done.status == 2:
            return None, math.inf, True
        bound = done.mip_dual_bound if done.mip_dual_bound is not None else -math.inf
        return done.x, float(bound), done.status == 0

    def quantities(self, found: np.ndarray) -> dict[str, int]:
        return {a.key: a.now + round(found[i]) - round(found[self.n + i])
                for i, a in enumerate(self.case.assets)}  # fmt: skip


# Solving


def solve(
    case: Case, goal: Goal, *, aims: Sequence[Aim] = (), weeks: np.ndarray | None = None,
    seconds: float = 10,
) -> Found:  # fmt: skip
    """Raises Clash when no plan keeps the limits and NoTime when none was found in time.

    `weeks` has one row for each past week and one column for each asset, as changes.
    """
    started = time.monotonic()
    if case.total <= 0:
        raise ValueError("there is no money in it")
    if goal == "lowest_risk" and weeks is None:
        raise ValueError("the risk needs past weeks")

    def value(quantities: Mapping[str, int]) -> float:
        held = settle(case, quantities)
        return measure(case, held, quantities, goal, aims, weeks)

    first = _Program(case, careful=False)
    first.aim(goal, aims, weeks)
    found, bound, _ = first.run(seconds)
    if found is None and math.isinf(bound) and bound > 0:
        raise Clash(clash(case, seconds))
    bound = bound if goal == "fewest_orders" else bound / first.unit
    same = SAME * float(case.total)
    plans = []
    if found is not None and _good(case, plan := first.quantities(found)):
        if value(plan) <= bound + same:
            return Found(plan, value(plan), min(bound, value(plan)), True, _since(started))
        plans.append(plan)
    near = bool(plans) and value(plans[0]) - bound <= NEAR * float(case.total)
    if goal == "fewest_orders" or not near:
        second = _Program(case, careful=True)
        second.aim(goal, aims, weeks)
        found, _, _ = second.run(seconds)
        if found is not None and _good(case, plan := second.quantities(found)):
            plans.append(plan)
    if not plans:
        plans = _repaired(case, first, seconds)
    until = time.monotonic() + seconds / 2
    best = _polish(case, min(plans, key=value), value, until)
    got = value(best)
    bound = max(bound, 0.0) if goal != "lowest_risk" else bound
    return Found(best, got, min(bound, got), got <= bound + same, _since(started))


def _since(started: float) -> float:
    return time.monotonic() - started


def _good(case: Case, quantities: Mapping[str, int]) -> bool:
    return min(quantities.values(), default=0) >= 0 and not broken(case, settle(case, quantities))


def _repaired(case: Case, program: _Program, seconds: float) -> list[dict[str, int]]:
    """The limits can only just be kept, or not at all. Exact steps look around the best guess."""
    found, _, finished = program.run(seconds)
    if found is not None:
        start = program.quantities(found)
        near = _near(case, start)
        if near is not None:
            return [near]
    if not finished:
        raise NoTime("no plan was found in time; that is no proof that there is none")
    raise Clash(clash(case, seconds, careful=True))


def _near(case: Case, start: dict[str, int]) -> dict[str, int] | None:
    for step in _steps(case, start):
        if _good(case, step):
            return step
    return None


def _steps(case: Case, at: dict[str, int]):
    """Every plan with one or two holdings changed by one or two shares."""
    moves = [(a, d) for a in case.assets for d in (-1, 1, -2, 2)]
    for k, (a, d) in enumerate(moves):
        one = _moved(a, at, d)
        if one is None:
            continue
        yield one
        for b, e in moves[k + 1 :]:
            if b.key != a.key and (two := _moved(b, one, e)) is not None:
                yield two


def _moved(asset: Asset, at: dict[str, int], step: int) -> dict[str, int] | None:
    new = at[asset.key] + step
    if new < 0 or (new > asset.now and not asset.buy) or (new < asset.now and not asset.sell):
        return None
    return {**at, asset.key: new}


def _polish(
    case: Case, start: dict[str, int], value: Callable, until: float
) -> dict[str, int]:  # fmt: skip
    best, got, going = start, value(start), True
    while going:
        going = False
        for step in _steps(case, best):
            if time.monotonic() > until:
                return best
            if value(step) < got - 1e-9 and _good(case, step):
                best, got, going = step, value(step), True
                break
    return best


def clash(case: Case, seconds: float, *, careful: bool = False) -> list[str]:
    """A smallest set of limits that cannot be kept together: without any one of them it works."""
    kept = list(dict.fromkeys(r.label for r in case.rules))
    for label in list(kept):
        fewer = [k for k in kept if k != label]
        tried = replace(case, rules=tuple(r for r in case.rules if r.label in fewer))
        found, bound, _ = _Program(tried, careful=careful).run(seconds)
        if found is None and bound == math.inf:
            kept = fewer
    return kept


# How sure is it


@dataclass(frozen=True)
class Wobble:
    """Share of everything, in percent, over many slightly different pasts and prices."""

    low: dict[str, float] = field(default_factory=dict)
    high: dict[str, float] = field(default_factory=dict)
    runs: int = 0


def wobble(
    case: Case, goal: Goal, *, aims: Sequence[Aim] = (), weeks: np.ndarray, runs: int = 12,
    seed: int = 1, seconds: float = 2,
) -> Wobble:  # fmt: skip
    """The same question again, with prices one random past week later and weeks drawn anew."""
    rng, seen = np.random.default_rng(seed), []
    for _ in range(runs):
        moved = 1 + weeks[rng.integers(len(weeks))]
        assets = tuple(
            replace(a, price=max(Decimal(str(round(float(a.price) * m, 2))), Decimal("0.01")))
            for a, m in zip(case.assets, moved, strict=True)
        )
        other = replace(case, assets=assets)
        drawn = weeks[rng.integers(len(weeks), size=len(weeks))]
        program = _Program(other, careful=False, whole=False)
        program.aim(goal, aims, drawn)
        found, _, _ = program.run(seconds)
        if found is None:
            continue
        n = program.n
        held = [a.now + found[i] - found[n + i] for i, a in enumerate(assets)]
        seen.append([100 * q * program.price[i] / SCALE for i, q in enumerate(held)])
    if not seen:
        return Wobble()
    table = np.array(seen)
    keys = [a.key for a in case.assets]
    return Wobble(dict(zip(keys, table.min(axis=0).tolist(), strict=True)),
                  dict(zip(keys, table.max(axis=0).tolist(), strict=True)), len(seen))  # fmt: skip

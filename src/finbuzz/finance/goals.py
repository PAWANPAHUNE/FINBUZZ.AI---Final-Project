"""Money goals under many made-up futures, and the balances of PPF and EPF.

A future is a line of monthly growth. In each one the end sum rises in a straight line with the
monthly payment, so the payment that is just enough can be worked out exactly for every future. No
search and no guess: the payment for 80 of 100 futures is the 80th percentile of these.
"""

from __future__ import annotations

import calendar
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

SEED = 20261225
FUTURES = 4000


def growth(
    months: Sequence[tuple[int, float, float]], *, count: int = FUTURES, seed: int = SEED
) -> np.ndarray:  # fmt: skip
    """One row for each future, one column for each month. `months` holds stretches as (how many,
    growth a year, swing a year), as fractions. Half of all futures grow by more than the growth
    you give. The same seed gives the same futures."""
    size = sum(m[0] for m in months)
    # Each draw is used once as it is and once with the other sign, so the middle is exact.
    half = np.random.default_rng(seed).standard_normal((math.ceil(count / 2), size))
    draws = np.vstack([half, -half])[:count]
    middle = np.concatenate([np.full(n, math.log1p(g) / 12) for n, g, _ in months])
    wide = np.concatenate([np.full(n, s / math.sqrt(12)) for n, _, s in months])
    return np.exp(middle + wide * draws)


def enough(paths: np.ndarray, pays: np.ndarray, takes: np.ndarray, saved: float) -> np.ndarray:
    """For each future the size of the payment that is just enough. Endless when none is.

    `pays` says how much of one payment is made at the start of each month (1, or more with a yearly
    raise). `takes` is the money needed at the end of each month. `saved` is there today.
    """
    today = 1 / np.cumprod(paths, axis=1)
    before = np.hstack([np.ones((len(paths), 1)), today[:, :-1]])
    paid = np.cumsum(before * pays, axis=1)
    needed = np.cumsum(today * takes, axis=1) - saved
    at = np.flatnonzero(takes > 0)
    if not len(at):
        return np.zeros(len(paths))
    paid, needed = paid[:, at], needed[:, at]
    with np.errstate(divide="ignore", invalid="ignore"):
        each = np.where(needed <= 0, 0.0, np.where(paid > 0, needed / paid, np.inf))
    return each.max(axis=1)


def for_share(each: np.ndarray, share: float) -> float:
    """The smallest payment that is enough in this part of all futures."""
    ordered = np.sort(each)
    return float(ordered[max(math.ceil(share * len(ordered) - 1e-9) - 1, 0)])


def share_of(each: np.ndarray, payment: float) -> float:
    return float((each <= payment + 1e-9).mean())


def raised(months: int, step_up: float) -> np.ndarray:
    return (1 + step_up) ** (np.arange(months) // 12)


def ends(paths: np.ndarray, pays: np.ndarray, saved: float) -> np.ndarray:
    """What each future ends with. Payments at the start of each month."""
    after = np.cumprod(paths[:, ::-1], axis=1)[:, ::-1]
    return saved * after[:, 0] + (after * pays).sum(axis=1)


# Several goals from one payment


@dataclass(frozen=True)
class Worth:
    """The same futures for every goal. `paid`: a rupee put in at the start of each month, in money
    of today. `grown`: a rupee of today at the end of each month."""

    paid: np.ndarray
    grown: np.ndarray


@dataclass(frozen=True)
class Want:
    months: int
    target: float
    saved: float


@dataclass(frozen=True)
class Taken:
    """What a goal had to choose from, what it took each month, and in how many futures that is
    enough."""

    had: np.ndarray
    got: np.ndarray
    met: np.ndarray
    fits: bool

    @property
    def reached(self) -> float:
        return float(self.met.mean())


def worth_of(paths: np.ndarray) -> Worth:
    grown = np.cumprod(paths, axis=1)
    return Worth(np.hstack([np.ones((len(paths), 1)), 1 / grown[:, :-1]]), grown)


def part_of(worth: Worth, want: Want, pays: np.ndarray) -> np.ndarray:
    """For each future the part of these payments that is just enough. Endless when none is."""
    n = want.months
    needed = want.target / worth.grown[:, n - 1] - want.saved
    paid = worth.paid[:, :n] @ pays[:n]
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(needed <= 0, 0.0, np.where(paid > 0, needed / paid, np.inf))


def one_after_another(
    worth: Worth, wants: Sequence[Want], pays: np.ndarray, sure: float, slack: float = 1e-9
) -> list[Taken]:
    """Each goal takes the part of the money that it needs, or all if that is too little. After its
    last month everything is free for the next ones."""
    left, taken = pays.astype(float), []
    for want in wants:
        each = part_of(worth, want, left)
        needed = for_share(each, sure)
        got = np.zeros_like(left)
        got[: want.months] = left[: want.months] * min(needed, 1.0)
        fits = needed <= 1 + slack
        met = each <= (needed if fits else 1.0) + 1e-9
        taken.append(Taken(left, got, met, fits))
        left = left - got
    return taken


def met_from_one_pot(worth: Worth, wants: Sequence[Want], pays: np.ndarray) -> np.ndarray:
    return one_pot(worth, wants, pays)[0]


def one_pot(worth: Worth, wants: Sequence[Want], pays: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One row for each goal: the futures in which it is reached, and the money there when it is
    due. All that is put in and saved is invested in one pot, and each goal is paid out of it when
    it is due. The goals that you put first are served first: a later one is reached only where it
    takes nothing from those."""
    saved = sum(w.saved for w in wants)
    dues = sorted({w.months for w in wants})
    have = {m: saved + worth.paid[:, :m] @ pays[:m] for m in dues}
    owed = {m: np.zeros(len(worth.paid)) for m in dues}
    met = []
    for want in wants:
        cost = want.target / worth.grown[:, want.months - 1]
        later = [m for m in dues if m >= want.months]
        reached = np.logical_and.reduce([owed[m] + cost <= have[m] + 1e-6 for m in later])
        for m in later:
            owed[m] = owed[m] + cost * reached
        met.append(reached)
    # What the goals paid before it have left, with its own cost still in it.
    there = [
        have[w.months] - owed[w.months] + w.target / worth.grown[:, w.months - 1] * reached
        for w, reached in zip(wants, met, strict=True)
    ]
    money = [left * worth.grown[:, w.months - 1] for w, left in zip(wants, there, strict=True)]
    return np.array(met), np.array(money)


def together(taken: Sequence[Taken]) -> float:
    """The part of the futures in which every goal is met. Never more than that of each alone."""
    return float(np.logical_and.reduce([t.met for t in taken]).mean())


def least_for_all(worth: Worth, wants: Sequence[Want], shape: np.ndarray, sure: float) -> float:
    """The smallest payment with which each goal is reached in this part of the futures. Not all
    of them in one and the same future: that can be rarer."""
    low, high = 0.0, sum(for_share(part_of(worth, w, shape), sure) for w in wants)
    while high - low > 0.01:
        middle = (low + high) / 2
        met = met_from_one_pot(worth, wants, shape * middle)
        low, high = (low, middle) if met.mean(axis=1).min() >= sure - 1e-9 else (middle, high)
    return high


# Schemes


@dataclass(frozen=True)
class Year:
    ends: date
    paid: float
    interest: float
    balance: float


def _last(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def ppf(
    balance: float, start: date, ends_on: date, yearly: float, rate: float, *, monthly: bool,
    now: float = 0.0, earned: float = 0.0,
) -> list[Year]:  # fmt: skip
    """Interest counts for each month on the lowest balance after the 5th, and is added on 31 March.

    `start` is the first day of a month. Money goes in before the 5th from April on: all of it, or a
    twelfth each month. `now` goes in at the start and is all that this year still gets, so the
    limit of a year holds. `earned` is the interest of this year that is not added yet.
    """
    made: list[Year] = []
    year, month = start.year, start.month
    paid, interest, april = 0.0, earned, False
    while date(year, month, 1) <= ends_on:
        april = april or month == 4
        each = yearly / 12 if monthly and april else yearly if month == 4 and not monthly else 0.0
        put = each + now
        now = 0.0
        balance += put
        paid += put
        interest += balance * rate / 1200
        if month == 3 or (year, month) == (ends_on.year, ends_on.month):
            balance += interest
            made.append(Year(_last(year, month), paid, interest, balance))
            paid = interest = 0.0
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return made


@dataclass(frozen=True)
class Shares:
    """How the 12 and 12 percent of the pay are divided."""

    own: float
    fund: float
    pension: float


def epf_shares(
    pay: float, rate: float, pension_rate: float, ceiling: float, *, on_full_pay: bool,
    in_pension: bool,
) -> Shares:  # fmt: skip
    """Monthly rupees. The pension part is never worked out on more than the ceiling."""
    base = pay if on_full_pay else min(pay, ceiling)
    own = base * rate / 100
    pension = min(pay, ceiling) * pension_rate / 100 if in_pension else 0.0
    return Shares(own, own - pension, pension)


def epf(
    balance: float, start: date, months: int, pay: float, raise_by: float, rate: float,
    shares, more: float = 0.0, earned: float = 0.0,
) -> list[Year]:  # fmt: skip
    """Interest on the balance at the start of each month, added on 31 March. `shares` gives the
    division for a pay. The pay rises every April. `more` is your own extra payment a month."""
    made: list[Year] = []
    year, month = start.year, start.month
    paid, interest = 0.0, earned
    for n in range(months):
        if n and month == 4:
            pay *= 1 + raise_by
        interest += balance * rate / 1200
        part = shares(pay)
        put = part.own + part.fund + more
        balance += put
        paid += put
        if month == 3 or n == months - 1:
            balance += interest
            made.append(Year(_last(year, month), paid, interest, balance))
            paid = interest = 0.0
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return made

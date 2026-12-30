"""Mutual funds and ETFs: what the name of a plan says, what monthly payments gave, how closely a
fund follows its index, how alike two funds are, and the payments of a gold bond.

A series holds the value of one unit by day, oldest first. Percentages of a share list are percent.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

from finbuzz.finance import risk
from finbuzz.finance.returns import cagr, simple, years_between

SESSIONS = 252
LARGEST_STEP = 0.25
"""No fund moves by a quarter in a day. A unit that was split or joined does."""

# Names


@dataclass(frozen=True)
class Named:
    base: str
    """The fund without the words for its plan and option, to compare two plans."""
    plan: Literal["direct", "regular", ""]
    option: Literal["growth", "payout", ""]


_PAYS_OUT = re.compile(
    r"\bidcw\b|income distribution(?: cum capital withdrawal)?|\bdividend\b(?!\s+yield)|\bpayout\b"
    r"|\bre-?investment\b"
)
_TRADED = re.compile(r"\betf\b|bees\b|exchange[- ]traded")
_OF_FUNDS = re.compile(r"\bfofs?\b|fund of funds?")
_PLAN_WORDS = re.compile(r"\b(direct|regular|plan|option|growth|bonus|cumulative|the)\b")


def traded(name: str) -> bool:
    """An ETF is bought on the exchange and has no plan with or without a commission. A fund that
    holds ETFs is an ordinary fund and has both."""
    text = " ".join(name.lower().split())
    return bool(_TRADED.search(text)) and not _OF_FUNDS.search(text) and not re.search(
        r"\b(direct|regular)\b", text)  # fmt: skip


def read_name(name: str) -> Named:
    """AMFI writes plan and option into the name, in no fixed order."""
    text = " ".join(name.lower().split())
    # Part of a fund's own name, not its option.
    text = re.sub(r"\bgrowth fund\b", "growthfund", text)
    plan = next((p for p in ("direct", "regular") if re.search(rf"\b{p}\b", text)), "")
    option = "payout" if _PAYS_OUT.search(text) else ""
    if not option and re.search(r"\b(growth|cumulative)\b", text):
        option = "growth"
    base = _PLAN_WORDS.sub(" ", _PAYS_OUT.sub(" ", text))
    return Named(re.sub(r"[^a-z0-9]", "", base), plan, option)  # type: ignore[arg-type]


# Payments


@dataclass(frozen=True)
class Put:
    paid: float
    units: float
    worth: float
    days: tuple[date, ...]
    each: float

    def flows(self, last: date) -> list[tuple[date, float]]:
        return [*((d, -self.each) for d in self.days), (last, self.worth)]


def _pay_days(index: pd.DatetimeIndex) -> np.ndarray:
    """The same day of every month, or the next one with a value. None on the last day."""
    months = (index[-1].year - index[0].year) * 12 + index[-1].month - index[0].month
    wanted = [index[0] + pd.DateOffset(months=n) for n in range(months + 1)]
    places = index.searchsorted(pd.DatetimeIndex(wanted), side="left")
    return np.unique(places[places < len(index) - 1])


def monthly(values: pd.Series, amount: float) -> Put:
    """The same amount every month from the first day on, worth on the last day."""
    index = pd.DatetimeIndex(values.index)
    places = _pay_days(index)
    units = float((amount / values.to_numpy()[places]).sum())
    return Put(
        amount * len(places), units, units * float(values.iloc[-1]),
        tuple(index[p].date() for p in places), amount,
    )  # fmt: skip


def at_once(values: pd.Series, amount: float) -> float:
    return amount / float(values.iloc[0]) * float(values.iloc[-1])


@dataclass(frozen=True)
class Wins:
    windows: int
    share: float
    """The part of all windows in which all at once ended with more."""


def once_wins(values: pd.Series, years: int) -> Wins | None:
    """From every month on for so many years: the same money at once or month by month."""
    index = pd.DatetimeIndex(values.index)
    won = tried = 0
    for start in _pay_days(index):
        until = index[start] + pd.DateOffset(years=years)
        if until > index[-1]:
            break
        window = values.iloc[start : index.searchsorted(until, side="right")]
        if len(window) < 2:
            continue
        put = monthly(window, 1.0)
        tried += 1
        won += at_once(window, put.paid) > put.worth
    return Wins(tried, won / tried) if tried else None


def jump(values: pd.Series) -> tuple[date, float, float] | None:
    """The first day on which the value of a unit changed as no market does."""
    moved = simple(values).abs()
    odd = np.flatnonzero(moved.to_numpy() > LARGEST_STEP)
    if not len(odd):
        return None
    at = int(odd[0]) + 1
    day = pd.Timestamp(values.index[at]).date()
    return day, float(values.iloc[at - 1]), float(values.iloc[at])


# Following an index


@dataclass(frozen=True)
class Follow:
    fund: float
    index: float
    """Growth a year of each over the same days."""
    gap: float
    """Tracking difference: fund less index, a year."""
    error: float
    """Tracking error: the yearly spread of the daily differences."""
    days: int
    first: date
    last: date


def follow(fund: pd.Series, index: pd.Series, *, least: int = 200) -> Follow:
    """Only days on which both have a value."""
    both = pd.concat([fund, index], axis=1, join="inner").dropna()
    if len(both) < least:
        raise ValueError(f"only {len(both)} days have both values; {least} are needed")
    first, last = (pd.Timestamp(d).date() for d in (both.index[0], both.index[-1]))
    years = years_between(first, last)
    grown = [cagr(float(both.iloc[0, n]), float(both.iloc[-1, n]), years) for n in (0, 1)]
    apart = simple(both.iloc[:, 0]) - simple(both.iloc[:, 1])
    return Follow(
        grown[0], grown[1], grown[0] - grown[1], risk.volatility(apart, SESSIONS), len(both),
        first, last,
    )  # fmt: skip


# Two funds


def overlap(
    one: Mapping[str, float], other: Mapping[str, float]
) -> tuple[float, list[tuple[str, float, float, float]]]:
    """Percent of the money that both hold in the same shares, and each of them."""
    rows = [(s, one[s], other[s], min(one[s], other[s])) for s in one.keys() & other.keys()]
    return sum(r[3] for r in rows), sorted(rows, key=lambda r: (-r[3], r[0]))


# Gold bonds


def bond_flows(
    bought: date, ends: date, issued_at: float, paid: float, gold_then: float, interest: float
) -> list[tuple[date, float]]:
    """For one gram: the price paid, half-yearly interest on the issue price, and at the end the
    price of gold on that day. `interest` is percent a year."""
    half = issued_at * interest / 200
    days, n = [], 1
    while (day := (pd.Timestamp(ends) - pd.DateOffset(months=6 * n)).date()) > bought:
        days.append(day)
        n += 1
    return [(bought, -paid), *((d, half) for d in reversed(days)), (ends, gold_then + half)]

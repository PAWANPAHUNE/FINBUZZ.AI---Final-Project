"""The prices, members and splits that a test runs on, as plain arrays. `universe.load` fills them.

Prices stand in two forms. `open high low close volume` are corrected for splits and bonuses: rules
read these. A demerger or a rights issue changed old prices too, but no volume. `price` is the real
close, and `bar` gives the real prices of a day: money uses these.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cached_property
from typing import NamedTuple

import numpy as np

from finbuzz.data.contracts import BESIDE, Action
from finbuzz.data.panel import Panel
from finbuzz.quant.engine import Rules
from finbuzz.quant.fills import DayBar

CORRECTED = ("open", "high", "low", "close", "volume")
SAME = 1e-9
"""Two corrections closer than this part of themselves are one: the rest is rounding."""
WHOLE = 3
"""Digits of a volume. Corrected for a later split and back, 108900 is 108899.99999999999, and 1% of
that would be one share less: a split of next year would change an order of today."""


@dataclass(frozen=True)
class Prices:
    """Each array has one row for a day and one column for a share, nan where it did not trade."""

    days: tuple[date, ...]
    """Trading days, oldest first, also those before the test that rules look back on."""
    symbols: tuple[str, ...]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    price: np.ndarray
    """The real close of the day. All others are corrected."""
    members: np.ndarray
    """Who could be bought on the evening of each day."""
    actions: Mapping[str, Sequence[Action]]
    """Splits stand on the day on which these prices show them."""
    panel: Panel
    left_out: Mapping[str, str]
    """Shares that are not in the arrays, and why."""
    index_close: np.ndarray
    rules: Rules
    first: int = 0
    """The row of the first day of the test."""
    roster: Mapping[date, frozenset[str]] = field(default_factory=dict)
    """The members from each day until the next one that is named, as they were asked for."""
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        size = (len(self.days), len(self.symbols))
        for name in (*CORRECTED, "price", "members"):
            if getattr(self, name).shape != size:
                raise ValueError(f"{name} has the shape {getattr(self, name).shape}, not {size}")
        if self.index_close.shape != size[:1]:
            raise ValueError("the index needs one close for each day")

    def between(self, start: date | None, end: date | None) -> tuple[int, int]:
        """The rows of the first and the last trading day of a period."""
        begin, stop = start or self.days[self.first], end or self.days[-1]
        inside = [n for n in range(self.first, len(self.days)) if begin <= self.days[n] <= stop]
        if not inside or begin < self.days[self.first]:
            raise ValueError("these prices do not cover that period")
        return inside[0], inside[-1]

    @cached_property
    def column(self) -> dict[str, int]:
        return {s: n for n, s in enumerate(self.symbols)}

    @cached_property
    def _before(self) -> np.ndarray:
        """For each cell the row of the share's trading day before it, -1 when there is none."""
        rows = np.arange(len(self.days), dtype=np.int32)[:, None]
        newest = np.maximum.accumulate(np.where(np.isfinite(self.close), rows, -1), axis=0)
        return np.vstack([np.full((1, len(self.symbols)), -1, dtype=newest.dtype), newest[:-1]])

    def bar(self, n: int, symbol: str) -> DayBar | None:
        """The real prices of one day. None on a day without a price, and on the very first one."""
        at = self.column[symbol]
        before = self._before[n, at]
        close = float(self.close[n, at])
        if before < 0 or not np.isfinite(close):
            return None
        price = float(self.price[n, at])
        real = price / close
        return DayBar(
            day=self.days[n], open=float(self.open[n, at]) * real,
            high=float(self.high[n, at]) * real, low=float(self.low[n, at]) * real, close=price,
            volume=round(float(self.volume[n, at]) / real * float(self._beside[n, at]), WHOLE),
            last_close=float(self.close[before, at]) * real,
        )  # fmt: skip

    @cached_property
    def _beside(self) -> np.ndarray:
        """What demergers and rights issues after each day took from the price."""
        made = np.ones((len(self.days), len(self.symbols)))
        for at, symbol in enumerate(self.symbols):
            for action in self.actions.get(symbol, ()):
                if action.kind in BESIDE:
                    made[self._ordinals < action.ex_day.toordinal(), at] *= action.value
        return made

    @cached_property
    def _ex(self) -> dict[int, dict[str, list[Action]]]:
        """An ex-day on which the market was closed counts on the next trading day."""
        found: dict[int, dict[str, list[Action]]] = {}
        for symbol in self.symbols:
            for action in self.actions.get(symbol, ()):
                n = int(np.searchsorted(self._ordinals, action.ex_day.toordinal()))
                if n < len(self.days):
                    found.setdefault(n, {}).setdefault(symbol, []).append(action)
        return found

    @cached_property
    def _ordinals(self) -> np.ndarray:
        return np.array([d.toordinal() for d in self.days])

    def on(self, n: int) -> dict[str, list[Action]]:
        return self._ex.get(n, {})

    def view(self, n: int, held: Collection[str] = ()) -> Evening:
        """What was known after the close of day `n`, of its members and of the shares held."""
        wanted = self.members[n].copy()
        for symbol in held:
            wanted[self.column[symbol]] = True
        return Evening(self, n, np.flatnonzero(wanted))

    def cut(self, n: int) -> Prices:
        """The same prices as somebody had them on day `n`: nothing later, and old prices corrected
        only for the splits up to that day."""
        kept = slice(0, n + 1)
        close, price = self.close[kept], self.price[kept]
        newest = np.where(np.isfinite(close), np.arange(n + 1)[:, None], -1).max(axis=0)
        columns = np.arange(len(self.symbols))
        real = np.where(newest < 0, 1.0, price[newest, columns] / close[newest, columns])
        arrays = {name: getattr(self, name)[kept] * real for name in CORRECTED[:4]}
        today = self.days[n]
        return replace(
            self, days=self.days[: n + 1], **arrays,
            volume=self.volume[kept] / real * self._beside[n],
            price=price.copy(), members=self.members[kept].copy(),
            index_close=self.index_close[kept].copy(),
            actions={s: [a for a in held if a.ex_day <= today] for s, held in self.actions.items()},
            roster={d: m for d, m in self.roster.items() if d <= today},
        )  # fmt: skip


class Evening:
    """A formula.View of Prices. It is cut off at its day, so nothing later can be reached."""

    def __init__(self, prices: Prices, n: int, columns: np.ndarray) -> None:
        self._prices, self._rows, self._columns = prices, n + 1, columns
        self._held: dict[str, np.ndarray] = {}
        self.day = prices.days[n]
        self.days = prices.days[: n + 1]
        self.symbols = [prices.symbols[c] for c in columns]
        self.members = prices.members[n, columns]

    def series(self, name: str) -> np.ndarray:
        if name not in self._held:
            whole = getattr(self._prices, name)[: self._rows]
            held = whole if name == "index_close" else whole[:, self._columns]
            if name == "volume":
                # The turnover of today is the real one, also when a demerger is still to come.
                held = held * self._prices._beside[self._rows - 1, self._columns]
            self._held[name] = held
        return self._held[name]


def splits(prices: Prices, symbol: str) -> dict[date, float]:
    """The days on which the correction of the prices changes, and the shares after for one before.
    Read from the prices themselves."""
    at = prices.column[symbol]
    rows = np.flatnonzero(np.isfinite(prices.close[:, at]))
    return steps([prices.days[n] for n in rows], prices.price[rows, at] / prices.close[rows, at])


def steps(days: Sequence[date], real: np.ndarray) -> dict[date, float]:
    """`real`: the real price divided by the corrected one, for each day."""
    by = real[:-1] / real[1:]
    return {days[n + 1]: float(by[n]) for n in np.flatnonzero(np.abs(by - 1) > SAME)}


# For the gate


class Row(NamedTuple):
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: float


class Rows(Sequence):
    """The days of one share, each made when it is looked at. A million objects need no memory."""

    def __init__(self, days: Sequence[date], cells: np.ndarray) -> None:
        self._at = np.flatnonzero(np.isfinite(cells).any(axis=1))
        self._days, self._cells = days, cells

    def __len__(self) -> int:
        return len(self._at)

    def __getitem__(self, n):
        at = self._at[n]
        return Row(self._days[at], *map(float, self._cells[at]))

    def __iter__(self) -> Iterator[Row]:
        for at in self._at:
            yield Row(self._days[at], *map(float, self._cells[at]))


class Table(Mapping):
    """The corrected prices of all shares, in the form that `panel.check` reads."""

    def __init__(self, days: Sequence[date], cells: Mapping[str, np.ndarray]) -> None:
        self._days, self._cells = days, cells

    def __getitem__(self, symbol: str) -> Rows:
        return Rows(self._days, self._cells[symbol])

    def __iter__(self) -> Iterator[str]:
        return iter(self._cells)

    def __len__(self) -> int:
        return len(self._cells)

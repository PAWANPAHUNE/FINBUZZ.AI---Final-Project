"""A second, small backtester, to check the first one to the rupee.

A reviewer wrote it from the docstring of `quant.engine` alone; the builder of the engine only
tidied it. It walks over plain lists, one share after the other, and has nothing in common with the
engine but `fills.fill` and the charges. When the two differ, one of them does not do what the
docstring says.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from decimal import Decimal as D
from fractions import Fraction

from finbuzz.quant.fills import DayBar, Order, fill
from finbuzz.quant.spec import Strategy

PAISA = D("0.01")
Own = list[tuple[float, ...]]
"""The days of one share up to now, open high low close volume, in the shares of today."""


def up(price: D) -> D:
    return price.quantize(PAISA, ROUND_CEILING)


def down(price: D) -> D:
    return price.quantize(PAISA, ROUND_FLOOR)


def of(value: float) -> D:
    return D(str(value))


def most_that(fits: Callable[[int], bool], most: int) -> int:
    """The largest number up to `most` that fits, 0 when none does."""
    return bisect_left(range(1, most + 1), True, key=lambda n: not fits(n))


def below(a: float, b: float) -> bool:
    """As the rules compare: a difference in the last digits of a computer is none."""
    return b - a > 1e-10 * max(abs(a), abs(b))


def average(own: Own, days: int) -> float | None:
    return sum(r[3] for r in own[-days:]) / days if len(own) >= days else None


def change(own: Own, days: int) -> float | None:
    return 100 * (own[-1][3] / own[-1 - days][3] - 1) if len(own) > days else None


def usual_range(own: Own, days: int = 14) -> float | None:
    """Wilder's average, from so many days before that the first one counts less than 1%."""
    ranges = [max(b[1] - b[2], abs(b[1] - a[3]), abs(b[2] - a[3]))
              for a, b in zip(own, own[1:], strict=False)]  # fmt: skip
    more = math.ceil(math.log(0.01) / math.log(1 - 1 / days))
    if len(ranges) < days + more:
        return None
    ranges = ranges[-days - more :]
    made = sum(ranges[:days]) / days
    for value in ranges[days:]:
        made += (value - made) / days
    return made


def volatility(own: Own, days: int = 20) -> float | None:
    if len(own) <= days:
        return None
    moves = [b[3] / a[3] - 1 for a, b in zip(own[-days - 1 :], own[-days:], strict=False)]
    mean = sum(moves) / days
    return math.sqrt(sum((m - mean) ** 2 for m in moves) / (days - 1) * 252)


@dataclass
class Held:
    shares: int
    paid: D
    since: int
    spread: D | None
    """The usual range on the evening of the signal, in the shares of today."""
    top: D
    """The highest close since, or what was paid when that is more, in the shares of today."""


@dataclass
class Peer:
    strategy: Strategy
    rows: Mapping[str, Sequence[tuple | None]]
    days: Sequence[date]
    bill: Callable
    cash: D
    enter: Callable[[Own], bool]
    when: Callable[[Own], bool] = lambda own: False
    rank: Callable[[Own], float | None] = lambda own: None
    first: int = 0
    splits: Mapping[str, Mapping[int, float]] = field(default_factory=dict)
    dividends: Mapping[str, Mapping[int, float]] = field(default_factory=dict)
    members: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    good: Callable[[int], bool] = lambda n: True
    """Whether the index allows purchases on this evening."""
    bad: Callable[[int], bool] = lambda n: False
    """Whether the index sells everything on this evening."""

    def __post_init__(self) -> None:
        self.held: dict[str, Held] = {}
        self.fills: list[tuple] = []
        self.values: list[D] = []

    def run(self) -> Peer:
        self.values.append(self.value(self.first))
        for n in range(self.first, len(self.days) - 1):
            self.work(n + 1, self.sales(n), self.purchases(n))
            for symbol, held in self.held.items():
                if self.rows[symbol][n + 1]:
                    held.top = max(held.top, of(self.rows[symbol][n + 1][3]))
            self.values.append(self.value(n + 1))
        return self

    # Prices

    def factor(self, symbol: str, day: int, later: int) -> D:
        """The shares of the later day for one share of the first."""
        made = D(1)
        for ex, by in self.splits.get(symbol, {}).items():
            made *= of(by) if day < ex <= later else 1
        return made

    def own(self, symbol: str, n: int) -> Own:
        known = self.rows[symbol][: n + 1]
        if symbol not in self.splits:
            return [row for row in known if row is not None]
        made = []
        for day, row in enumerate(known):
            if row is not None:
                by = float(self.factor(symbol, day, n))
                made.append((*(price / by for price in row[:4]), row[4] * by))
        return made

    def last(self, symbol: str, n: int) -> D:
        day = max(d for d in range(n + 1) if self.rows[symbol][d] is not None)
        return of(self.rows[symbol][day][3]) / self.factor(symbol, day, n)

    def bar(self, symbol: str, n: int) -> DayBar | None:
        if (row := self.rows[symbol][n]) is None or not any(self.rows[symbol][:n]):
            return None
        before = self.last(symbol, n - 1) / self.factor(symbol, n - 1, n)
        return DayBar(self.days[n], *(of(v) for v in row), last_close=before)

    def value(self, n: int) -> D:
        return self.cash + sum((h.shares * self.last(s, n) for s, h in self.held.items()), D(0))

    # The evening

    @property
    def in_ranges(self) -> bool:
        return bool(self.strategy.exit.stop_atr or self.strategy.exit.trail_atr)

    def order(self, n: int, symbol: str, side: str, shares: int, **more: D) -> Order:
        kind = "stop" if "stop" in more else "limit" if "limit" in more else "market"
        day = self.days[n + 1]
        return Order("", symbol, side, shares, kind, more.get("limit"), more.get("stop"), day, day)

    def stop(self, paid: D, spread: D | None, top: D) -> D:
        rule = self.strategy.exit
        levels = [paid * (1 - of(rule.stop_percent) / 100)] if rule.stop_percent else []
        levels += [paid - of(rule.stop_atr) * spread] if rule.stop_atr and spread else []
        levels += [top * (100 - of(rule.trail_percent)) / 100] if rule.trail_percent else []
        levels += [top - of(rule.trail_atr) * spread] if rule.trail_atr and spread else []
        return down(max(levels, default=D(0)))

    def sales(self, n: int) -> list[Order]:
        made, rule = [], self.strategy.exit
        for symbol, held in sorted(self.held.items()):
            age = n + 1 - held.since
            due = (rule.after_days and age >= rule.after_days) or self.bad(n)
            old = not rule.at_least_days or age >= rule.at_least_days
            if self.rows[symbol][n] and old and (due or self.when(self.own(symbol, n))):
                made.append(self.order(n, symbol, "sell", held.shares))
                continue
            if (stop := self.stop(held.paid, held.spread, held.top)) > 0:
                made.append(self.order(n, symbol, "sell", held.shares, stop=stop))
            if rule.target_percent and old:
                target = up(held.paid * (1 + of(rule.target_percent) / 100))
                made.append(self.order(n, symbol, "sell", held.shares, limit=target))
        return made

    def chooses(self, n: int) -> bool:
        day, before, each = self.days[n], self.days[n - 1], self.strategy.rebalance
        if each == "week" and n:
            return day.isocalendar()[:2] != before.isocalendar()[:2]
        return each != "month" or not n or day.month != before.month

    def purchases(self, n: int) -> list[tuple[Order, D | None]]:
        if not self.chooses(n) or not self.good(n):
            return []
        wanted = []
        for symbol, rows in self.rows.items():
            since, until = self.members.get(symbol, (0, len(rows)))
            if symbol in self.held or rows[n] is None or not since <= n <= until:
                continue
            own = self.own(symbol, n)
            spread = usual_range(own)
            if self.enter(own) and (spread is not None or not self.in_ranges):
                place = self.rank(own)
                wanted.append((place is None, -(place or 0), symbol, own, spread and of(spread)))
        made, money, value = [], self.cash, self.value(n)
        for *_, symbol, own, spread in sorted(wanted, key=lambda w: w[:3]):
            if len(self.held) + len(made) == self.strategy.limits.positions:
                break
            slip = 1 + of(self.strategy.costs.slippage_bps) / 10_000
            price = up(of(self.rows[symbol][n][3]) * slip)
            leave = down(self.stop(price, spread, price) * (2 - slip))
            shares = self.size(price, leave, own, value, money, self.days[n + 1])
            if shares:
                money -= shares * price + self.bill("buy", price, shares, self.days[n + 1]).total
                made.append((self.order(n, symbol, "buy", shares), spread))
        return made

    def size(self, price: D, leave: D, own: Own, value: D, money: D, day: date) -> int:
        size, most = self.strategy.size, of(self.strategy.limits.most_in_one_percent)
        shares = int(value * most / 100 / price)
        if size.weight_percent:
            shares = min(shares, int(value * of(size.weight_percent) / 100 / price))
        elif size.amount:
            shares = min(shares, int(of(size.amount) / price))
        elif size.volatility_target_percent:
            weight = of(size.volatility_target_percent) / of(volatility(own))
            shares = min(shares, int(value * weight / 100 / price))
        else:
            risk = value * of(size.risk_percent) / 100

            def lost(n: int) -> D:
                bought = self.bill("buy", price, n, day).total
                return n * (price - leave) + bought + self.bill("sell", leave, n, day).total

            shares = most_that(lambda n: lost(n) <= risk, shares)
        return self.paid_by(money, price, shares, day)

    def paid_by(self, money: D, price: D, shares: int, day: date) -> int:
        return most_that(
            lambda n: n * price + self.bill("buy", price, n, day).total <= money, shares
        )

    # The day

    def work(self, n: int, sales: list[Order], purchases: list[tuple[Order, D | None]]) -> None:
        split = {s for s, on in self.splits.items() if n in on}
        for symbol, held in self.held.items():
            self.cash += self.cents(held.shares * of(self.dividends.get(symbol, {}).get(n, 0)))
        for symbol in split & self.held.keys():
            self.divide(symbol, n)
        bars = {o.symbol: self.bar(o.symbol, n) for o in [*sales, *(o for o, _ in purchases)]}
        done, paid_tomorrow = set(split), D(0)
        for order in sorted(sales, key=lambda o: (o.symbol, self.moment(o, bars[o.symbol]))):
            if order.symbol in done:
                continue
            found = self.ask(order, bars[order.symbol])
            if found.quantity:
                done.add(order.symbol)
                paid_tomorrow += self.write(n, order, found.quantity, found.price)
        for order, spread in purchases:
            if order.symbol in split:
                continue
            found = self.ask(order, bars[order.symbol])
            shares = found.quantity and self.paid_by(self.cash, found.price, found.quantity,
                                                     self.days[n])  # fmt: skip
            if shares:
                self.cash += self.write(n, order, shares, found.price)
                self.held[order.symbol] = Held(shares, found.price, n, spread, found.price)
        self.cash += paid_tomorrow

    @staticmethod
    def cents(money: D) -> D:
        return money.quantize(PAISA, ROUND_HALF_UP)

    @staticmethod
    def moment(order: Order, bar: DayBar | None) -> int:
        """At the opening, then a stop, then a target."""
        if order.kind == "limit":
            return 0 if bar and bar.open >= order.limit else 2
        return 1 if order.kind == "stop" and bar and bar.open > order.stop else 0

    def divide(self, symbol: str, n: int) -> None:
        held, by = self.held[symbol], of(self.splits[symbol][n])
        # 345 shares at 4 for 3 are 460. Times 1.3333333333333333 they would be 459.
        exactly = Fraction(self.splits[symbol][n]).limit_denominator(100)
        shares = held.shares * exactly
        money = (shares - int(shares)) * Fraction(self.last(symbol, n - 1)) / exactly
        self.cash += D(math.floor(money * 100 + Fraction(1, 2))) / 100
        held.shares, held.paid = int(shares), held.paid / by
        held.spread, held.top = held.spread and held.spread / by, held.top / by

    def ask(self, order: Order, bar: DayBar | None):
        costs = self.strategy.costs
        return fill(order, bar, bands=(2, 5, 10, 20), step="0.05", slippage_bps=costs.slippage_bps,
                    most_of_volume_percent=costs.most_of_volume_percent)  # fmt: skip

    def write(self, n: int, order: Order, shares: int, price: D) -> D:
        """The money that comes, or goes when it is below zero."""
        charges = self.bill(order.side, price, shares, self.days[n]).total
        self.fills.append((self.days[n], order.symbol, order.side, shares, price, charges))
        if order.side == "buy":
            return -shares * price - charges
        self.held[order.symbol].shares -= shares
        if not self.held[order.symbol].shares:
            del self.held[order.symbol]
        return shares * price - charges

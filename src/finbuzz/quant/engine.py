"""Tests a strategy day by day, as somebody would follow it who looks once, after each close.

The test and the practice account share two functions, and the loop of `run` is only these two:

`decide`, in the evening, with nothing later than that evening:
1. A share that is held and traded today is sold at the next opening when `exit.when` is true, when
   `exit.when_market` is true of the index, or when the next trading day is the `after_days`-th
   after the purchase. None of them before the `at_least_days`-th.
2. For every other share that is held a stop and a target are put in for the next day. A purchase
   of today gets its first ones tonight, so they never count on the day of the purchase itself.
   The stop is so far below the price that was paid, down to the paisa; `stop_atr` counts in the
   average range on the day of the signal. `trail_percent` and `trail_atr` count from the highest
   close from the day of the purchase to today, or from the price that was paid when that is
   higher, so this stop never falls. The highest price during a day does not move it. Of several
   stops the highest counts. The target is so far above the price that was paid, up to the paisa;
   before the `at_least_days`-th day none is put in, while a stop always is.
3. On the days that `rebalance` names, the members for which `enter` is true and that are not held
   are gone through by `rank_by`, unknown ones last, equal ones by the alphabet, until every free
   place is taken. A place is free when its share is sold, not when it is about to be.
   With `stop_atr` or `trail_atr` a share is only bought when its average range is known. Nothing
   is bought when `only_when` is not true of the index tonight, or not known.
4. How many shares: worked out with today's close, worse by the slippage and up to the paisa, from
   the value of the account at today's closes. `risk_percent` is what the first stop would cost,
   with slippage below it and the charges of both orders. `amount` is a sum that stays the same.
   Never worth more than `most_in_one_percent` and never more than the money that can be used
   tomorrow, charges included. A share too dear for the size or for what is left is passed over.

`work_day`, on the next trading day:
1. Dividends, for the shares held the evening before, then splits and bonuses. A part of a share
   is paid out at the last close. This money can buy on the same day. Orders for a share that is
   split on this day lapse; new ones come in the evening. What a holder gets beside the share, in
   a demerger or a rights issue, is booked as money: the last close less what is left of it. A
   share that is not traded any more is sold at its last price, with the charges of a sale.
2. Sales. What happens at the opening comes first, then a stop, then a target: when a day reached
   both and nobody knows which came first, the stop counts. One of them fills on a day, not both.
3. Purchases in the order in which they were decided. When the opening is dearer than planned and
   the money does not reach, fewer shares are bought. Never with borrowed money.
4. What was not filled lapses. Every price comes from `fills.fill`.

The test begins in the morning of its first day with cash only. The first decision is made that
evening. On its last day nothing is sold: what is held counts at the last close.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, NamedTuple

import numpy as np
import pandas as pd

from finbuzz.data.contracts import BESIDE, Action
from finbuzz.finance import risk, sizing
from finbuzz.finance.charges import Bill
from finbuzz.finance.money import PAISA, exact, percent_of, to_tick
from finbuzz.finance.trades import Trade
from finbuzz.quant import formula
from finbuzz.quant.book import NOTHING, Book, Position
from finbuzz.quant.fills import BASIS_POINT, TINY, DayBar, Order, fill
from finbuzz.quant.formula import View
from finbuzz.quant.spec import STOP_RANGE, VOLATILITY_DAYS, Strategy, decides_on
from finbuzz.services.risk.common import SESSIONS

if TYPE_CHECKING:
    from finbuzz.quant.prices import Prices

SHARES_CHANGE = ("split", "bonus")
ENDED = "ended"
"""The rule of a sale that nobody ordered: the share is not traded any more."""
SILENT_DAYS = 10
"""A held share without a price for longer than this is named."""
DIGITS = 9
"""Places by rank_by are compared to so many digits. The rest is the rounding of a computer."""
Charge = Callable[[str, Decimal, int, date], Bill]
"""The charges of one order: side, price, shares, day."""


@dataclass(frozen=True)
class Rules:
    """What the market itself lays down."""

    bands: tuple[float, ...]
    """Percent from the last close at which trading in a share locks. Empty: there are none."""
    step: Callable[[Decimal, date], Decimal]
    """The smallest move of a price, for a share of this price on this day."""
    paid_on: Callable[[date], date]
    """The first day on which the money of a sale on this day can buy again."""
    notes: dict[str, None] = field(default_factory=dict)
    """What must be said about the rules that were used. It grows while they are."""


class Signal(NamedTuple):
    day: date
    symbol: str
    rule: str
    """enter, exit.when, exit.when_market or exit.after_days"""


class Passed(NamedTuple):
    """A share that `enter` chose and that got no order."""

    day: date
    symbol: str
    why: str
    """market, no_place, too_dear, no_money, no_stop or no_move"""


class Choice(NamedTuple):
    orders: list[Order]
    signals: list[Signal]
    passed: list[Passed]


class Filling(NamedTuple):
    order: Order
    day: date
    quantity: int
    price: Decimal
    bill: Bill


class Refused(NamedTuple):
    order: Order
    quantity: int
    """The shares that were not filled."""
    why: str
    """One of fills.Why, or no_money, not_held, split, ended."""


@dataclass
class DayDone:
    day: date
    value: Decimal
    fills: list[Filling] = field(default_factory=list)
    refused: list[Refused] = field(default_factory=list)
    received: Decimal = NOTHING
    """Dividends, parts of a share that a split paid out, and what came beside a share."""


@dataclass
class Tested:
    """What the rules did. All lists are in the order in which it happened."""

    days: list[date]
    opening: Decimal
    value: list[Decimal]
    """Of the whole account at the close of each day."""
    cash: Decimal
    fills: list[Filling]
    orders: list[Order]
    refused: list[Refused]
    trades: list[Trade]
    signals: list[Signal]
    passed: list[Passed]
    held: list[Position]
    """Still there on the last day."""
    received: Decimal
    notes: list[str]

    @property
    def returns(self) -> pd.Series:
        """The change of the account from each day to the next, as a fraction."""
        value = pd.Series([float(v) for v in self.value], index=pd.DatetimeIndex(self.days))
        return value.pct_change().iloc[1:]

    @property
    def costs(self) -> Decimal:
        return sum((f.bill.total for f in self.fills), NOTHING)


def rule_of(order: Order) -> str:
    """Why an order of `decide` was made: enter, when, when_market, after_days, stop or target."""
    return order.key.rpartition(":")[2]


def answer(strategy: Strategy, text: str, view: View) -> np.ndarray:
    """One rule of the strategy on one evening, for each share of the view."""
    rule = formula.parse(text, {*strategy.params, *strategy.signals})
    return formula.evaluate(rule, view, strategy.params, strategy.signals)


class IndexView:
    """The index of a view as if it were one share, of which only the closes are known."""

    def __init__(self, view: View) -> None:
        self.day, self.days, self.symbols = view.day, view.days, ["the index"]
        self.members = np.ones(1, dtype=bool)
        self._closes = np.asarray(view.series("index_close"), dtype=float)
        self._closes = self._closes.reshape(len(self.days), -1)[:, :1]

    def series(self, name: str) -> np.ndarray:
        if name not in ("close", "price"):
            raise ValueError(f"{name} of an index is not known")
        return self._closes


def of_market(strategy: Strategy, text: str, view: View) -> bool:
    """One rule on the index alone. No when it cannot be known."""
    return bool(answer(strategy, text, IndexView(view))[0])


# The evening


def decide(
    strategy: Strategy, view: View, book: Book, day: date, bill: Charge
) -> list[Order]:  # fmt: skip
    """The orders for `day`, the next trading day, from what is known after the close of
    `view.day`. The view must hold every share of the book and enough days (`formula.short_of`)."""
    return choose(strategy, view, book, day, bill).orders


def choose(strategy: Strategy, view: View, book: Book, day: date, bill: Charge) -> Choice:
    """The same, with the signals behind the orders and the shares that got none."""
    if day <= view.day:
        raise ValueError("orders are for the next trading day, never for a day that is known")
    if strange := sorted(book.held.keys() - set(view.symbols)):
        raise ValueError(f"the view has no prices of {', '.join(strange)}, which are held")
    evening = _Evening(strategy, view, book, day, bill)
    return Choice([*evening.exits(), *evening.entries()], evening.signals, evening.passed)


class _Evening:
    def __init__(self, strategy: Strategy, view: View, book: Book, day: date, bill: Charge) -> None:
        self._strategy, self._view, self._book = strategy, view, book
        self._day, self._bill = day, bill
        self._at = {s: n for n, s in enumerate(view.symbols)}
        self._ranges = np.empty(0)
        self.signals: list[Signal] = []
        self.passed: list[Passed] = []

    def _answer(self, text: str, view: View | None = None) -> np.ndarray:
        return answer(self._strategy, text, view or self._view)

    def _signal(self, symbol: str, rule: str) -> None:
        self.signals.append(Signal(self._view.day, symbol, rule))

    def _order(self, symbol: str, side: str, rule: str, quantity: int, **more: Decimal) -> Order:
        kind = "stop" if "stop" in more else "limit" if "limit" in more else "market"
        return Order(
            key=f"{self._view.day}:{symbol}:{side}:{rule}", symbol=symbol, side=side,
            quantity=quantity, kind=kind, limit=more.get("limit"), stop=more.get("stop"),
            first_day=self._day, last_day=self._day,
        )  # fmt: skip

    # Sales

    def exits(self) -> list[Order]:
        rules, made = self._strategy.exit, []
        if not self._book.held:
            return made
        leaves = self._answer(rules.when) if rules.when else np.zeros(len(self._at), dtype=bool)
        falls = rules.when_market is not None and self._of_market(rules.when_market)
        traded = np.isfinite(self._view.series("close")[-1])
        for symbol, held in sorted(self._book.held.items()):
            at, since = self._at[symbol], self._view.days
            days = len(since) - bisect_left(since, held.opened)  # From the purchase to tomorrow.
            may = days >= (rules.at_least_days or 0)
            due = rules.after_days is not None and days >= rules.after_days
            rule = "when" if leaves[at] else "when_market" if falls else "after_days" if due else ""
            if rule and may and traded[at]:
                self._signal(symbol, f"exit.{rule}")
                made.append(self._order(symbol, "sell", rule, held.quantity))
            else:
                made += self._guards(held, may)
        return made

    def _of_market(self, text: str) -> bool:
        return of_market(self._strategy, text, self._view)

    def _guards(self, held: Position, may: bool) -> list[Order]:
        made, percent = [], self._strategy.exit.target_percent
        if stop := self._stop(held):
            made.append(self._order(held.symbol, "sell", "stop", held.quantity, stop=stop))
        if percent and may:
            target = _up(held.price * (1 + exact(percent) / 100))
            made.append(self._order(held.symbol, "sell", "target", held.quantity, limit=target))
        return made

    def _stop(self, held: Position) -> Decimal | None:
        if self._strategy.exit.ranges and held.range is None:
            before = bisect_left(self._view.days, held.opened) - 1
            earlier = _Earlier(self._view, before, self._at[held.symbol])
            close = self._view.series("close")[:, self._at[held.symbol]]
            real = float(held.last) / close[np.isfinite(close)][-1]
            held.range = float(self._answer(STOP_RANGE, earlier)[0]) * real
        return self._below(held.price, held.high, held.range)

    def _below(self, price: Decimal, high: Decimal, spread: float | None) -> Decimal | None:
        """The highest of the stops for a share bought at `price` whose highest close is `high`.
        `spread` is the average range in the money of today, as the prices are. None when no price
        is so low."""
        held, levels = self._strategy.exit, []
        for top, percent, ranges in ((price, held.stop_percent, held.stop_atr),
                                     (high, held.trail_percent, held.trail_atr)):  # fmt: skip
            if percent:
                levels.append(top * (1 - exact(percent) / 100))
            if ranges and spread is not None:
                levels.append(top - exact(round(ranges * spread, 6)))
        stop = _down(max(levels)) if levels else NOTHING
        return stop if stop > 0 else None

    # Purchases

    def entries(self) -> list[Order]:
        days, held = self._view.days, self._strategy
        if not decides_on(held.rebalance, self._view.day, days[-2] if len(days) > 1 else None):
            return []
        free = held.limits.positions - len(self._book.held)
        value, money = self._book.value(), self._book.usable(self._day)
        is_open, made = held.only_when is None or self._of_market(held.only_when), []
        for symbol in self._wanted():
            self._signal(symbol, "enter")
            shares, cost, why = 0, NOTHING, "no_place" if is_open else "market"
            if is_open and free > 0:
                shares, cost, why = self._size(symbol, value, money)
            if shares == 0:
                self.passed.append(Passed(self._view.day, symbol, why))
                continue
            made.append(self._order(symbol, "buy", "enter", shares))
            free, money = free - 1, money - cost
        return made

    def _wanted(self) -> list[str]:
        chosen = self._answer(self._strategy.enter) & np.asarray(self._view.members, dtype=bool)
        if self._strategy.exit.ranges:
            self._ranges = self._answer(STOP_RANGE)
            chosen &= np.isfinite(self._ranges)
        names = [self._view.symbols[n] for n in np.flatnonzero(chosen)]
        names = sorted(n for n in names if n not in self._book.held)
        if not names or self._strategy.rank_by is None:
            return names
        rank = self._answer(self._strategy.rank_by)

        def place(symbol: str) -> tuple[bool, float]:
            found = float(rank[self._at[symbol]])
            return np.isnan(found), 0.0 if np.isnan(found) else -float(f"{found:.{DIGITS}e}")

        return sorted(names, key=place)

    def _size(self, symbol: str, value: Decimal, money: Decimal) -> tuple[int, Decimal, str]:
        """Shares, what they will cost with charges, and why there are none."""
        at, held = self._at[symbol], self._strategy
        close = exact(float(self._view.series("price")[-1, at]))
        slip = 1 + exact(held.costs.slippage_bps) * BASIS_POINT
        price = _up(close * slip)

        def cost(shares: int) -> Decimal:
            return self._bill("buy", price, shares, self._day).total

        if held.size.risk_percent:
            real = float(close) / float(self._view.series("close")[-1, at])
            spread = float(self._ranges[at]) * real if held.exit.ranges else None
            stop = self._below(price, price, spread)
            leave = _down(stop * (2 - slip)) if stop else NOTHING
            if leave <= 0:
                return 0, NOTHING, "no_stop"
            shares = sizing.within(
                percent_of(held.size.risk_percent, value), price - leave,
                cost=lambda n: cost(n) + self._bill("sell", leave, n, self._day).total,
            )  # fmt: skip
        elif held.size.amount:
            shares = sizing.within(exact(held.size.amount), price)
        else:
            weight = held.size.weight_percent or self._calm_weight(at)
            if weight is None:
                return 0, NOTHING, "no_move"
            shares = sizing.within(percent_of(weight, value), price)
        shares = min(
            shares, sizing.within(percent_of(held.limits.most_in_one_percent, value), price)
        )
        if shares == 0:
            return 0, NOTHING, "too_dear"
        if shares * price + cost(shares) > money:
            shares = sizing.within(max(money, NOTHING), price, cost=cost)
        return shares, shares * price + (cost(shares) if shares else NOTHING), "no_money"

    def _calm_weight(self, at: int) -> float | None:
        """100 x target / the share's own volatility. None when it is not known or zero."""
        close = self._view.series("close")[:, at]
        own = close[np.isfinite(close)][-VOLATILITY_DAYS - 1 :]
        if len(own) <= VOLATILITY_DAYS:
            return None
        moved = risk.volatility(own[1:] / own[:-1] - 1, SESSIONS)
        return round(self._strategy.size.volatility_target_percent / moved, 6) if moved else None


class _Earlier:
    """The same view on an earlier day, for one share."""

    def __init__(self, view: View, at: int, column: int) -> None:
        if at < 0:
            raise ValueError("the view does not reach back to the day of the signal")
        self._view, self._rows, self._column = view, at + 1, column
        self.days = view.days[: self._rows]
        self.day, self.symbols = self.days[-1], [view.symbols[column]]
        self.members = np.ones(1, dtype=bool)

    def series(self, name: str) -> np.ndarray:
        return self._view.series(name)[: self._rows, [self._column]]


def _step(price: Decimal) -> Decimal:
    return PAISA if price >= 1 else TINY


def _up(price: Decimal) -> Decimal:
    return to_tick(price, _step(price), up=True)


def _down(price: Decimal) -> Decimal:
    return to_tick(price, _step(price))


# The day


def work_day(
    strategy: Strategy, book: Book, orders: Sequence[Order], bars: Mapping[str, DayBar], day: date,
    bill: Charge, rules: Rules, actions: Mapping[str, Sequence[Action]] = {},
) -> DayDone:  # fmt: skip
    """What the day makes of the account. `bars` are the real prices of the day; a share without
    one did not trade. `actions` are those of shares that go ex on this day."""
    done = DayDone(day, NOTHING)
    split = _act(book, actions, day, done)
    ended = {s: a for s, held in actions.items() for a in held if a.kind == "end"}
    _leave(book, ended, day, bill, rules, done)
    lapsed = [o for o in orders if o.symbol in split or o.symbol in ended]
    done.refused += [Refused(o, o.quantity, "ended" if o.symbol in ended else "split")
                     for o in lapsed if o.kind == "market"]  # fmt: skip
    orders = [o for o in orders if o.symbol not in split and o.symbol not in ended]
    floor = _Floor(strategy, book, bars, bill, rules, done)
    sales: dict[str, list[Order]] = {}
    for order in orders:
        if order.side == "sell":
            sales.setdefault(order.symbol, []).append(order)
    for mine in sales.values():
        floor.sell(mine)
    for order in orders:
        if order.side == "buy":
            floor.buy(order)
    for symbol in book.held:
        if symbol in bars:
            book.see(symbol, bars[symbol].close, day)
    done.value = book.value()
    return done


def _act(book: Book, actions: Mapping[str, Sequence[Action]], day: date, done: DayDone) -> set[str]:
    """Dividends and splits of the shares that are held. The names of all whose price is another
    one from this day on, so that no order of the evening before fits."""
    changes = (*SHARES_CHANGE, *BESIDE)
    split = {s for s, held in actions.items() if any(a.kind in changes for a in held)}
    for symbol in sorted(actions.keys() & book.held.keys()):
        shares = book.held[symbol].quantity
        for action in actions[symbol]:
            if action.kind == "dividend":
                done.received += book.dividend(symbol, action.value, shares)
        for action in actions[symbol]:
            if action.kind in SHARES_CHANGE and symbol in book.held:
                done.received += book.split(symbol, action.value, day)
            elif action.kind in BESIDE and symbol in book.held:
                done.received += book.part(symbol, action.value)
    return split


def _leave(
    book: Book, ended: Mapping[str, Action], day: date, bill: Charge, rules: Rules, done: DayDone
) -> None:
    for symbol in sorted(ended.keys() & book.held.keys()):
        held, price = book.held[symbol], book.held[symbol].last
        order = Order(key=f"{held.seen}:{symbol}:sell:{ENDED}", symbol=symbol, side="sell",
                      quantity=held.quantity, kind="market", limit=None, stop=None,
                      first_day=day, last_day=day)  # fmt: skip
        costs = bill("sell", price, held.quantity, day)
        done.fills.append(Filling(order, day, held.quantity, price, costs))
        book.sell(symbol, held.quantity, price, costs.total, day, rules.paid_on(day))


class _Floor:
    """The exchange on one day."""

    def __init__(self, strategy, book, bars, bill, rules, done) -> None:
        self._costs, self._book, self._bars = strategy.costs, book, bars
        self._bill, self._rules, self._done = bill, rules, done

    def _fill(self, order: Order):
        bar = self._bars.get(order.symbol)
        step = self._rules.step(bar.last_close, bar.day) if bar else PAISA
        return fill(
            order, bar, bands=self._rules.bands, step=step, slippage_bps=self._costs.slippage_bps,
            most_of_volume_percent=self._costs.most_of_volume_percent,
        )  # fmt: skip

    def _refuse(self, order: Order, quantity: int, why: str) -> None:
        self._done.refused.append(Refused(order, quantity, why))

    def sell(self, orders: list[Order]) -> None:
        """All sales of one share. As soon as one of them fills, the others lapse."""
        day = self._done.day
        for order in sorted(orders, key=self._moment):
            held = self._book.held.get(order.symbol)
            if held is None or held.quantity < order.quantity:
                self._refuse(order, order.quantity, "not_held")
                continue
            found = self._fill(order)
            if found.quantity:
                bill = self._bill("sell", found.price, found.quantity, day)
                self._book.sell(order.symbol, found.quantity, found.price, bill.total, day,
                                self._rules.paid_on(day))  # fmt: skip
                self._done.fills.append(Filling(order, day, found.quantity, found.price, bill))
            if found.left and not _waits(order, found.why):
                self._refuse(order, found.left, found.why)
            if found.quantity:
                return

    def _moment(self, order: Order) -> int:
        """0 at the opening, 1 a stop during the day, 2 a target during the day."""
        bar = self._bars.get(order.symbol)
        if order.kind == "market" or bar is None:
            return 0
        if order.kind == "stop":
            return 0 if bar.open <= order.stop else 1
        return 0 if bar.open >= order.limit else 2

    def buy(self, order: Order) -> None:
        found, day = self._fill(order), self._done.day
        shares, money = found.quantity, self._book.usable(day)

        def cost(shares: int) -> Decimal:
            return self._bill("buy", found.price, shares, day).total

        if shares and shares * found.price + cost(shares) > money:
            shares = sizing.within(max(money, NOTHING), found.price, cost=cost)
            self._refuse(order, found.quantity - shares, "no_money")
        if shares:
            bill = self._bill("buy", found.price, shares, day)
            self._book.buy(order.symbol, shares, found.price, bill.total, day)
            self._done.fills.append(Filling(order, day, shares, found.price, bill))
        if found.left:
            self._refuse(order, found.left, found.why)


def _waits(order: Order, why: str) -> bool:
    """A stop or a target that the price did not reach is no refusal."""
    return why.endswith("_not_reached") or (why == "no_bar" and order.kind != "market")


# All days


def run(
    strategy: Strategy, prices: Prices, *, cash: Decimal, bill: Charge, start: date | None = None,
    end: date | None = None, on_day: Callable[[DayDone], object] | None = None,
) -> Tested:  # fmt: skip
    """The whole test, from `start` to `end`, both included. Raises ValueError for a period that
    the prices do not cover."""
    first, last = prices.between(start, end)
    days, book = prices.days, Book(cash)
    made = Tested([], cash, [], cash, [], [], [], [], [], [], [], NOTHING, [])
    silent = _Silent()
    orders: list[Order] = []
    for n in range(first, last + 1):
        needed = {o.symbol for o in orders} | book.held.keys()
        bars = {s: bar for s in needed if (bar := prices.bar(n, s))}
        actions = prices.on(n) if n > first else {}
        silent.hear(book, actions)
        done = work_day(strategy, book, orders, bars, days[n], bill, prices.rules, actions)
        silent.look(book, bars, days[n])
        made.days.append(days[n])
        made.value.append(done.value)
        made.fills += done.fills
        made.refused += done.refused
        made.received += done.received
        if n < last:
            view = prices.view(n, book.held)
            choice = choose(strategy, view, book, days[n + 1], bill)
            orders = choice.orders
            made.orders += orders
            made.signals += choice.signals
            made.passed += choice.passed
        if on_day:
            on_day(done)
    made.cash, made.trades = book.cash, book.trades
    made.held = sorted(book.held.values(), key=lambda p: p.symbol)
    made.notes = silent.notes(book, days[last])
    return made


def _said(symbol: str, action: Action, held: Position) -> str:
    """What a reader must know about an event of a share that is held."""
    day = f"{action.ex_day:%d %b %Y}"
    if action.kind == "buyback":
        return f"{symbol} had a buyback on {day} while it was held. The test does nothing about it."
    if action.kind == "end":
        return (f"{symbol} is not traded any more, and it was held then. Its {held.quantity} "
                f"shares count as sold at their last price, {held.last:.2f} of "
                f"{held.seen:%d %b %Y}. After a merger a holder really got shares of the other "
                "company instead, and after a delisting or a suspension perhaps less.")  # fmt: skip
    if action.kind in BESIDE:
        what = {"rights": "a rights issue", "demerger": "a demerger"}.get(
            action.kind, "a change of its price that no source explains")  # fmt: skip
        part = 100 * (1 - 1 / action.value)
        return (f"{symbol} had {what} on {day} while it was held. {part:.1f}% of its price went to "
                "the holder beside the share, and the test counts that as money.")  # fmt: skip
    return ""


class _Silent:
    """What happened to held shares that the account cannot show."""

    def __init__(self) -> None:
        self._days: Counter[str] = Counter()
        self._said: dict[tuple[str, date], str] = {}
        self._events: dict[str, None] = {}

    def hear(self, book: Book, actions: Mapping[str, Sequence[Action]]) -> None:
        for symbol in sorted(actions.keys() & book.held.keys()):
            for action in actions[symbol]:
                if said := _said(symbol, action, book.held[symbol]):
                    self._events[said] = None

    def look(self, book: Book, bars: Mapping[str, DayBar], day: date) -> None:
        for symbol, held in book.held.items():
            if symbol in bars:
                self._days.pop(symbol, None)
                continue
            self._days[symbol] += 1
            if self._days[symbol] > SILENT_DAYS:
                self._said[symbol, held.seen] = (
                    f"{symbol} had no price after {held.seen:%d %b %Y} for {self._days[symbol]} "
                    f"trading days while it was held, up to {day:%d %b %Y}. It counted at its last "
                    "price; nobody could have sold it."
                )

    def notes(self, book: Book, day: date) -> list[str]:
        """What was seen, and which shares still held have no price on the last day."""
        quiet = [
            f"{symbol} had no price on {day:%d %b %Y}, the last day, and is still held. It counts "
            f"at its price of {held.seen:%d %b %Y}."
            for symbol, held in sorted(book.held.items())
            if held.seen < day and (symbol, held.seen) not in self._said
        ]
        return [*self._events, *self._said.values(), *quiet]

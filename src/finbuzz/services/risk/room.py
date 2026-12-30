"""What new orders cost and risk together, with what you hold and what passed this check today.

One order alone can be inside every limit, and ten of them twice the account. So the check before a
trade adds them up, one check at a time: `wait_turn` keeps a second one waiting until the first has
written down what it let through.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

import psycopg

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Context
from finbuzz.services.risk.checks import GO, LOOK, NO
from finbuzz.services.risk.limits import LOSS_LIMITS, RiskLimits
from finbuzz.services.risk.rates import Segment
from finbuzz.services.risk.steps import Finding
from finbuzz.services.risk.totals import ZERO, HeldElsewhere, Sum, contract, to_stop, together
from finbuzz.services.saving import ZONES
from finbuzz.services.theses.store import LIVE

EARLIER = "the orders that passed this check today"
CLOSE = {"IN": time(15, 30), "US": time(16)}
"""An order that is checked after it is for the next session."""
_PRICE_DAYS = timedelta(14)


@dataclass(frozen=True)
class Passed:
    """An order that was checked since the market last closed."""

    symbol: str
    short: bool
    quantity: Decimal
    value: Decimal
    risk: Decimal
    at: datetime

    @property
    def key(self) -> tuple[str, bool]:
        return self.symbol, self.short

    @property
    def sum(self) -> Sum:
        return Sum(self.value, self.risk)

    def part(self, quantity: Decimal) -> Passed:
        share = quantity / self.quantity
        return replace(self, quantity=quantity, value=self.value * share, risk=self.risk * share)


@dataclass(frozen=True)
class Today:
    """What was ordered since the market last closed."""

    waiting: tuple[Passed, ...]
    """It got a GO and is not in the journal yet, so it counts as placed."""
    looked: tuple[Passed, ...]
    """It needed a look. Nobody knows whether it was placed."""
    entered: Decimal
    """What is lost when the stops of all that was bought today are hit."""
    called: str = EARLIER


def wait_turn(conn: psycopg.Connection, market: str) -> None:
    """Until the end of this transaction no other check of this user reads or writes the log."""
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(current_tenant()::text || %s, 6))",
        (f":gate:{market}",),
    )


def since(ctx: Context, market: str, day: date) -> datetime:
    """When the market last closed before this day. Without a calendar: the day before."""
    before = day - timedelta(1)
    with suppress(DataGap):
        days = ctx.data.trading_days(day - timedelta(12), before, market=market)
        before = max(days, default=before)
    return datetime.combine(before, CLOSE[market], ZONES[market])


def of_today(
    conn: psycopg.Connection, market: str, day: date, closed: datetime, mine: str,
    not_placed: Collection[str], trades: Sequence[dict],
) -> Today:  # fmt: skip
    """`mine`: how the log keys of this very run begin. It may go on after a stop. `trades`: the
    open ones of the journal."""
    rows = conn.execute(
        "SELECT details, at, made_from FROM risk_checks WHERE kind = 'gate' AND market = %s "
        "AND (day = %s OR at > %s) AND NOT starts_with(key, %s) "
        # Virtual money buys nothing real.
        "AND NOT details ? 'practice' ORDER BY id",
        (market, day, closed, mine),
    ).fetchall()
    found: list[Passed] = []
    looked: dict[tuple, Passed] = {}
    for row in rows:
        gone = row["details"].get("not_placed") or ()
        found = [p for p in found if p.symbol not in gone]
        for order in row["details"]["orders"]:
            if order["action"] != "order" or order["decision"] not in (GO, LOOK):
                continue
            one = _read(order, row["at"])
            # The same order is often checked again after a look.
            looked.pop(one.key, None)
            if order["decision"] == GO:
                found.append(one)
            else:
                looked[one.key] = one
    found = [p for p in found if p.symbol not in not_placed]
    bought = _bought(conn, market, closed.date())
    waiting, risks = _not_yet_bought(found, bought)
    maybe, _ = _not_yet_bought(list(looked.values()), bought)
    return Today(tuple(waiting), tuple(maybe), _entered(trades, bought, risks, day))


def of_practice(orders: Sequence[dict], closed: datetime, named: Collection[str]) -> Today:
    """The same for a practice account. Its own orders say what was placed, so neither the log of
    the checks nor what is bought with real money counts here. What the shares in `named` cost is
    known to the check already, as held elsewhere, but not what all of them can lose together."""
    found = [
        Passed(o["symbol"], False, o["quantity"],
               ZERO if o["symbol"] in named else o["entry"] * o["quantity"], o["loss"], o["at"])
        for o in orders if o["waits"] or o["at"] > closed
    ]  # fmt: skip
    return Today(tuple(found), (), ZERO, "your other practice orders")


def _read(order: dict, at: datetime) -> Passed:
    quantity = Decimal(order["quantity"] or 0)
    value = order.get("value")
    return Passed(
        order.get("share") or order["symbol"], order.get("short", False), quantity,
        Decimal(order["entry"] or 0) * quantity if value is None else Decimal(str(value)),
        Decimal(str(order["loss_with_charges"] or order["loss"] or 0)), at,
    )  # fmt: skip


def _bought(conn: psycopg.Connection, market: str, first: date) -> list[dict]:
    """Entries since that day. What came from a statement was bought before."""
    return conn.execute(
        "SELECT e.thesis_id, e.day, t.symbol, t.short, t.made_from, "
        "e.quantity * t.point_value AS quantity, COALESCE(o.saved_at, e.saved_at) AS saved, "
        "e.made_from AS made_from_entry FROM thesis_events e JOIN theses t ON t.id = e.thesis_id "
        "LEFT JOIN thesis_events o ON o.id = e.place "
        "WHERE t.market = %s AND e.day >= %s AND e.kind IN ('opened', 'added') "
        f"AND e.details ->> 'stated_on' IS NULL AND {LIVE} ORDER BY saved",
        (market, first),
    ).fetchall()


def _not_yet_bought(
    found: list[Passed], bought: Sequence[dict]
) -> tuple[list[Passed], dict[UUID, Decimal]]:
    """What stands in the journal counts there already, if it was entered after the check. Gives
    also what the entered part of the orders risks, by trade."""
    free = {n: b["quantity"] for n, b in enumerate(bought)}
    left, risks = [], {}
    for one in found:
        rest = one.quantity
        for n, b in enumerate(bought):
            if one.key != (b["symbol"], b["short"]) or b["saved"] < one.at:
                continue
            if done := min(rest, free[n]):
                free[n] -= done
                rest -= done
                trade = b["thesis_id"]
                risks[trade] = risks.get(trade, ZERO) + one.part(done).risk
        if rest:
            left.append(one.part(rest))
    return left, risks


def _entered(
    trades: Sequence[dict], bought: Sequence[dict], risks: Mapping[UUID, Decimal], day: date
) -> Decimal:
    total = ZERO
    for t in trades:
        size = t["quantity"] * t["point_value"]
        new = sum((b["quantity"] for b in bought if b["thesis_id"] == t["id"] and b["day"] == day),
                  ZERO)  # fmt: skip
        if t["stop"] is None:
            total += risks.get(t["id"], ZERO)  # The stop that you told the check.
        else:
            total += to_stop(t) * min(new, size) / size
    return total


@dataclass(frozen=True)
class Room:
    """Your account before these orders."""

    limits: RiskLimits
    held: Decimal
    """What your open trades are worth now."""
    elsewhere: Decimal
    at_stops: Decimal
    lost: Mapping[str, float]
    """In each period, with the falls of what you hold."""
    realised: Mapping[str, float]
    """The part of it that was lost by selling."""
    cash: Decimal | None
    notes: tuple[str, ...]

    def judge(self, orders: Sequence[Sum], symbols: Collection[str], today: Today,
              segment: Segment, short: bool) -> list[Finding]:  # fmt: skip
        """What speaks against all of them together. `symbols`: the shares they are in."""
        if not orders:
            return []
        now, earlier = together(orders), together([p.sum for p in today.waiting])
        with_ = f", with {today.called}" if today.waiting else ""
        found = []
        if segment != "future" and not (segment == "option" and short):
            maybe = together([p.sum for p in today.looked if p.symbol not in symbols])
            which = "together the orders cost" if len(orders) > 1 or earlier.value else (
                "the order costs")  # fmt: skip
            found += self._money(now.value, earlier.value, maybe.value, with_, which)
        more = now.risk + earlier.risk
        if self._most(more, "day", today.entered):
            why = f"if every stop is hit today, you lose more than your limit for a day{with_}"
            found.append(Finding(LOOK, "Risk together", why, fix="together"))
        elif self._most(more, "week", today.entered):
            why = f"if every stop is hit, you lose more than your limit for a week{with_}"
            found.append(Finding(LOOK, "Risk together", why, fix="together"))
        if self._most(more, "month", self.at_stops):
            others = ", those of your open trades too," if self.at_stops else ""
            why = f"if every stop is hit{others} you lose more than your limit for a month"
            found.append(Finding(LOOK, "Risk together", why, fix="together"))
        return found

    def _most(self, more: Decimal, period: str, at_stops: Decimal) -> bool:
        """Whether the worst case breaks the limit. A fall of what you hold is on the way to its
        stop, so the two are not added."""
        lost, sold = (Decimal(str(x[period])) for x in (self.lost, self.realised))
        percent = getattr(self.limits, LOSS_LIMITS[period])
        return max(lost, sold + at_stops) + more > self.limits.account * percent / 100

    def _money(
        self, now: Decimal, earlier: Decimal, maybe: Decimal, with_: str, which: str
    ) -> list[Finding]:  # fmt: skip
        def told(decision: str, why: str) -> list[Finding]:
            return [Finding(decision, "Money", why, fix="money")]

        cost = f"{which} more than the money that is free"
        if self.cash is None:
            free = self.limits.account - self.held
            if now + earlier > free:
                return told(NO, cost + with_)
            if now + earlier > free - self.elsewhere:
                return told(LOOK, "with the shares outside your journal, it is not known whether "
                            "the money that is free is enough")  # fmt: skip
        else:
            free = self.cash
            if now > free:
                return told(NO, cost)
            if now + earlier > free:
                return told(LOOK, "the money you typed is not enough if your broker has not taken "
                            f"off {EARLIER} yet")  # fmt: skip
        if now + earlier + maybe > free:
            return told(LOOK, "the money that is free is not enough if you placed the orders that "
                        "needed a look today")  # fmt: skip
        return []


def of_account(
    ctx: Context, market: str, day: date, limits: RiskLimits,
    lost: Mapping[str, float], realised: Mapping[str, float],
    trades: Sequence[dict], elsewhere: Sequence[HeldElsewhere], cash: Decimal | None,
    typed: Mapping[str, Decimal],
) -> Room:  # fmt: skip
    """`trades`: the open ones of the journal. `typed`: prices of now."""
    notes, kinds = [], {t["symbol"]: (contract(t["symbol"]) or ("", "share"))[1] for t in trades}
    names = sorted({t["symbol"] for t in trades})
    found = {}
    if names:
        found, _ = ctx.data.many_bars(names, day - _PRICE_DAYS, day, market=market)

    def worth(t: dict) -> Decimal:
        last = typed.get(t["symbol"])
        if last is None and t["symbol"] in found:
            last = Decimal(str(found[t["symbol"]].last.close))
        # Without a price of now, what was paid stands for it.
        return (last or t["average_entry"]) * t["quantity"] * t["point_value"]

    futures = [t for t in trades if kinds[t["symbol"]] == "future" or t["point_value"] != 1]
    held = sum((worth(t) for t in trades if t not in futures), ZERO)
    if futures:
        notes.append("The margin of your futures is not known here, so it is not taken off the "
                     "money that is free.")  # fmt: skip
    if bare := sorted({t["symbol"] for t in trades if t["stop"] is None}):
        notes.append(f"{len(bare)} of your open trades have no stop, so what you could lose with "
                     "all trades together is not known.")  # fmt: skip
    return Room(
        limits, held, sum((h.average_cost * h.quantity for h in elsewhere), ZERO),
        sum((to_stop(t) for t in trades if t["stop"] is not None), ZERO), lost, realised,
        cash, tuple(notes),
    )  # fmt: skip

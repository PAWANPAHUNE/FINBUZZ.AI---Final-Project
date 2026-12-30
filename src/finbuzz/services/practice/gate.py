"""The check before a trade for a replay, by the same rules as the one of today.

The check of today reads the journal, saves the loss stops and keeps a log. All that is about real
trades, so a replay must neither see it nor write into it. Here the same rules get what the replay
knows: its own money, its own losses and the prices up to its evening. Nothing is saved.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

import psycopg

from finbuzz.quant.practice import account as accounts
from finbuzz.services import saving
from finbuzz.services.kit import Context
from finbuzz.services.risk import breaker, checks, room
from finbuzz.services.risk import limits as own_limits
from finbuzz.services.risk import quotes as prices
from finbuzz.services.risk import rules as own_rules
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.risk.losses import Closed
from finbuzz.services.risk.quotes import Quote
from finbuzz.services.risk.rates import Broker, price_step
from finbuzz.services.risk.shares import by_share
from finbuzz.services.risk.steps import Finding, next_steps
from finbuzz.services.risk.totals import ZERO, HeldElsewhere, Sum

WHY_IT = "Write under Why what speaks for this purchase, then place it again."
NOT_LOOKED_AT = (
    "The check does not know the posture of the market or the dates of the companies of that time, "
    "so it did not look at them."
)
USUAL = "You have saved no risk limits yet, so the usual ones count here."
CLOSE = time(16)
REACHES = timedelta(35)
"""Calendar days back in which a loss stop can have begun that still holds."""


@dataclass(frozen=True)
class Yours:
    """What the person said about themselves. It is of today, also in a replay."""

    limits: RiskLimits | None
    broker: Broker | None
    rules: list[dict] = field(default_factory=list)


def yours(conn: psycopg.Connection, market: str, broker: dict | None) -> Yours:
    """Read before the door of the replay is opened: on its evening none of it was said yet."""
    return Yours(own_limits.newest(conn, market), broker and Broker.model_validate(broker),
                 own_rules.newest(conn, market))  # fmt: skip


@dataclass(frozen=True)
class Past:
    """The days and the trades of the replay so far."""

    values: list[tuple[date, Decimal]]
    trades: list[Closed]
    lost: list[tuple[str, datetime]]
    """Each loss with the end of its day: nobody knows the hour."""


def read(conn: psycopg.Connection, account: dict) -> Past:
    days = conn.execute(
        "SELECT day, value, made_from FROM practice_days WHERE account_id = %s ORDER BY day",
        (account["id"],),
    ).fetchall()
    zone = saving.ZONES[account["market"]]
    done = accounts.book(conn, account["id"]).trades

    def closed(day: date) -> datetime:
        return datetime.combine(day, CLOSE, zone)

    return Past(
        [(d["day"], d["value"]) for d in days],
        [Closed(t.closed.day, float(t.net), closed(t.closed.day)) for t in done],
        [(t.symbol, closed(t.closed.day)) for t in done if t.net < 0],
    )


def stops(limits: RiskLimits, past: Past) -> list[Finding]:
    """The loss stops that hold on the last day, each found on the day on which it began."""
    today, _ = past.values[-1]
    sessions = [day for day, _ in past.values]
    found = {}
    for n, (day, _) in enumerate(past.values):
        if day < today - REACHES:
            continue
        lost = _lost(past.values[: n + 1])
        done = [t for t in past.trades if t.day <= day]
        for trip in breaker.broken(limits, day, day, lost, done):
            if not breaker.is_over(trip, today, sessions):
                found[trip.rule] = trip
    return [_said(trip) for trip in found.values()]


def _lost(values: list[tuple[date, Decimal]]) -> dict[str, float]:
    """In each period up to the last of these days."""
    day, value = values[-1]
    found = {}
    for period, begin in breaker.starts(day, day).items():
        before = [v for d, v in values[:-1] if d < begin]
        # In the first days the money at the start is what it is compared with.
        base = before[-1] if before else values[0][1]
        found[period] = max(float(base - value), 0.0)
    return found


def _together(
    ctx: Context, limits: RiskLimits, past: Past, mine: Sum, symbol: str, named: set[str]
) -> list[Finding]:
    """What this order and the purchases that wait can lose together. Whether the money reaches is
    asked elsewhere."""
    day, _ = past.values[-1]
    sold = {
        period: max(-sum(t.net for t in past.trades if t.day >= begin), 0.0)
        for period, begin in breaker.starts(day, day).items()
    }
    # An order was saved at an hour of the present, so only whether it waits says that it is new.
    waits = [o for o in ctx.practised if o["waits"]]
    before = room.of_practice(waits, saving.now(limits.market), named)
    account = room.Room(limits, ZERO, ZERO, ZERO, _lost(past.values), sold, None, ())
    found = account.judge([mine], {symbol}, before, "delivery", False)
    return [f for f in found if f.fix == "together"]


def _said(trip: breaker.Trip) -> Finding:
    if trip.rule == "losing_streak":
        why = f"{trip.observed:g} losses in a row in this replay, and you pause after "\
              f"{trip.threshold:g}"  # fmt: skip
        return Finding(checks.NO, "Loss stop", why, fix="pause")
    period = {"daily_loss": "day", "weekly_loss": "week", "monthly_loss": "month"}[trip.rule]
    why = f"the replay lost {trip.observed:,.0f} in this {period}, and your limit is " \
          f"{trip.threshold:,.0f}"  # fmt: skip
    return Finding(checks.NO, "Loss stop", why, fix="loss_limit")


def verdict(
    ctx: Context, account: dict, order: checks.Order, held: Sequence[dict], mine: Yours, past: Past
) -> dict:  # fmt: skip
    """What `risk.check_trade` gives for one order: decision, findings and next steps. `held`: the
    shares of this name in the replay and in its orders that wait."""
    market, (day, worth) = account["market"], past.values[-1]
    limits = (mine.limits or RiskLimits(account=worth, market=market)).model_copy(
        update={"account": worth})  # fmt: skip
    widest, _ = prices.widest_band(ctx, market, day)
    here: Quote = prices.quote(ctx, order.symbol, market, day, day, {}, widest)
    asked = SimpleNamespace(
        market=market, segment="delivery", broker=mine.broker or Broker(flat=Decimal(0)),
        rates=None, us_rates=None, only_in_journal=True,
        held_elsewhere=[HeldElsewhere.model_validate(h) for h in held],
    )  # fmt: skip
    shares, _ = by_share(ctx, asked, [order], {order.symbol: here}, [], lambda _: None)
    whole = shares[here.symbol]
    alone = whole.alone[id(order)]
    step = None
    if here.last is not None:
        step, _ = price_step(ctx, market, "delivery", here.last, None, on=day)
    unplanned, _ = checks.of_plan(order, [])
    found = [
        *stops(limits, past),
        *checks.after_loss(past.lost, saving.now(market), limits.calm_hours),
        *unplanned,
        *checks.of_order(order, limits, whole.total, whole.with_),
        *_together(ctx, limits, past, alone, here.symbol, {h["symbol"] for h in held}),
        *checks.of_price(order, here, widest, "delivery"),
        *checks.of_rules(order, mine.rules),
        *checks.of_exchange(order, checks.Exchange(market, "delivery", step, 1)),
    ]
    steps = next_steps(found, [here.symbol])
    return {
        "decision": checks.verdict(found), "findings": [vars(f) for f in dict.fromkeys(found)],
        "next": [{**s, "do": WHY_IT} if s["fix"] == "plan" else s for s in steps],
        "answers": [a.model_dump() for a in order.rules], "loss": round(float(alone.risk), 2),
        "notes": [NOT_LOOKED_AT, *([] if mine.limits else [USUAL])],
    }  # fmt: skip

"""Conditional tickets: "buy 10 TCS when its close is above its 50-day average".

A ticket is looked at after each close, by the rules and the prices of a test. On the first close on
which its condition holds, a person is asked once. Only a yes places the order.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

import numpy as np
import psycopg

from finbuzz.harness import approvals
from finbuzz.quant import engine, formula, spec, store, universe
from finbuzz.quant.fills import Order
from finbuzz.quant.formula import BadFormula
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import orders
from finbuzz.quant.spec import Strategy
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.risk import switch
from finbuzz.services.words import many

ACTION = "practice.ticket"
OPEN = ("waiting", "asked")
NOT_ALONE = "a ticket is about one share, so it has no place among others; leave rank out"


def readable(condition: str) -> str:
    """The condition in one way of writing. Raises BadFormula with a plain reason."""
    text = formula.tidy(condition)
    if not formula.check(text).rule:
        raise BadFormula("this is a figure; write something that is true or false, such as "
                         "close > sma(close, 50)")  # fmt: skip
    if "rank(" in text:
        raise BadFormula(NOT_ALONE)
    return text


def save(
    conn: psycopg.Connection, account_id: UUID, key: str, condition: str, order: Order
) -> dict:
    """`order.first_day` is the first close that is looked at, `order.last_day` the last one, or
    `date.max` for no end. The same key twice saves it once."""
    account = accounts.locked(conn, account_id)
    if kept := conn.execute("SELECT * FROM practice_tickets WHERE key = %s", (key,)).fetchone():
        return kept
    if account["is_closed"] or account["kind"] not in accounts.YOURS:
        raise CannotDo("tickets are for an open account of your own", "wrong_account")
    return conn.execute(
        "INSERT INTO practice_tickets (tenant_id, account_id, key, condition, symbol, side, "
        "quantity, kind, limit_price, stop_price, from_day, ends_on) VALUES (current_tenant(), "
        "%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (account_id, key, readable(condition), order.symbol, order.side, order.quantity,
         order.kind, order.limit, order.stop, order.first_day,
         None if order.last_day == date.max else order.last_day),
    ).fetchone()  # fmt: skip


def listed(
    conn: psycopg.Connection, account_id: UUID, states: Sequence[str] = OPEN
) -> list[dict]:  # fmt: skip
    return conn.execute(
        "SELECT * FROM practice_tickets WHERE account_id = %s AND state = ANY(%s) "
        "ORDER BY made_at, key", (account_id, list(states)),
    ).fetchall()  # fmt: skip


# Does it hold?


@dataclass(frozen=True)
class Look:
    first: date | None
    """The first of the days on whose close the condition held."""
    now: bool
    """Whether it holds on the last of them."""
    unsure: str = ""
    """Why nobody can say on the last day whether it holds."""


def look(ctx: Context, market: str, symbol: str, condition: str, days: Sequence[date]) -> Look:
    """On which of these finished days it held. The prices go the way they go for a test, so a
    share whose prices cannot be trusted raises CannotDo or DataGap with the reason."""
    # On its own: only the sources of these prices are asked for their leave.
    other = Context(ctx.run, ctx.data._data, f"{ctx.prefix}ticket:{symbol}:{condition}:{days[-1]}:")
    strategy = _as_strategy(market, symbol, condition)
    prices = universe.load(other, strategy, days[0], days[-1])
    store.allowed(other, "paper_trading")
    for source in other.sources.values():
        ctx.source(source)
    wanted, held, unsure = set(days), [], ""
    back = formula.needs(condition)
    for n in range(prices.first, len(prices.days)):
        if prices.days[n] not in wanted:
            continue
        view = prices.view(n)
        if bool(engine.answer(strategy, condition, view)[0]):
            held.append(prices.days[n])
        unsure = ""
        if formula.short_of(view, back):
            unsure = f"{symbol} has fewer than the {many(back, 'earlier trading day')} it looks at"
    now = bool(held) and held[-1] == days[-1]
    if prices.days[-1] != days[-1] or not np.isfinite(prices.close[-1]).all():
        unsure = f"there is no price of {symbol} on {days[-1]:%d %b %Y}"
    return Look(held[0] if held else None, now, unsure)


def _as_strategy(market: str, symbol: str, condition: str) -> Strategy:
    return spec.build({
        "id": "ticket", "title": "Ticket", "market": market, "universe": {"symbols": [symbol]},
        "enter": condition, "exit": {"after_days": 1}, "size": {"weight_percent": 1},
        "limits": {"positions": 1, "most_in_one_percent": 1},
    })  # fmt: skip


# Asking, and what the answer does


def covers(ticket: dict, account: str) -> dict[str, Any]:
    """The exact values that a yes covers."""
    price = ticket["limit_price"] or ticket["stop_price"]
    return {
        "ticket": f"{ticket['id']}", "account": account, "side": ticket["side"],
        "symbol": ticket["symbol"], "quantity": ticket["quantity"], "kind": ticket["kind"],
        "price": f"{price:f}" if price else None, "condition": ticket["condition"],
    }  # fmt: skip


def ask(
    conn: psycopg.Connection, ticket_id: UUID, held_on: date, says: str, run_id: UUID | None
) -> dict | None:  # fmt: skip
    """Asks a person once. None: somebody else asked before, or the ticket is over."""
    row = _locked(conn, ticket_id)
    if row["state"] != "waiting":
        return None
    given = covers(row, _name_of(conn, row))
    asked = approvals.request(conn, row["tenant_id"], ACTION, says, given, run_id)
    return conn.execute(
        "UPDATE practice_tickets SET state = 'asked', held_on = %s, approval_id = %s "
        "WHERE id = %s RETURNING *", (held_on, asked, ticket_id),
    ).fetchone()  # fmt: skip


def answered(conn: psycopg.Connection, ticket: dict) -> str:
    """waiting, approved, refused, used or expired"""
    return approvals.state(conn, ticket["approval_id"])


def settle(
    conn: psycopg.Connection, ticket_id: UUID, first_day: date, last_day: date, gate: dict
) -> dict:
    """Does what the person said: places the order for `first_day`, or ends the ticket. While
    nobody has answered, or when it is already settled, nothing happens."""
    switch.orders_allowed(conn)  # Its lock comes first everywhere.
    row = _locked(conn, ticket_id)
    if row["state"] != "asked":
        return row
    said = answered(conn, row)
    if said == "waiting":
        return row
    if said != "approved":
        if said == "refused":
            return change(conn, ticket_id, "refused", "you said no")
        return change(
            conn, ticket_id, "lapsed", "the question got too old before an order was placed"
        )
    approvals.use(conn, row["approval_id"], ACTION, covers(row, _name_of(conn, row)))
    wish = Order(
        f"ticket:{ticket_id}",
        row["symbol"],
        row["side"],
        row["quantity"],
        row["kind"],
        row["limit_price"],
        row["stop_price"],
        first_day,
        last_day,
    )
    made = orders.place(conn, row["account_id"], wish, segment=row["segment"], gate=gate)
    if made["state"] == "refused":
        return change(conn, ticket_id, "refused", made["reason"])
    return conn.execute(
        "UPDATE practice_tickets SET state = 'placed', order_id = %s WHERE id = %s RETURNING *",
        (made["id"], ticket_id),
    ).fetchone()


def lapse(conn: psycopg.Connection, ticket_id: UUID, done: date, unsure: str = "") -> dict:
    """Ends a ticket whose last day is finished and on which its condition never held. `unsure`:
    why nobody could say so on the last day."""
    row = _locked(conn, ticket_id)
    if row["state"] == "waiting" and row["ends_on"] and row["ends_on"] <= done:
        why = f"the condition held on no close up to {row['ends_on']:%d %b %Y}"
        why += f", as far as anybody can say: {unsure}" if unsure else ""
        return change(conn, ticket_id, "lapsed", why)
    return row


def cancel(conn: psycopg.Connection, ticket_id: UUID) -> dict:
    row = _locked(conn, ticket_id)
    if row["state"] == "cancelled":
        return row
    if row["state"] not in OPEN:
        raise CannotDo(f"this ticket is already {row['state']}", "not_open")
    return change(conn, ticket_id, "cancelled", "you cancelled it")


def change(conn: psycopg.Connection, ticket_id: UUID, state: str, reason: str) -> dict:
    return conn.execute(
        "UPDATE practice_tickets SET state = %s, reason = %s WHERE id = %s RETURNING *",
        (state, reason[: orders.LONGEST_REASON], ticket_id),
    ).fetchone()


def _name_of(conn: psycopg.Connection, ticket: dict) -> str:
    return accounts.locked(conn, ticket["account_id"])["name"]


def _locked(conn: psycopg.Connection, ticket_id: UUID) -> dict:
    """With its account, as the work of a day has it, so nobody changes it in between."""
    query = "SELECT * FROM practice_tickets WHERE id = %s"
    row = conn.execute(query, (ticket_id,)).fetchone()
    if row is None:
        raise CannotDo("there is no such ticket", "not_found", "missing")
    accounts.locked(conn, row["account_id"])
    return conn.execute(query, (ticket_id,)).fetchone()

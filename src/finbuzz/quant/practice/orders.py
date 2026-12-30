"""Places and cancels virtual orders. Each is saved once, by its key, and nothing is sent anywhere.

An order is refused, and kept as refused with its reason, when the kill switch is on, when the
check before a trade said no, or when it sells shares that are not held.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.quant.fills import Order
from finbuzz.quant.practice import account as accounts
from finbuzz.services import saving
from finbuzz.services.kit import CannotDo, plain
from finbuzz.services.risk import switch
from finbuzz.services.risk.gate import WORDS
from finbuzz.services.words import many

OPEN = ("open", "partly")
NO, UNCHECKED = "NO_GO", "NOT_CHECKED"
FIRST_PRICES = time(9)
"""From then on the auction before the opening of the NSE may show its price. In New York the
same hour is early enough."""
LONGEST_REASON = 1000
SWITCH = "switch"
"""In `gate`: the version of the kill switch under which the order was saved. Every stop after it
has a higher one, also when the clock says otherwise or orders were allowed again since."""


GOT = (
    "COALESCE((SELECT sum(f.quantity) FROM practice_fills f WHERE f.order_id = o.id), 0)::bigint "
    "AS done, (SELECT jsonb_agg(DISTINCT one) FROM practice_fills f, "
    "jsonb_array_elements(f.made_from) one WHERE f.order_id = o.id) AS made_from_fills"
)
"""The shares that the order `o` already got, and the sources of these fills."""


def has_begun(market: str, day: date) -> bool:
    """Whether somebody may already know the opening price of that day."""
    begins = datetime.combine(day, FIRST_PRICES, saving.ZONES[market])
    return begins <= saving.now(market)


def place(
    conn: psycopg.Connection, account_id: UUID, order: Order, *, segment: str,
    version_id: UUID | None = None, gate: dict,
) -> dict:  # fmt: skip
    """The saved order, open or refused. The same key twice gives the first one.

    `gate` is what the check before the trade said; a `decision` of NO_GO refuses. Its `costs`, a
    `quant.spec.Costs` as plain values, are what a fill of a person's order costs.
    """
    if kept := by_key(conn, order.key):
        return kept
    # First of all locks, and in the transaction that saves the order.
    allowed, why = switch.orders_allowed(conn)
    account = accounts.locked(conn, account_id)
    if kept := by_key(conn, order.key):
        return kept
    _fits(conn, account, order, segment, version_id)
    newest = switch.newest(conn)
    refused = "" if allowed else f"all orders are stopped: {why}"
    refused = refused or _said_no(gate, order.side) or _not_held(conn, account_id, order)
    return conn.execute(
        "INSERT INTO practice_orders (tenant_id, account_id, key, version_id, symbol, market, "
        "segment, side, quantity, kind, limit_price, stop_price, first_day, last_day, state, "
        # The clock and not the start of the transaction: a rule places its first choice first.
        "reason, gate, placed_at) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "%s, %s, %s, %s, %s, %s, %s, clock_timestamp()) RETURNING *",
        (account_id, order.key, version_id, order.symbol, account["market"], segment, order.side,
         order.quantity, order.kind, order.limit, order.stop, order.first_day, order.last_day,
         "refused" if refused else "open", refused[:LONGEST_REASON],
         Jsonb(plain({**gate, SWITCH: newest["version"] if newest else 0}))),
    ).fetchone()  # fmt: skip


def by_key(conn: psycopg.Connection, key: str) -> dict | None:
    return conn.execute("SELECT * FROM practice_orders WHERE key = %s", (key,)).fetchone()


def _fits(
    conn: psycopg.Connection, account: dict, order: Order, segment: str, version_id: UUID | None
) -> None:
    """Raises for an order that makes no sense here. Nothing of it is kept."""
    if account["is_closed"]:
        raise CannotDo(f"the practice account {account['name']} is closed", "closed")
    if segment != "delivery":
        raise CannotDo(
            "futures cannot be practised yet: it needs the prices of every single contract",
            "no_contract_prices", "missing",
        )  # fmt: skip
    if (version_id is None) != (account["kind"] in accounts.YOURS):
        raise CannotDo(
            "only a strategy under its mandate places orders in this account"
            if version_id is None else "a strategy never places orders in your own account",
            "wrong_account",
        )  # fmt: skip
    done = accounts.last_day(conn, account["id"])
    if done and order.first_day <= done:
        raise CannotDo(
            f"{order.first_day:%d %b %Y} is already finished in this account", "too_late"
        )
    # A rule decided before that opening, whenever its account is brought up to date. A person
    # knows what the clock knows.
    if version_id is None and has_begun(account["market"], order.first_day):
        raise CannotDo(
            f"the market of {order.first_day:%d %b %Y} has already opened, so an order for that "
            "day would know its price. Place it again for the next market day", "too_late",
        )  # fmt: skip


def _said_no(gate: dict, side: str) -> str:
    if side == "buy" and gate.get("decision") == UNCHECKED:
        return "it was not checked, because orders were still stopped when you sent it"
    if gate.get("decision") != NO:
        return ""
    why = "; ".join(gate.get("why") or ()) or WORDS[NO]
    return f"the check before a trade says no: {why}"


def _not_held(conn: psycopg.Connection, account_id: UUID, order: Order) -> str:
    if order.side == "buy":
        return ""
    there = int(accounts.held(conn, account_id).get(order.symbol, 0))
    if order.quantity <= there:
        return ""
    return (f"the account holds {many(there, 'share')} of {order.symbol}, and shares are never "
            "sold short")  # fmt: skip


def cancel(conn: psycopg.Connection, order_id: UUID, begun: date | None = None) -> dict:
    """What is not filled yet is given up. Cancelled twice is cancelled once.

    `begun` is the newest market day that has opened. When the order may already have been filled
    on it, it cannot be taken back any more: that would be done with the price in sight.
    """
    row = _by_id(conn, order_id)
    accounts.locked(conn, row["account_id"])
    row = _by_id(conn, order_id)
    if row["state"] == "cancelled":
        return row
    if row["state"] not in OPEN:
        raise CannotDo(f"this order is already {row['state']}", "not_open")
    done = accounts.last_day(conn, row["account_id"])
    if begun and row["first_day"] <= begun and not (done and done >= begun):
        raise CannotDo(
            f"the market of {begun:%d %b %Y} has opened, so this order may have been filled then. "
            "Bring the account up to date after that day; what is left can then be cancelled",
            "too_late",
        )  # fmt: skip
    return change(conn, order_id, "cancelled", "you cancelled it")


def _by_id(conn: psycopg.Connection, order_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM practice_orders WHERE id = %s", (order_id,)).fetchone()
    if row is None:
        raise CannotDo("there is no such practice order", "not_found", "missing")
    return row


def change(conn: psycopg.Connection, order_id: UUID, state: str, reason: str) -> dict:
    return conn.execute(
        "UPDATE practice_orders SET state = %s, reason = %s WHERE id = %s RETURNING *",
        (state, reason[:LONGEST_REASON], order_id),
    ).fetchone()


def bought(conn: psycopg.Connection, account_id: UUID) -> list[dict]:
    """The purchases of an account that wait or were filled, each with its price and what it can
    lose, as the check before it said. One that a ticket placed was not checked: nothing is known
    of its loss."""
    rows = conn.execute(
        "SELECT symbol, quantity, gate, placed_at, state, made_from FROM practice_orders "
        "WHERE account_id = %s AND side = 'buy' AND state = ANY(%s) ORDER BY placed_at, key",
        (account_id, [*OPEN, "filled"]),
    ).fetchall()
    return [
        {"symbol": r["symbol"], "quantity": Decimal(r["quantity"]), "at": r["placed_at"],
         "entry": Decimal(str(r["gate"].get("entry") or 0)), "waits": r["state"] in OPEN,
         "loss": Decimal(str(r["gate"].get("loss") or 0))}
        for r in rows
    ]  # fmt: skip


def waiting(conn: psycopg.Connection, account_id: UUID) -> list[dict]:
    """The orders that may still be filled, in the order in which they were placed, with the
    shares each already got."""
    return conn.execute(
        f"SELECT o.*, {GOT} FROM practice_orders o "
        "WHERE o.account_id = %s AND o.state = ANY(%s) ORDER BY o.placed_at, o.key",
        (account_id, list(OPEN)),
    ).fetchall()

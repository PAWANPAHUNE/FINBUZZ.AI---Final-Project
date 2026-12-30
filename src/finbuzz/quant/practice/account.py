"""A practice account: what it holds and its virtual money, always worked out from its records.

Fills, money and splits are only ever added. Nothing here keeps a second count of the shares or
the cash that could differ from them.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Literal, get_args
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.finance.money import Number, exact, paise
from finbuzz.quant.book import NOTHING, Book
from finbuzz.services import saving
from finbuzz.services.kit import CannotDo

Market = Literal["IN", "US"]
Kind = Literal["own", "forward", "contest", "replay"]
YOURS = ("own", "replay")
"""In these a person places the orders."""
SHARES_CHANGE = ("split", "bonus")
LONGEST_NAME = 120
_BY_HAND = ("opening", "added", "taken", "settled")
"""Money that comes from no order and no share."""


def open_account(
    conn: psycopg.Connection, key: str, name: str, market: Market, kind: Kind, cash: Number
) -> dict:
    """The same key twice opens it once. A name is there once, whatever its capitals."""
    if market not in get_args(Market) or kind not in get_args(Kind):
        raise ValueError(f"there is no practice account of the kind {kind} in {market}")
    name, money = " ".join(name.split()), exact(cash)
    if not name or len(name) > LONGEST_NAME:
        raise CannotDo(f"give the account a name of at most {LONGEST_NAME} characters")
    if not money.is_finite() or paise(money) <= 0:
        raise CannotDo("an account starts with more than nothing")
    day = saving.local_day(market)
    # Two programs that open one name at once wait here for each other.
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('practice:' || current_tenant()::text, 0))"
    )
    if held := conn.execute("SELECT * FROM practice_accounts WHERE key = %s", (key,)).fetchone():
        return held
    if named(conn, name):
        raise CannotDo(f"you already have a practice account called {name}", "name_taken")
    row = conn.execute(
        "INSERT INTO practice_accounts (tenant_id, key, name, market, kind, opening_cash, "
        "opened_on) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s) RETURNING *",
        (key, name, market, kind, paise(money), day),
    ).fetchone()
    book_cash(conn, row["id"], day, "opening", row["opening_cash"], day, f"{row['id']}:opening")
    return row


def is_replay(account: dict) -> bool:
    """Whether it goes through days that have been. Such a result is never evidence that a strategy
    works: whoever looks for evidence asks this, or for the kind `forward`."""
    return account["kind"] == "replay"


def named(conn: psycopg.Connection, name: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM practice_accounts WHERE lower(name) = lower(%s)", (" ".join(name.split()),)
    ).fetchone()


def listed(conn: psycopg.Connection, kind: Kind | None = None) -> list[dict]:
    """The accounts that are not closed, oldest first."""
    return conn.execute(
        "SELECT * FROM practice_accounts WHERE NOT is_closed "
        "AND (%(kind)s::text IS NULL OR kind = %(kind)s) ORDER BY at, name",
        {"kind": kind},
    ).fetchall()


def locked(conn: psycopg.Connection, account_id: UUID) -> dict:
    """The account, which nobody else changes until this transaction ends. Code that also asks the
    kill switch asks it first: in the other order two programs could wait for each other."""
    row = conn.execute(
        "SELECT * FROM practice_accounts WHERE id = %s FOR UPDATE", (account_id,)
    ).fetchone()
    if row is None:
        raise CannotDo("there is no such practice account", "not_found", "missing")
    return row


def last_day(conn: psycopg.Connection, account_id: UUID) -> date | None:
    """The newest market day that is finished for this account."""
    return conn.execute(
        "SELECT max(day) AS day FROM practice_days WHERE account_id = %s", (account_id,)
    ).fetchone()["day"]


def book_cash(
    conn: psycopg.Connection, account_id: UUID, day: date, kind: str, amount: Decimal,
    usable_from: date, key: str, **about: object,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO practice_cash (tenant_id, account_id, day, kind, amount, usable_from, key, "
        "about) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s)",
        (account_id, day, kind, amount, usable_from, key, Jsonb(about)),
    )


# What is in it


def book(conn: psycopg.Connection, account_id: UUID, on: date | None = None) -> Book:
    """The account as `quant.book` keeps it, played through again from its records up to and
    including `on`. `last` of a share is its last purchase price until somebody shows a close."""
    asked = {"id": account_id, "on": on}
    until = "account_id = %(id)s AND (%(on)s::date IS NULL OR {} <= %(on)s)"
    cash = {
        r["key"]: r for r in conn.execute(
            f"SELECT * FROM practice_cash WHERE {until.format('day')} ORDER BY id", asked)
    }  # fmt: skip
    # A split that became known late still stands on its own day: later fills are in new shares.
    actions = conn.execute(
        f"SELECT * FROM practice_actions WHERE {until.format('ex_day')} "
        "ORDER BY ex_day, kind <> 'dividend', id", asked,
    ).fetchall()  # fmt: skip
    fills = conn.execute(
        "SELECT f.*, o.symbol, o.side, o.made_from AS made_from_order "
        "FROM practice_fills f JOIN practice_orders o "
        f"ON o.id = f.order_id WHERE {until.format('f.day')} ORDER BY f.day, f.id", asked,
    ).fetchall()  # fmt: skip
    made = Book(sum((r["amount"] for r in cash.values() if r["kind"] in _BY_HAND), NOTHING))
    events = [*((a["ex_day"], 0, a) for a in actions), *((f["day"], 1, f) for f in fills)]
    for day, is_fill, row in sorted(events, key=lambda e: e[:2]):
        if not is_fill:
            _act(made, row, cash.get(f"{row['key']}:paid"))
        elif row["side"] == "buy":
            made.buy(row["symbol"], row["quantity"], row["price"], row["charges_total"], day)
        else:
            paid = cash[f"{row['order_id']}:{day}:sell"]["usable_from"]
            made.sell(row["symbol"], row["quantity"], row["price"], row["charges_total"], day, paid)
    return made


def _act(made: Book, action: dict, paid: dict | None) -> None:
    symbol = action["symbol"]
    if symbol not in made.held:
        return
    if action["kind"] == "dividend":
        # For the shares it was paid on. A split that became known later makes them more today.
        made.dividend(symbol, action["value"], paid["about"]["shares"])
    elif action["kind"] in SHARES_CHANGE:
        if paid:
            made.held[symbol].last = exact(paid["about"]["last_close"])
        made.split(symbol, float(action["value"]), action["ex_day"])


def held(
    conn: psycopg.Connection, account_id: UUID, on: date | None = None
) -> dict[str, Decimal]:  # fmt: skip
    """Shares by symbol at the end of `on`, or of the newest finished day."""
    made = book(conn, account_id, on)
    return {s: Decimal(p.quantity) for s, p in sorted(made.held.items())}


def cash(conn: psycopg.Connection, account_id: UUID, on: date) -> tuple[Decimal, Decimal]:
    """All the money there is on that day, and the part of it that can buy something then."""
    row = conn.execute(
        "SELECT COALESCE(sum(amount), 0) AS every, "
        "COALESCE(sum(amount) FILTER (WHERE usable_from <= %(on)s), 0) AS usable, "
        # A sum loses the sources of its rows, so they are named beside it.
        "(SELECT jsonb_agg(DISTINCT one) FROM practice_cash c, "
        "jsonb_array_elements(c.made_from) one "
        "WHERE c.account_id = %(id)s AND c.day <= %(on)s) AS made_from "
        "FROM practice_cash WHERE account_id = %(id)s AND day <= %(on)s",
        {"id": account_id, "on": on},
    ).fetchone()
    return row["every"], row["usable"]


def value(
    conn: psycopg.Connection, account_id: UUID, day: date, closes: Mapping[str, Number]
) -> Decimal:  # fmt: skip
    """Money and shares together. `closes` must have a real price of every share that is held."""
    shares = held(conn, account_id, day)
    if missing := sorted(shares.keys() - closes.keys()):
        raise ValueError(f"there is no price of {', '.join(missing)}")
    return cash(conn, account_id, day)[0] + sum(
        (n * exact(closes[s]) for s, n in shares.items()), NOTHING
    )

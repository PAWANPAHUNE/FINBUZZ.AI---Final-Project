"""Practice accounts on made-up prices, with a clock that the test sets. Nothing here is real."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg

from finbuzz.core.db import Database
from finbuzz.data.contracts import Bar
from finbuzz.quant.fills import Order
from finbuzz.quant.practice import account, day, orders, seen
from finbuzz.services import saving

from .fake_data import ALL_RIGHTS, FakeData, weekdays
from .quant_help import context, set_rates

DAYS = weekdays(date(2026, 6, 1), 30)
"""Monday 1 June 2026 and the weekdays after it. The test's own holidays, none by default."""
MORNING, EVENING = time(8, 0), time(18, 0)
FREE = {"decision": "GO", "costs": {"broker": {"flat": 0}, "slippage_bps": 0}}
Row = tuple[float, ...] | None


def set_clock(monkeypatch, on: date, at: time = EVENING) -> None:
    """The time in the market's own zone, for everything that asks `saving.now`. A replay stands
    at its own evening whatever this says."""
    monkeypatch.setattr(
        saving, "clock", lambda market: datetime.combine(on, at, saving.ZONES[market])
    )


def allow(settings, tenant_id: UUID, reason: str = "all is well") -> None:
    """A person allows orders. The test signs in to the database as the web app does."""
    web = Database(settings.app_url)
    web.open()
    try:
        with web.space(tenant_id) as conn:
            conn.execute(
                "INSERT INTO risk_switch (tenant_id, key, stopped, reason) "
                "VALUES (current_tenant(), %s, false, %s)", (uuid4().hex, reason),
            )  # fmt: skip
    finally:
        web.close()


def market(rows: dict[str, Sequence[Row]], *, start: int = 0, rights=ALL_RIGHTS,
           today: date | None = None, free: bool = True, land: str = "IN") -> FakeData:  # fmt: skip
    """`rows`: for each share open, high, low, close and, if it matters, the volume of each day
    from DAYS[start] on. None is a day on which it did not trade."""
    fake = FakeData(today=today or DAYS[-1], rights=rights)
    for symbol, held in rows.items():
        made = [Bar(day=DAYS[start + n], open=r[0], high=r[1], low=r[2], close=r[3],
                    volume=r[4] if len(r) > 4 else 1_000_000)
                for n, r in enumerate(held) if r]  # fmt: skip
        fake.bars_of(symbol, made, land)
    if land == "IN":
        set_rates(fake)
        if free:
            for name in list(fake._rules):
                fake._rules[name] = []
                fake.set_rule(name, 0)
    fake.set_rule("tick.equity", [[None, 0.05]])
    return fake


def flat(price: float, days: int = 30, volume: float = 1_000_000) -> list[Row]:
    """One price for ever, with a small range, so that no day looks locked."""
    return [(price, price + 0.5, price - 0.5, price, volume)] * days


def opened(conn: psycopg.Connection, cash: object = 100_000, name: str = "Main", kind: str = "own",
           land: str = "IN") -> UUID:  # fmt: skip
    return account.open_account(conn, uuid4().hex, name, land, kind, cash)["id"]


def order(
    symbol: str = "ONE", side: str = "buy", quantity: int = 10, kind: str = "market",
    first: int = 1, last: int | None = None, key: str = "", **price: object,
) -> Order:  # fmt: skip
    """`first` and `last` are places in DAYS."""
    return Order(
        key or uuid4().hex, symbol, side, quantity, kind,
        Decimal(str(price["limit"])) if "limit" in price else None,
        Decimal(str(price["stop"])) if "stop" in price else None,
        DAYS[first], DAYS[first if last is None else last],
    )  # fmt: skip


def put(conn, account_id: UUID, wish: Order, gate: dict = FREE, **more) -> dict:
    return orders.place(conn, account_id, wish, segment="delivery", gate=gate, **more)


def work(db, tenant_id: UUID, account_id: UUID, fake: FakeData, n: int, conn=None) -> dict:
    """Works DAYS[n] as the service does: reads first, then one transaction."""
    ctx, on = context(fake), DAYS[n]
    with db.space(tenant_id) as own:
        needed = day.needed(own, account_id, on)
        land = own.execute("SELECT market FROM practice_accounts WHERE id = %s",
                           (account_id,)).fetchone()["market"]  # fmt: skip
    found = seen.read(ctx, land, needed, [on], seen.finished(land))[on]
    if conn is not None:
        return day.work(ctx, conn, account_id, on, found)
    with db.space(tenant_id) as own:
        return day.work(ctx, own, account_id, on, found)


def records(conn: psycopg.Connection) -> dict[str, list[tuple]]:
    """All that an account wrote, without ids and times that differ from run to run."""
    return {
        "orders": _rows(conn, "SELECT key, state, reason FROM practice_orders ORDER BY key"),
        "fills": _rows(conn, "SELECT o.key, f.day, f.quantity, f.price, f.charges_total "
                       "FROM practice_fills f JOIN practice_orders o ON o.id = f.order_id "
                       "ORDER BY f.id"),
        "cash": _rows(conn, "SELECT day, kind, amount, usable_from FROM practice_cash ORDER BY id"),
        "actions": _rows(conn, "SELECT symbol, ex_day, kind, value FROM practice_actions "
                         "ORDER BY id"),
        "days": _rows(conn, "SELECT day, value, cash FROM practice_days ORDER BY day"),
    }  # fmt: skip


def _rows(conn, query: str) -> list[tuple]:
    return [tuple(r.values()) for r in conn.execute(query)]


class Breaks:
    """A connection that fails right after its n-th statement, as when the Mac loses its power."""

    class Off(Exception):
        pass

    def __init__(self, conn: psycopg.Connection, after: int) -> None:
        self._conn, self.left = conn, after

    def execute(self, *asked):
        found = self._conn.execute(*asked)
        self.left -= 1
        if self.left == 0:
            raise self.Off
        return found

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

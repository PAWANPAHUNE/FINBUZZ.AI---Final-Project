"""A practice account that goes through days that have been, one after the other.

Its "today" is the evening of its last finished day. `evening` opens the door of `past` for as long
as something is worked out: the data and the clock then know that evening and nothing after it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.data.order import over
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice.past import Hidden, Past, Share
from finbuzz.services import saving
from finbuzz.services.kit import CannotDo, Context

AT = time(20)
"""After the last market has closed and its prices are final, in the market's own time."""
MADE_UP = date(2100, 1, 4)
"""A Monday. The first evening of a hidden replay lies in this week, whenever it really was."""
WEEK = timedelta(7)


@dataclass(frozen=True)
class Replay:
    account_id: UUID
    market: str
    first_day: date
    """The real one."""
    is_hidden: bool = False
    shift: timedelta = timedelta(0)
    shares: dict[str, Share] = field(default_factory=dict)
    ended_at: datetime | None = None

    def real(self, shown: date) -> date:
        return shown - self.shift

    @property
    def begins(self) -> date:
        """The first day as the person sees it."""
        return self.first_day + self.shift


def hiding(day: date) -> timedelta:
    """How far the days of a hidden replay are moved: whole weeks."""
    return (MADE_UP - (day - timedelta(day.weekday()))) // WEEK * WEEK


def save(conn: psycopg.Connection, held: Replay) -> None:
    conn.execute(
        "INSERT INTO practice_replays (tenant_id, account_id, first_day, is_hidden, shift_days, "
        "shares) VALUES (current_tenant(), %s, %s, %s, %s, %s)",
        (held.account_id, held.first_day, held.is_hidden, held.shift.days,
         Jsonb({letter: s._asdict() for letter, s in held.shares.items()})),
    )  # fmt: skip


def of(conn: psycopg.Connection, account: dict) -> Replay | None:
    """None for an account of the present."""
    if not accounts.is_replay(account):
        return None
    row = conn.execute(
        "SELECT * FROM practice_replays WHERE account_id = %s", (account["id"],)
    ).fetchone()
    return Replay(
        account["id"], account["market"], row["first_day"], row["is_hidden"],
        timedelta(row["shift_days"]), {s: Share(**held) for s, held in row["shares"].items()},
        row["ended_at"],
    )  # fmt: skip


def end(conn: psycopg.Connection, account_id: UUID) -> None:
    """Twice is once. What still waits ends, and a hidden replay may be told."""
    if accounts.locked(conn, account_id)["is_closed"]:
        return
    why = "the replay ended"
    for table, states in (("practice_orders", ["open", "partly"]),
                          ("practice_tickets", ["waiting", "asked"])):  # fmt: skip
        conn.execute(
            f"UPDATE {table} SET state = 'cancelled', reason = %s "
            "WHERE account_id = %s AND state = ANY(%s)", (why, account_id, states),
        )  # fmt: skip
    conn.execute("UPDATE practice_replays SET ended_at = now() WHERE account_id = %s",
                 (account_id,))  # fmt: skip
    conn.execute("UPDATE practice_accounts SET is_closed = true WHERE id = %s", (account_id,))


def newest_real(market: str) -> date:
    """The newest day that is over in truth. A replay goes no further."""
    return over(market, saving.clock(market))


@contextmanager
def evening(ctx: Context, held: Replay | None, shown: date | None) -> Iterator[None]:
    """Inside, `ctx.data` and `saving.now` stand at the evening of `shown`, a day as the person
    sees it. For an account of the present nothing changes."""
    if held is None:
        yield
        return
    if shown is None:
        raise RuntimeError("a replay without a finished day has no evening")
    if held.real(shown) > newest_real(held.market):
        raise CannotDo("the replay has reached the present", "present")
    tracked, real = ctx._tracked, ctx.data._data
    if isinstance(real, (Past, Hidden)):
        raise RuntimeError("this already happens on an evening of a replay")
    past = Past(real, held.real(shown))
    tracked._data = Hidden(past, held.shift, held.shares) if held.is_hidden else past
    try:
        with saving.at_evening(datetime.combine(shown, AT, saving.ZONES[held.market])):
            yield
    finally:
        tracked._data = real

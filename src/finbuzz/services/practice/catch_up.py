"""Bring a practice account up to date: every market day it has missed, oldest first.

Each day is one transaction, so a computer that stops in the middle has finished whole days only.
A day whose prices have not come yet stops the work there. It is never skipped.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Annotated, NamedTuple
from uuid import UUID

import psycopg
from pydantic import Field

from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import day as days
from finbuzz.quant.practice import orders, seen
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.practice import shown, ticket
from finbuzz.services.practice.account import ACCOUNT, chosen
from finbuzz.services.practice.shown import ABOUT, HOW_FILLED, VIRTUAL, number
from finbuzz.services.risk import switch
from finbuzz.services.risk.common import MONEY
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import many, show

REAL_MOVES = Field(
    [], description="Only when it asks: shares whose price really jumped that much and had no split"
)
GONE = Field(
    [], description="Only when it waits for ever: shares that are not traded any more. Their last "
    "known price stays"
)  # fmt: skip
Names = Annotated[list[Symbol], Field(max_length=50)]


class CatchUpInput(Given):
    account: str = ACCOUNT
    real_moves: Names = REAL_MOVES
    gone: Names = GONE


@capability(
    id="practice.catch_up", title="Bring the practice account up to date",
    does="Works every market day since the last time: fills orders at the prices of the day, "
         "counts charges, dividends and splits, and looks at your tickets",
    items=("X-EM-3", "X-AT-013", "N-16", "N-52", "X-WF-09"), writes=True,
    example={"account": "Main"}, **ABOUT,
)  # fmt: skip
def catch_up(ctx: Context, given: CatchUpInput) -> Answer:
    plan = ctx.step("days", lambda: _plan(ctx, given.account))
    ctx.own("your practice account")
    work = Work(ctx, plan, given.real_moves, given.gone)
    done, halt = [], ("", "")
    for day in work.days:
        found = work.one(day)
        if found["why"]:
            halt = (found["why"], found["code"])
            break
        done.append(found)
    with ctx.space() as conn:
        account = accounts.locked(conn, UUID(plan["account"]))
        last = accounts.last_day(conn, account["id"])
    looked = ticket.after(ctx, account, last) if account["kind"] == "own" else []
    return _answer(ctx, account, done, halt, looked)


def _plan(ctx: Context, name: str) -> dict:
    with ctx.space() as conn:
        account = chosen(conn, name)
        if accounts.is_replay(account):
            raise CannotDo(f"{account['name']} is a replay of days that have been, so it is never "
                           "late. Go to its next day instead", "wrong_account")  # fmt: skip
        since = accounts.last_day(conn, account["id"]) or account["opened_on"]
    until = seen.finished(account["market"])
    sessions = ctx.data.trading_days(since, until, market=account["market"]) \
        if until >= since else []  # fmt: skip
    with ctx.space() as conn:
        missed = days.missed(conn, account["id"], sessions)
    return {"account": account["id"], "days": missed, "until": until}


class Work:
    """The days of one run. Prices are read before a transaction begins, for all days at once, and
    again when a share came new in between. In a replay (`past`) each day is read on its own
    evening, when nobody knows the next one."""

    def __init__(
        self, ctx: Context, plan: dict, real_moves: list[str], gone: list[str], past: bool = False
    ) -> None:
        self.days = [date.fromisoformat(d) for d in plan["days"]]
        self._ctx, self._id, self._past = ctx, UUID(plan["account"]), past
        self._real, self._gone = set(real_moves), set(gone)
        self._until = date.fromisoformat(plan["until"])
        self._seen: dict[date, seen.Seen] = {}

    def one(self, day: date, more: Callable[[seen.Seen], dict] = lambda _: {}) -> dict:
        """The finished day, or `why` it cannot be worked yet. Safe to do twice: a finished day
        gives its row back. One saved step, so nothing is worked on prices nobody looked at.
        `more`: what else to say about that day."""
        self._ctx.progress("Working a market day")

        def once() -> dict:
            here, needed = self._see(day)
            halt = self._halt(day, here, needed)
            if halt["why"]:
                return halt
            with self._ctx.space() as conn:
                row = _work(self._ctx, conn, self._id, day, here)
            jumped = [s for s in needed if s in here.doubts]
            return {**saving.readable(row), "why": "", "code": "", "jumped": jumped, **more(here)}

        done = self._ctx.step(f"market day {day}", once)
        # Your word was about the first jump. One after it is asked about again.
        self._real -= {*done.get("jumped", ())}
        return done

    def _see(self, day: date) -> tuple[seen.Seen, list[str]]:
        with self._ctx.space() as conn:
            market = accounts.locked(conn, self._id)["market"]
            needed = days.needed(conn, self._id, day)
            now = {*days.watched(conn, self._id, day)}
            later = days.watched(conn, self._id, day if self._past else self.days[-1])
        if day not in self._seen or not now <= self._seen[day].asked:
            left = [day] if self._past else [d for d in self.days if d >= day]
            until = day if self._past else self._until
            self._seen |= seen.read(self._ctx, market, {*now, *later}, left, until, self._past)
        return self._seen[day], needed

    def _halt(self, day: date, here: seen.Seen, needed: list[str]) -> dict:
        waits = [f"{s}: {here.waits[s]}" for s in needed if s in here.waits and s not in self._gone]
        if waits:
            return {
                "why": f"the prices of {shown.on(day)} are not all there yet. {'; '.join(waits)}",
                "code": "prices_not_there",
                "names": [s for s in needed if s in here.waits and s not in self._gone],
            }
        jumped = [f"{s}: {here.doubts[s].rstrip('.')}" for s in needed
                  if s in here.doubts and s not in self._real]  # fmt: skip
        if jumped:
            return {
                "why": f"on {shown.on(day)} a price jumped as with a split, and no source "
                f"names one that fits. {'; '.join(jumped)}. Try again later, or name "
                "the share under real moves if there was none",
                "code": "unnamed_split",
                "names": [s for s in needed if s in here.doubts and s not in self._real],
            }
        return {"why": "", "code": ""}


def _work(ctx: Context, conn: psycopg.Connection, id_: UUID, day: date, here: seen.Seen) -> dict:
    switch.orders_allowed(conn)  # Its lock comes before that of the account, as everywhere.
    accounts.locked(conn, id_)
    before = [o["id"] for o in orders.waiting(conn, id_)]
    row = days.work(ctx, conn, id_, day, here)
    ended = conn.execute(
        f"SELECT o.*, {orders.GOT} FROM practice_orders o "
        "WHERE o.id = ANY(%s) AND o.first_day <= %s ORDER BY o.placed_at", (before, day),
    ).fetchall()  # fmt: skip
    return {**row, "orders": ended, "notes": list(here.notes)}


# What is told


def _answer(
    ctx: Context, account: dict, done: list[dict], halt: tuple[str, str], looked: list[dict]
) -> Answer:  # fmt: skip
    """`halt`: why it stopped before a day, and the code of that reason. Empty when it did not."""
    stopped, code = halt
    told = tell(ctx, account, done, looked)
    return told.answer.model_copy(update={
        "headline": _headline(account, done, stopped, told.last, told.filled, told.without),
        "data": {**told.answer.data, "stopped": stopped},
        "status": "partial" if stopped else "ok", "reason_code": code,
    })  # fmt: skip


class Told(NamedTuple):
    """The answer without its headline, and what a headline is made of."""

    answer: Answer
    last: dict | None
    filled: int
    """Orders that got shares."""
    without: int


def tell(ctx: Context, account: dict, done: list[dict], looked: list[dict]) -> Told:
    """What the days that were worked now did to the account."""
    market, money = account["market"], MONEY[account["market"]]
    with ctx.space() as conn:
        filled = _fills(conn, account["id"], [date.fromisoformat(d["day"]) for d in done])
        booked = _booked(conn, account["id"], [date.fromisoformat(d["day"]) for d in done])
        last = conn.execute(
            "SELECT * FROM practice_days WHERE account_id = %s ORDER BY day DESC LIMIT 1",
            (account["id"],),
        ).fetchone()
        shown.sources(ctx, conn, account["id"])
    touched = {o["id"]: o for d in done for o in d["orders"]}
    without = [o for o in touched.values() if o["state"] in ("cancelled", "lapsed")]
    told = dict.fromkeys(t for d in done for t in (*d["told"], *d["notes"]))
    answer = Answer(
        headline="",
        facts=[
            Fact(label="Market days worked now", value=len(done)),
            Fact(label="Finished up to", value=last and last["day"]),
            Fact(label="Money and shares", value=number(last and last["value"]), unit=money,
                 how="at the closes of that day"),
            Fact(label="Money", value=number(last and last["cash"]), unit=money),
        ],
        tables=[t for t in (
            shown.fills(filled, market), shown.charges(filled, market),
            shown.orders("What became of your orders", list(touched.values()), market),
            Table(title="Dividends and parts of a share", columns=["Day", "Symbol", "Money"],
                  units=["", "", money],
                  rows=[[r["day"], r["about"]["symbol"], number(r["amount"])] for r in booked]),
            shown.tickets(looked, market),
        ) if t.rows],
        notes=[VIRTUAL, *told, HOW_FILLED],
        data={"account": account["id"], "name": account["name"],
              "days": [d["day"] for d in done],
              "fills": [saving.readable({k: v for k, v in f.items() if k != "about"})
                        for f in filled]},
        as_of=last and last["day"], market=market,
    )  # fmt: skip
    return Told(answer, last, len({f["order_id"] for f in filled}),
                len([o for o in without if not o["done"]]))  # fmt: skip


def _fills(conn: psycopg.Connection, id_: UUID, on: list[date]) -> list[dict]:
    return conn.execute(
        "SELECT f.*, o.symbol, o.side, o.made_from AS made_from_order "
        "FROM practice_fills f JOIN practice_orders o "
        "ON o.id = f.order_id WHERE o.account_id = %s AND f.day = ANY(%s) ORDER BY f.id", (id_, on),
    ).fetchall()  # fmt: skip


def _booked(conn: psycopg.Connection, id_: UUID, on: list[date]) -> list[dict]:
    return conn.execute(
        "SELECT day, amount, about, made_from FROM practice_cash WHERE account_id = %s "
        "AND day = ANY(%s) AND about ? 'symbol' ORDER BY id", (id_, on),
    ).fetchall()  # fmt: skip


def _headline(account: dict, done: list[dict], stopped: str, last: dict | None,
              filled: int, without: int) -> str:  # fmt: skip
    name = account["name"]
    if stopped:
        rest = f"{many(len(done), 'market day')} worked, and then it stopped: " if done else ""
        return f"{name} is not up to date. {rest}{stopped}."
    if not done:
        upto = shown.on(last["day"]) if last else ""
        return (f"{name} is up to date: every market day until {upto} is finished." if last else
                f"{name} is up to date: no market day is over since it was opened.")  # fmt: skip
    worth = show(last["value"], MONEY[account["market"]])
    return (f"{name} is up to date after {many(len(done), 'market day')}. "
            f"{shown.what_happened(filled, without)}. It is worth {worth} at the close of "
            f"{shown.on(last['day'])}.")  # fmt: skip

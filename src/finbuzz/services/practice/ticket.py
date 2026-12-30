"""Conditional tickets: "buy 10 TCS when its close is above its 50-day average"."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Self
from uuid import UUID

import psycopg
from pydantic import AfterValidator, Field, StringConstraints, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.models.contracts import Paused
from finbuzz.quant.fills import Order
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import ticket as tickets
from finbuzz.quant.practice.seen import finished
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.practice import shown
from finbuzz.services.practice.account import ACCOUNT, chosen, coming, costs_now
from finbuzz.services.practice.evening import stand
from finbuzz.services.practice.order import (
    MOST_SHARES,
    Kind,
    Side,
    name_of,
    on_step,
    priced,
)
from finbuzz.services.practice.shown import ABOUT, VIRTUAL
from finbuzz.services.risk.common import Positive
from finbuzz.services.theses.store import Symbol

LONGEST = 400
GRACE = timedelta(7)
"""So long after its last day a ticket is kept while a price that it needs may still come."""
NOT_CHECKED = (
    "This order has not been through the check before a trade, because a ticket names no price at "
    "which you would give up. Do that check first if you want it"
)


class TicketInput(Given):
    symbol: Symbol = Field(description="Exchange symbol of a share or ETF, such as TCS")
    side: Side = Field(description="buy, or sell shares that the account will hold then")
    quantity: int = Field(gt=0, le=MOST_SHARES, description="Number of shares")
    condition: Annotated[
        str, StringConstraints(min_length=1, max_length=LONGEST), AfterValidator(tickets.readable)
    ] = Field(
        description="When it counts, read after each close, such as close > sma(close, 50) for "
        "above its 50-day average"
    )
    until: date | None = Field(
        None, description="Last day on which it is looked at. Left out, until you cancel it"
    )
    kind: Kind = Field(
        "market", description="market: at the next opening. limit or stop: at your price"
    )
    price: Positive | None = Field(None, description="Your price, for a limit or stop order only")
    account: str = ACCOUNT

    @model_validator(mode="after")
    def _fits(self) -> Self:
        priced(self.kind, self.price)
        return self


@capability(
    id="practice.ticket", title="Order with a condition",
    does="Looks at the closes of a share whenever the account is brought up to date. On the first "
         "one on which your condition holds it asks you, and only your yes places the order",
    items=("N-52",), writes=True,
    example={"symbol": "TCS", "side": "buy", "quantity": 10,
             "condition": "close > sma(close, 50)"}, **ABOUT,
)  # fmt: skip
def write(ctx: Context, given: TicketInput) -> Answer:
    with ctx.space() as conn:
        at = stand(conn, chosen(conn, given.account, own=True))
    ctx.own("your practice account")
    with at.evening(ctx):
        return at.marked(_write(ctx, given, at.account))


def _write(ctx: Context, given: TicketInput, account: dict) -> Answer:
    with ctx.space() as conn:
        held = accounts.held(conn, account["id"])
    market = account["market"]
    if given.price is not None:
        on_step(ctx, market, given.price)
    plan = ctx.step("share", lambda: _plan(ctx, given, market, held))
    first = date.fromisoformat(plan["from"])
    if given.until and given.until < first:
        raise CannotDo(f"the next close that can be looked at is of {shown.on(first)}, so the last "
                       "day must not lie before it", "bad_day")  # fmt: skip
    # Now, and not on the first day it matters: a condition that nobody can work out is refused.
    now = look(ctx, market, plan["symbol"], given.condition, [date.fromisoformat(plan["last"])])
    if now["gap"]:
        raise CannotDo(f"nobody can say when this holds: {now['gap']}", "no_prices", "missing")
    order = Order(
        "", plan["symbol"], given.side, given.quantity, given.kind,
        given.price if given.kind == "limit" else None,
        given.price if given.kind == "stop" else None, first, given.until or date.max,
    )  # fmt: skip
    row = saving.save(ctx, "ticket", lambda conn, key: tickets.save(
        conn, account["id"], key, given.condition, order))  # fmt: skip
    return _written(row, market, plan["last"], now)


def _plan(ctx: Context, given: TicketInput, market: str, held: dict) -> dict:
    """The name of the share, the last close there is, and the first one that will count."""
    over = finished(market)
    ago = ctx.data.trading_days(over - shown.RECENT, over, market=market)
    if not ago:
        raise CannotDo("no market day of the last weeks is known", "no_holiday_list", "missing")
    return {"symbol": name_of(ctx, given.symbol, market, held), "last": ago[-1],
            "from": _next_close(ctx, market, over)}  # fmt: skip


def _next_close(ctx: Context, market: str, over: date) -> date:
    for days in (4, 14):
        if found := ctx.data.trading_days(over + timedelta(1), over + timedelta(days),
                                          market=market):  # fmt: skip
            return found[0]
    raise CannotDo("the next market day is not known", "no_holiday_list", "missing")


def look(ctx: Context, market: str, symbol: str, condition: str, days: list[date]) -> dict:
    """The first of the days on whose close it held, and why that cannot be said."""

    def once() -> dict:
        try:
            found = tickets.look(ctx, market, symbol, condition, days)
        except (CannotDo, DataGap) as gap:
            return {"first": None, "now": False, "unsure": "", "gap": gap.reason.rstrip(".")}
        return {"first": found.first, "now": found.now, "unsure": found.unsure, "gap": ""}

    return ctx.step("condition", once)


def _written(row: dict, market: str, last: str, now: dict) -> Answer:
    words, notes = shown.in_words(row["condition"], market), [VIRTUAL]
    if now["unsure"]:
        notes.append(f"It could not be worked out for the last close: {now['unsure']}. It counts "
                     "as not holding until that changes.")  # fmt: skip
    if now["now"]:
        notes.append(f"It already held on the close of {shown.on(last)}. That one does not count: "
                     "you are asked when it holds on a later one.")  # fmt: skip
    notes.append("Bringing the account up to date looks at the ticket. You are asked once, on the "
                 "first close on which it holds.")  # fmt: skip
    return Answer(
        headline=f"Saved: when {words}, Finbuzz asks you whether to {shown.wish(row, market)}. "
                 f"The first close that counts is of {shown.on(row['from_day'])}.",
        facts=[Fact(label="Number", value=shown.short(row["id"]), how=shown.NAMES_IT),
               Fact(label="It holds on the last close",
                    value="not known" if now["unsure"] else now["now"])],
        tables=[Table(title="Ticket", columns=["When", "As you wrote it", "Then", "Until"],
                      rows=[[words, row["condition"], shown.wish(row, market),
                             row["ends_on"] or "you cancel it"]])],
        notes=notes, data={"ticket": row}, market=market,
    )  # fmt: skip


# After the days were brought up to date


def after(ctx: Context, account: dict, done: date | None) -> list[dict]:
    """Looks at the tickets of the account up to the finished day `done`, asks a person about each
    that holds now, and does what a person has answered. The rows of all it touched.

    Raises Paused while a question of this run is open: the yes then goes on with this run.
    """
    with ctx.space() as conn:
        open_ones = tickets.listed(conn, account["id"])
    asked_for = ctx.step("tickets", lambda: {"ids": [t["id"] for t in open_ones]})["ids"]
    unsure = {id_: _look_at(ctx, account, UUID(id_), done) for id_ in asked_for} if done else {}
    rows = _settle(ctx, account, asked_for)
    for row in rows:
        if row["state"] == "waiting" and (why := unsure.get(f"{row['id']}")):
            row["reason"] = f"not known on the last close: {why}"
    return rows


def _look_at(ctx: Context, account: dict, id_: UUID, done: date) -> str:
    """Why nobody can say whether its condition holds, or nothing."""
    market = account["market"]

    def look_and_ask() -> dict:
        with ctx.space() as conn:
            row = _row(conn, id_)
        until = min(done, row["ends_on"] or done)
        if row["state"] != "waiting" or until < row["from_day"]:
            return {}
        days = ctx.data.trading_days(row["from_day"], until, market=market)
        found = look(ctx, market, row["symbol"], row["condition"], days) if days else None
        if found is None:
            return {}
        with ctx.space() as conn:
            if found["first"]:
                on = date.fromisoformat(found["first"])
                tickets.ask(conn, id_, on, _question(row, account, on, days[-1], found),
                            ctx.run.id)  # fmt: skip
            elif not (why := found["gap"] or found["unsure"]) or done - until > GRACE:
                tickets.lapse(conn, id_, done, why)
        return found

    found = ctx.step(f"ticket {id_}", look_and_ask)
    return found.get("gap") or found.get("unsure") or ""


def _question(row: dict, account: dict, held_on: date, last: date, found: dict) -> str:
    market = account["market"]
    if held_on == last:
        when = f"held on the last close, {shown.on(last)}"
    else:
        still = "still holds" if found["now"] else \
            "can no longer be worked out" if found["unsure"] else "no longer holds"  # fmt: skip
        when = f"held on {shown.on(held_on)} for the first time and {still} on {shown.on(last)}"
    return (f"Your condition for {row['symbol']} ({shown.in_words(row['condition'], market)}) "
            f"{when}. Place the practice order to {shown.wish(row, market)} in {account['name']}, "
            f"for the next market day after your yes? {NOT_CHECKED}.")  # fmt: skip


def _settle(ctx: Context, account: dict, ids: list[str]) -> list[dict]:
    """Not a saved step: after a pause it has to look again. The records say what is done."""
    waits = []
    for id_ in map(UUID, ids):
        with ctx.space() as conn:
            row = _row(conn, id_)
            said = tickets.answered(conn, row) if row["state"] == "asked" else ""
            cost, _ = costs_now(conn, account["market"])
        if not said:
            continue
        if said != "waiting":
            [first] = coming(ctx, account["market"], 1) if said == "approved" else [date.max]
            words = shown.in_words(row["condition"], account["market"])
            gate = {"decision": "YOUR_YES", "costs": cost, "ticket": f"{id_}",
                    "reason": f"Ticket: {words}"}  # fmt: skip
            with ctx.space() as conn:
                tickets.settle(conn, id_, first, first, gate)
        elif mine := _asked_by(ctx, row):
            waits.append((mine, row["symbol"]))
    if waits:
        names = ", ".join(sorted({symbol for _, symbol in waits}))
        raise Paused("approval", f"Your condition for {names} held, and Finbuzz waits for your yes "
                     "or no. The account itself is already brought up to date as far as it goes",
                     min(at for at, _ in waits))  # fmt: skip
    with ctx.space() as conn:
        return [_row(conn, UUID(id_)) for id_ in ids]


def _asked_by(ctx: Context, row: dict):
    """When the question ends, if this run asked it. A question of another run holds up only that
    one."""
    with ctx.space() as conn:
        asked = conn.execute("SELECT expires_at FROM approvals WHERE id = %s AND run_id = %s",
                             (row["approval_id"], ctx.run.id)).fetchone()  # fmt: skip
    return asked and asked["expires_at"]


def _row(conn: psycopg.Connection, id_: UUID) -> dict:
    return conn.execute("SELECT * FROM practice_tickets WHERE id = %s", (id_,)).fetchone()

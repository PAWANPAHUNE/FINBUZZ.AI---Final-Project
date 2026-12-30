"""One more market day of a replay, or several until something needs the person."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import psycopg
from pydantic import Field

from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import replay, seen
from finbuzz.quant.practice import ticket as tickets
from finbuzz.quant.practice.account import SHARES_CHANGE
from finbuzz.services.kit import Answer, CannotDo, Context, Given, capability
from finbuzz.services.practice import shown, ticket
from finbuzz.services.practice.account import chosen
from finbuzz.services.practice.catch_up import GONE, REAL_MOVES, Names, Work, tell
from finbuzz.services.practice.evening import Stand, stand
from finbuzz.services.practice.shown import ABOUT, OLDEST_RULES
from finbuzz.services.risk.common import MONEY
from finbuzz.services.words import many, show

MOST = 60
"""Market days in one call."""
QUIET = 5
"""So many market days without a price say that a share may be gone. Our choice."""
PRESENT = "it has reached the present, and no further market day is over yet"
REPLAY = Field(
    "", max_length=accounts.LONGEST_NAME,
    description="Name of the replay. Left out, your only one counts",
    json_schema_extra={"widget": "account", "of": "practice"},
)  # fmt: skip


class NextInput(Given):
    account: str = REPLAY
    days: int = Field(1, ge=1, le=MOST, description="How many market days to go on")
    until_something: bool = Field(
        False, description="Go on until something happens: a fill, an order that ends, a dividend, "
        f"a split or a ticket. At most {MOST} market days"
    )  # fmt: skip
    after: date | None = Field(
        None, description="The evening that you see. When the replay is already further, because "
        "you pressed in another window, no day is worked"
    )  # fmt: skip
    real_moves: Names = REAL_MOVES
    gone: Names = GONE


@capability(
    id="practice.next_day", title="Next day of a replay",
    does="Works the next market day of a replay with the prices of that day, or several, and stops "
         "where something needs you",
    items=("X-EM-3", "X-AT-013", "N-16", "N-52"), writes=True,
    example={"account": "Replay from 02 Mar 2020", "days": 1}, **ABOUT,
)  # fmt: skip
def next_day(ctx: Context, given: NextInput) -> Answer:
    plan = ctx.step("days", lambda: _plan(ctx, given))
    ctx.own("your practice account")
    with ctx.space() as conn:
        at = stand(conn, accounts.locked(conn, UUID(plan["account"])))
    done, looked, needs, halt = [], [], [], ("", "", [])
    work = Work(ctx, plan, given.real_moves, given.gone, past=True)
    if plan["asked"]:
        # A ticket was asked about in another run. Its yes, if there is one, counts first.
        with at.evening(ctx, date.fromisoformat(plan["from"])):
            looked = [t for t in ticket.after(ctx, at.account, None) if t["state"] == "asked"]
        if looked:
            raise CannotDo(f"Finbuzz still waits for your yes or no to the ticket for "
                           f"{looked[0]['symbol']}. Answer it first", "asked")  # fmt: skip
    for day in work.days:
        with at.evening(ctx, day):
            found = work.one(day, lambda here, day=day: _more(ctx, at.account["id"], day, here))
            if found["why"]:
                halt = (found["why"], found["code"], found["names"])
                break
            done.append(found)
            looked = ticket.after(ctx, at.account, day)
        needs = [*_ended(found["orders"]), *found["needs"], *_of_tickets(looked)]
        if needs or (given.until_something and (found["happened"] or _filled(found["orders"]))):
            break
    if not needs and not halt[0] and plan["is_short"] and len(done) == len(work.days):
        needs = [PRESENT]
    with ctx.space() as conn:
        at = stand(conn, accounts.locked(conn, at.account["id"]))
    with at.evening(ctx):
        return at.marked(_answer(ctx, at, done, needs, halt, looked))


def _plan(ctx: Context, given: NextInput) -> dict:
    with ctx.space() as conn:
        at = stand(conn, the_replay(conn, given.account))
        asked = tickets.listed(conn, at.account["id"], ("asked",))
    if at.account["is_closed"]:
        raise CannotDo(f"{at.account['name']} has ended. Open another replay to go on", "closed")
    plan = {"account": at.account["id"], "from": at.day, "until": at.day, "days": [],
            "asked": bool(asked), "is_short": False}  # fmt: skip
    if given.after and given.after != at.day:
        return {**plan, "asked": False}
    wanted = MOST if given.until_something else given.days
    newest = replay.newest_real(at.account["market"]) + at.held.shift
    last = min(at.day + timedelta(wanted * 2 + 14), newest)
    with at.evening(ctx):
        found = [] if last <= at.day else ctx.data.trading_days(
            at.day + timedelta(1), last, market=at.account["market"])  # fmt: skip
    return {**plan, "days": list(found)[:wanted], "is_short": len(found) < wanted}


def the_replay(conn: psycopg.Connection, name: str) -> dict:
    if name:
        found = chosen(conn, name)
        if not accounts.is_replay(found):
            raise CannotDo(
                f"{found['name']} is an account of the present, where nobody can go to "
                "the next day. Bring it up to date instead",
                "wrong_account",
            )
        return found
    every = accounts.listed(conn, "replay")
    if len(every) == 1:
        return every[0]
    names = ", ".join(a["name"] for a in every)
    raise CannotDo(f"say which replay you mean. You have: {names}" if every else
                   "you have no replay. Open a practice account on a day of the past first",
                   "which_account" if every else "no_account")  # fmt: skip


# What the person must know about a day


def _more(ctx: Context, id_: UUID, day: date, here: seen.Seen) -> dict:
    """What happened to the shares that are held, and what of it needs the person."""
    with ctx.space() as conn:
        book, limits = accounts.book(conn, id_, day), give_ups(conn, id_)
        market = accounts.locked(conn, id_)["market"]
        booked = conn.execute(
            "SELECT count(*) AS n FROM practice_actions WHERE account_id = %s AND ex_day = %s",
            (id_, day),
        ).fetchone()["n"]  # fmt: skip
    needs = []
    for symbol in sorted(book.held):
        bar, rows = here.bars.get(symbol), [r for r in here.rows.get(symbol, ()) if r.day <= day]
        if bar is None and rows:
            since = ctx.data.trading_days(rows[-1].day + timedelta(1), day, market=market)
            if len(since) == QUIET:
                needs.append(
                    f"{symbol} has had no price since {shown.on(rows[-1].day)}. It may "
                    "be suspended or gone; its last price counts until it trades again"
                )
        limit = limits.get(symbol)
        if bar and limit and bar.close <= limit < bar.last_close:
            needs.append(
                f"{symbol} closed at {show(bar.close, MONEY[market])}, at or below the "
                f"{show(limit, MONEY[market])} at which you wanted to give up"
            )
    return {"needs": needs, "happened": booked > 0}


def give_ups(conn: psycopg.Connection, id_: UUID) -> dict[str, Decimal]:
    """The price of the newest purchase at which the person would give up, in shares of today."""
    rows = conn.execute(
        "SELECT o.symbol, o.gate ->> 'give_up' AS price, max(f.day) AS day, "
        "o.made_from FROM practice_orders o "
        "JOIN practice_fills f ON f.order_id = o.id WHERE o.account_id = %s AND o.side = 'buy' "
        "AND o.gate ->> 'give_up' IS NOT NULL GROUP BY o.id ORDER BY max(f.day), o.placed_at",
        (id_,),
    ).fetchall()  # fmt: skip
    splits = conn.execute(
        "SELECT symbol, ex_day, value, made_from FROM practice_actions WHERE account_id = %s "
        "AND kind = ANY(%s)", (id_, list(SHARES_CHANGE)),
    ).fetchall()  # fmt: skip
    found = {}
    for row in rows:
        price = Decimal(row["price"])
        for split in splits:
            if split["symbol"] == row["symbol"] and split["ex_day"] > row["day"]:
                price /= split["value"]
        found[row["symbol"]] = price
    return found


def _ended(rows: list[dict]) -> list[str]:
    return [f"your order to {o['side']} {o['symbol']} ended: {o['reason']}"
            for o in rows if o["state"] in ("cancelled", "lapsed")]  # fmt: skip


def _filled(rows: list[dict]) -> bool:
    return any(o["state"] in ("filled", "partly") for o in rows)


def _of_tickets(looked: list[dict]) -> list[str]:
    """Those that are no longer waiting have ended on this very day."""
    says = {"placed": "held, and after your yes the order is placed",
            "refused": "held, and no order was placed: {}", "lapsed": "ended: {}",
            "asked": "held and waits for your yes or no"}  # fmt: skip
    return [f"your ticket for {t['symbol']} {says[t['state']].format(t['reason'])}"
            for t in looked if t["state"] in says]  # fmt: skip


# What is told


def _answer(
    ctx: Context, at: Stand, done: list[dict], needs: list[str], halt: tuple[str, str, list],
    looked: list[dict],
) -> Answer:  # fmt: skip
    """`halt`: why a day could not be worked, its code, and the shares that it is about."""
    stopped, code, names = halt
    told, name = tell(ctx, at.account, done, looked), at.account["name"]
    worth = show(told.last["value"], MONEY[at.account["market"]])
    if not done and not stopped:
        said = f"{needs[0]}" if needs else "the replay is already here, so no day was worked"
    else:
        what = shown.what_happened(told.filled, told.without)
        what = f"{what[0].lower()}{what[1:]}"
        said = f"{many(len(done), 'market day')} worked, {what}" if done else "no day was worked"
        why = [*needs, *([stopped] if stopped else [])]
        said += f". It stopped here: {'; '.join(why)}" if why else ""
    return told.answer.model_copy(update={
        "headline": f"{name} is worth {worth}. {said[0].upper()}{said[1:]}.",
        "notes": [*told.answer.notes, OLDEST_RULES],
        "data": {**told.answer.data, "stopped": stopped, "needs": needs, "names": names},
        "status": "partial" if stopped else "ok", "reason_code": code,
    })  # fmt: skip

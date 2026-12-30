"""Opens a replay: on a day that the person names, or on one that chance picks and hides."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from random import SystemRandom
from uuid import UUID

import psycopg

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.quant import store
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import day as days
from finbuzz.quant.practice import replay
from finbuzz.quant.practice.past import BEGINS_AT, Hidden, Past, Share
from finbuzz.quant.practice.replay import Replay
from finbuzz.quant.practice.seen import Seen
from finbuzz.services import saving
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.practice.shown import on
from finbuzz.services.risk.common import INDEX

NOBODY = UUID(int=0)
OLDEST = date(2000, 1, 1)
LEARNS = 120
"""Market days that must have been after the first evening of a hidden replay."""
LOOKS_BACK = 260
"""And before it, so that an average of 200 days can be worked out."""
YEAR = timedelta(400)
SHARES, FEWEST, TRIES = 8, 4, 10
LETTERS = "ABCDEFGH"
NOT_FOUND = "no evening of the past was found for which there are enough prices"


def named(ctx: Context, market: str, day: date) -> Replay:
    """Refuses a day that was no market day, or for which there are no prices."""

    def look() -> dict:
        newest = replay.newest_real(market)
        if day >= newest:
            raise CannotDo("a replay begins on a day of the past, and at least one more market day "
                           "must be over since", "bad_day")  # fmt: skip
        sessions = ctx.data.trading_days(day, min(day + timedelta(14), newest), market=market)
        if not sessions or sessions[0] != day:
            more = f". The next one was {on(sessions[0])}" if sessions else ""
            raise CannotDo(f"{on(day)} was no market day{more}", "bad_day")
        if len(sessions) < 2:
            raise CannotDo("no market day is over since that day", "bad_day")
        index = INDEX[market]
        try:
            held = ctx.data.bars(index, day - timedelta(10), day, market=market, known_on=day)
        except DataGap as gap:
            raise CannotDo(f"there are no prices of that time: {gap.reason.rstrip('.')}",
                           "no_prices", "missing") from None  # fmt: skip
        return {"day": held.last.day}

    if date.fromisoformat(ctx.step("first day", look)["day"]) != day:
        raise CannotDo(f"there is no price of {INDEX[market]} on {on(day)}", "no_prices", "missing")
    return Replay(NOBODY, market, day)


def by_chance(ctx: Context, market: str) -> Replay:
    """Which day and which shares it is must not be read anywhere: not in the steps of the run, and
    not in its sources. So this is no saved step, and a run that starts again picks anew."""
    if market != "IN":
        raise CannotDo("which shares were in an American index on a past day is not known from any "
                       "free source here, so only India can surprise you", "no_members",
                       "missing")  # fmt: skip
    ctx.progress("Picking an evening of the past by chance")
    chance, index, data = SystemRandom(), INDEX[market], ctx.data._data
    held = data.bars(index, OLDEST, replay.newest_real(market), market=market)
    evenings = [r.day for r in held.rows][LOOKS_BACK:-LEARNS]
    for _ in range(TRIES if evenings else 0):
        day = chance.choice(evenings)
        past = Past(data, day)
        try:
            members = [i.symbol for i in past.members(index, day)]
        except DataGap:
            continue
        some = chance.sample(members, min(len(members), 2 * SHARES))
        found, _ = past.many_bars(some, day - YEAR, day, market=market)
        good = [s for s in some if s in found and _fits(found[s], day)][:SHARES]
        if len(good) < FEWEST:
            continue
        about = {s: past.instrument(s, market).name for s in good}
        shares = {LETTERS[n]: Share(s, about[s], _factor(found[s])) for n, s in enumerate(good)}
        shares[index] = Share(index, index, _factor(past.bars(index, day - YEAR, market=market)))
        other = Context(ctx.run, data, ctx.prefix)
        for source in (held.source, *(found[s].source for s in good)):
            other.source(source)
        store.allowed(other, "paper_trading")
        store.allowed(other, "derive")
        for source in other.sources.values():
            ctx.source(Hidden._source(source))
        return Replay(NOBODY, market, day, True, replay.hiding(day), shares)
    raise CannotDo(NOT_FOUND, "no_prices", "missing")


def _fits(bars: Bars, day: date) -> bool:
    return (bars.adjusted and bars.last.day == day and len(bars.rows) >= LOOKS_BACK * 3 // 4
            and bars.last.close > 0 and bars.last.volume > 0)  # fmt: skip


def _factor(bars: Bars) -> float:
    return BEGINS_AT / bars.last.close


def save(ctx: Context, held: Replay, name: str, cash: Decimal) -> dict:
    """The account with its first evening already finished, in one transaction."""
    shown = held.begins

    def do(conn: psycopg.Connection, key: str) -> dict:
        given = name or _free_name(conn, held)
        row = accounts.open_account(conn, key, given, held.market, "replay", cash)
        if accounts.last_day(conn, row["id"]) is None:
            replay.save(conn, Replay(row["id"], *_after_id(held)))
            days.work(ctx, conn, row["id"], shown, Seen(shown, held.market, frozenset()))
        return row

    with replay.evening(ctx, held, shown):
        return saving.save(ctx, "account", do)


def _after_id(held: Replay) -> tuple:
    return held.market, held.first_day, held.is_hidden, held.shift, held.shares


def _free_name(conn: psycopg.Connection, held: Replay) -> str:
    plain = "Hidden replay" if held.is_hidden else f"Replay from {on(held.first_day)}"
    every = [plain, *(f"{plain} ({n})" for n in range(2, 10_000))]
    return next(name for name in every if not accounts.named(conn, name))

"""The loss stop: after too large a loss, or too many in a row, no new trade for a while.

Losses are counted the strict way. Realised results are after charges and count on the day of the
sale. A fall of what is still held counts too, but a gain on paper never hides a realised loss,
nor a realised gain a fall on paper. A stop that was hit is saved and stays for its whole time.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services import rights, saving
from finbuzz.services.kit import (
    Answer,
    CannotDo,
    Context,
    Fact,
    Given,
    Table,
    capability,
    digest,
    plain,
)
from finbuzz.services.priced import uncorrected
from finbuzz.services.risk import limits as own_limits
from finbuzz.services.risk import losses, steps, switch
from finbuzz.services.risk import words as own_words
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market, Positive
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.risk.losses import PERIODS, Book, Closed, Measured, losing_row, lost
from finbuzz.services.risk.quotes import FAR, widest_band
from finbuzz.services.risk.words import Words
from finbuzz.services.saving import last_opened, local_day
from finbuzz.services.theses.store import Symbol

State = Literal["TRADING_ALLOWED", "REVIEW_REQUIRED", "COOLDOWN", "HALTED"]
RANK: tuple[State, ...] = ("TRADING_ALLOWED", "REVIEW_REQUIRED", "COOLDOWN", "HALTED")
WORDS = {
    "TRADING_ALLOWED": "New trades are allowed by your loss limits",
    "REVIEW_REQUIRED": "Your losses cannot be judged yet, so look before you trade",
    "COOLDOWN": "Pause: too many losses in a row",
    "HALTED": "Stop: no new trades now",
}
LONGEST = 400
"""Calendar days a stop is looked for. Without a calendar no stop is released before that."""
RULES = own_limits.LOSS_LIMITS


@dataclass(frozen=True)
class Trip:
    rule: str
    day: date
    observed: float
    threshold: float
    sessions: int = 1
    known_up_to: int = 0
    id: int | None = None


# Pure rules


def starts(day: date, session: date) -> dict[str, date]:
    """First day of each period. "Day" is the last trading day that has begun."""
    return {"day": session, "week": day - timedelta(day.weekday()), "month": day.replace(day=1)}


def broken(
    limits: RiskLimits, day: date, session: date, found: dict[str, float], trades: Sequence[Closed]
) -> list[Trip]:
    """The limits broken on this day. `found`: the loss of each period, never below zero."""
    trips = []
    for period, loss in found.items():
        # To the paisa: 1.1% of ₹1,00,000 is ₹1,100, whatever binary fractions make of it.
        threshold = float(round(limits.account * getattr(limits, RULES[period]) / 100, 2))
        if round(loss, 2) >= threshold:
            on = session if period == "day" else day
            trips.append(Trip(RULES[period], on, round(loss, 2), threshold))
    row, _ = losses.losing_rows(trades)
    if row >= limits.losing_streak:
        trips.append(_streak(limits, trades, row))
    return trips


def _streak(limits: RiskLimits, trades: Sequence[Closed], row: int) -> Trip:
    last = max(t.day for t in trades)
    return Trip("losing_streak", last, row, limits.losing_streak, limits.pause_sessions)


def is_over(trip: Trip, day: date, sessions: Sequence[date]) -> bool:
    """`sessions` are the trading days up to `day`. Without a later one, nothing is released."""
    after = sum(trip.day < s <= day for s in sessions)
    if trip.rule == "daily_loss":
        return after >= 1
    if trip.rule == "losing_streak":
        return after > trip.sessions
    if trip.rule == "weekly_loss":
        return after >= 1 and day.isocalendar()[:2] > trip.day.isocalendar()[:2]
    return after >= 1 and (day.year, day.month) > (trip.day.year, trip.day.month)


# With the journal and the prices


class PaperChange(Given):
    day: Decimal = Field(description="Change of open positions today, below zero for a fall")
    week: Decimal = Field(description="Change since the end of last week")
    month: Decimal = Field(description="Change since the end of last month")


class TypedPrice(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    price: Positive = Field(description="Its price now, from your broker's screen")


PRICES_NOW = Annotated[
    list[TypedPrice],
    Field([], max_length=300, description="Prices now, needed while the market is open: "
          '[{"symbol": "INFY", "price": 1500}]'),
]  # fmt: skip


def once(typed: Sequence[TypedPrice]) -> dict[str, Decimal]:
    found: dict[str, Decimal] = {}
    for one in typed:
        if found.setdefault(one.symbol, one.price) != one.price:
            raise CannotDo(f"{one.symbol} is typed twice, with two prices", "typed_twice")
    return found


@dataclass(frozen=True)
class Reason:
    state: State
    why: str
    fix: str
    """The step in steps.py that settles it."""


@dataclass(frozen=True)
class Assessed:
    state: State
    asked: tuple[Reason, ...]
    active: tuple[Trip, ...]
    losses: dict[str, float | None]
    """None: something is not known, so no figure can be given."""
    at_least: dict[str, float]
    row: int
    limits: RiskLimits
    day: date
    notes: tuple[str, ...]
    blind: bool = False
    """The losses cannot be worked out completely."""
    lifted: tuple[Trip, ...] = field(default=())
    words: Words = field(default=Words())
    empty: bool = False
    """No trade was ever entered in the journal."""
    fresh: date | None = None
    """The day a price must be from to be the price now. None: the calendar is missing."""
    prices_needed: tuple[str, ...] = ()
    realised: dict[str, float] = field(default_factory=dict)
    """What was lost by selling in each period, never below zero."""

    @property
    def reasons(self) -> list[str]:
        return list(dict.fromkeys(r.why for r in self.asked))


def assess(
    ctx: Context, market: str, paper: PaperChange | None = None,
    prices: Mapping[str, Decimal] | None = None,
) -> Assessed:  # fmt: skip
    """The state now, read anew each time, also when a stopped run goes on.

    A limit that is broken is saved at once, so it cannot be forgotten.
    """
    day = local_day(market)
    sessions, notes = _sessions(ctx, market, day)
    session = max((s for s in sessions if s <= day), default=day)
    begin = starts(day, session)
    with ctx.space() as conn:
        limits, stopped = own_limits.newest(conn, market), switch.newest(conn)
        words = own_words.read(conn, market, day)
        if limits is None:
            raise CannotDo("save your risk limits first", "no_limits")
        running = [t for t in _saved(conn, market, day) if not is_over(t, day, sessions)]
        since = min([*begin.values(), *(t.day.replace(day=1) for t in running)]) - timedelta(7)
        book = losses.load(conn, market, since)
    ctx.own("your trade journal and risk limits")
    empty = not (every := book.now())
    positions, unknown, told = losses.without_old(ctx, market, every, min(begin.values()))
    notes = [*notes, *told]
    fresh = last_opened(sessions, market) or (session if sessions else day)
    found = losses.measure(ctx, market, positions, begin, day, fresh, unknown=unknown)
    seen = found
    if prices:
        widest = float(widest_band(ctx, market, day)[0] or FAR)
        typed = {symbol: float(price) for symbol, price in prices.items()}
        seen = losses.measure(ctx, market, positions, begin, day, fresh, typed, widest, unknown)
    trades = losses.finished(positions)
    if words.first_trade and empty:
        notes = [*notes, "Your journal is empty. You said that you have no other open trades and "
                 f"no loss this month, on {words.on('first_trade'):%d %b %Y}."]  # fmt: skip
    if parts := losses.part_losses(positions):
        notes = [*notes, f"Of trades that are still open, {parts} part "
                 f"{'sale' if parts == 1 else 'sales'} at a loss do not count in the row of "
                 "losses. The money lost does count."]  # fmt: skip
    sure = broken(limits, day, session, {p: found.sure(p) for p in PERIODS}, trades)
    lifts = [x for t in running if (x := _lift(ctx, market, book, t))]
    with ctx.space() as conn:
        # Lifted first: a real loss of the same day then gets a stop of its own.
        for trip, correction, observed in lifts:
            conn.execute(
                "INSERT INTO risk_lifts (tenant_id, trip_id, correction_id, observed) "
                "VALUES (current_tenant(), %s, %s, %s) ON CONFLICT DO NOTHING",
                (trip.id, correction, observed),
            )
        keep(conn, market, sure, book.newest)
        kept = [t for t in _saved(conn, market, day) if not is_over(t, day, sessions)]
    worse = {p: float(getattr(paper, p)) if paper else None for p in PERIODS}
    if paper or prices:
        notes = [*notes, "The worse of what you typed and what the saved prices say counts."]
    least = {p: max(m.at_least(p, worse[p]) for m in (found, seen)) for p in PERIODS}
    # What the user typed may be a slip, and a missing price may make up for a fall. A stop that
    # rests on that is shown but not kept.
    now = broken(limits, day, session, least, [])
    active = (*kept, *(t for t in now if t.rule not in {k.rule for k in kept}))
    told = not empty or words.first_trade
    asked = _asked(seen, active, limits, trades, told, stopped, paper is not None, day, sessions)
    blind = any(seen.loss(p, worse[p]) is None for p in PERIODS)
    result = Assessed(
        asked[0].state if asked else "TRADING_ALLOWED", tuple(asked), active,
        {p: None if blind else round(least[p], 2) for p in PERIODS},
        {p: round(x, 2) for p, x in least.items()}, losses.losing_rows(trades)[1], limits, day,
        (*notes, *seen.notes), blind=found.blind, lifted=tuple(t for t, *_ in lifts),
        words=words, empty=empty, fresh=fresh if sessions else None,
        prices_needed=tuple(sorted({*seen.no_price, *(() if paper else seen.old_price)})),
        realised={p: max(-found.realised[p], 0.0) for p in PERIODS},
    )  # fmt: skip
    _journal(ctx, market, result)
    return result


def _asked(
    seen: Measured, active: Sequence[Trip], limits: RiskLimits, trades: list[Closed], any_: bool,
    stopped: dict | None, changed: bool, day: date, sessions: list[date],
) -> list[Reason]:  # fmt: skip
    """Everything that speaks against a new trade, the strictest first."""
    look: State = "REVIEW_REQUIRED"
    asked = [
        Reason("COOLDOWN", _why(t), fix="pause") if t.rule == "losing_streak"
        else Reason("HALTED", _why(t), fix="loss_limit") for t in active
    ]  # fmt: skip
    asked += [Reason(look, f"no recent price of {s}, which you hold", fix="price")
              for s in seen.no_price]  # fmt: skip
    if not changed:
        # A typed change of the day stands in for prices that have not come yet.
        asked += [Reason(look, f"the price now of {s}, which you hold, is not known",
                         fix="price")
                  for s in seen.old_price]  # fmt: skip
    asked += [Reason(look, f"a split or bonus of {s} is in the prices and not in your journal, or "
                     "the other way round. Compare the two, and record only what is missing",
                     fix="split")
              for s in seen.splits]  # fmt: skip
    asked += [Reason(look, uncorrected(s), fix="correction") for s in seen.uncorrected]
    asked += [Reason(look, why, fix="typed") for why in seen.slips]
    asked += [Reason(look, why, fix="past") for why in seen.unsure]
    least, most = losses.losing_rows(trades)
    if least < limits.losing_streak <= most and not is_over(
        _streak(limits, trades, most), day, sessions
    ):
        asked.append(Reason(look, "the times of your last sales are not known, and in one order "
                            "they are too many losses in a row",
                            fix="times"))  # fmt: skip
    if not any_:
        asked.append(
            Reason(look, "your journal has no trades, so nothing can be judged", fix="first")
        )
    if stopped and stopped["stopped"]:
        asked.append(Reason("HALTED", f"the stop switch is on: {stopped['reason']}", fix="switch"))
    return sorted(asked, key=lambda a: -RANK.index(a.state))


def _saved(conn: psycopg.Connection, market: str, day: date) -> list[Trip]:
    """Stops that no correction has lifted."""
    rows = conn.execute(
        "SELECT * FROM risk_trips t WHERE market = %s AND day > %s "
        "AND NOT EXISTS (SELECT 1 FROM risk_lifts l WHERE l.trip_id = t.id) ORDER BY id",
        (market, day - timedelta(LONGEST)),
    ).fetchall()
    return [
        Trip(r["rule"], r["day"], float(r["observed"]), float(r["threshold"]), r["sessions"],
             r["known_up_to"], r["id"])
        for r in rows
    ]  # fmt: skip


def keep(conn: psycopg.Connection, market: str, trips: Sequence[Trip], known_up_to: int) -> None:
    """Once for each rule and day, and once more after a lift. Doing it twice is harmless."""
    for t in trips:
        conn.execute(
            "INSERT INTO risk_trips (tenant_id, market, rule, day, observed, threshold, sessions, "
            "known_up_to, round) SELECT current_tenant(), %(market)s, %(rule)s, %(day)s, "
            "%(observed)s, %(threshold)s, %(sessions)s, %(known)s, (SELECT count(*) FROM "
            "risk_lifts l JOIN risk_trips o ON o.id = l.trip_id WHERE o.market = %(market)s "
            "AND o.rule = %(rule)s AND o.day = %(day)s) "
            "ON CONFLICT (tenant_id, market, rule, day, round) DO NOTHING",
            {**vars(t), "market": market, "known": known_up_to},
        )


def after_sale(conn: psycopg.Connection, market: str, session: date) -> None:
    """Called in the transaction that saves a sale: a stop that it causes is saved with it.

    It needs no prices, so a missing price can never keep a sale out of the journal.
    """
    limits, day = own_limits.newest(conn, market), local_day(market)
    if limits is None:
        return
    begin = starts(day, session)
    book = losses.load(conn, market, min(begin.values()))
    rights.add(conn, book.theses.values())
    every = book.now()
    # What a holding from a statement made since it came needs a price of its day. So a period in
    # which one was sold waits for `assess`, and its result ends a row of losses.
    waits = [m.day for x in every if x.stated_on for m in x.moves if m.quantity < 0]
    found = {
        p: max(0.0, -sum(m.realised or 0 for x in every for m in x.moves if m.day >= start))
        for p, start in begin.items() if not any(sold >= start for sold in waits)
    }  # fmt: skip
    trades = losses.finished([
        replace(x, moves=tuple(replace(m, realised=0.0) for m in x.moves)) if x.stated_on else x
        for x in every
    ])  # fmt: skip
    trips = broken(limits, day, session, found, trades)
    keep(conn, market, trips, book.newest)


def _lift(ctx: Context, market: str, book: Book, trip: Trip) -> tuple[Trip, int, float] | None:
    """A stop goes only when a correction of what it rested on takes the loss below the limit.

    Both sides are worked out for the day of the stop and from what was known then, so a later
    gain lifts nothing. If the loss cannot be worked out, the stop stays.
    """
    corrected = book.corrections(trip.known_up_to)
    if not corrected or trip.id is None:
        return None
    seen = []
    for every in (book.as_known(trip.known_up_to), book.as_corrected(trip.known_up_to)):
        first = min(starts(trip.day, trip.day).values())
        positions, unknown, _ = losses.without_old(ctx, market, every, first)
        if unknown:
            return None
        if trip.rule == "losing_streak":
            seen.append(losses.losing_rows(losses.finished(positions))[1])
            continue
        period = next(p for p, rule in RULES.items() if rule == trip.rule)
        begin = starts(trip.day, trip.day)
        loss = losses.measure(ctx, market, positions, begin, trip.day).loss(period)
        if loss is None:
            return None
        seen.append(loss)
    wrong, right = seen
    if round(wrong, 2) < trip.threshold or round(right, 2) >= trip.threshold:
        return None
    return trip, max(corrected), round(right, 2)


def _sessions(ctx: Context, market: str, day: date) -> tuple[list[date], list[str]]:
    try:
        days = ctx.data.trading_days(day - timedelta(60), day, market=market)
        return days, list(getattr(days, "notes", ()))
    except DataGap as gap:
        return [], [f"The trading calendar is missing, so no stop is released: {gap.reason}."]


def last_session(ctx: Context, market: str) -> date:
    day = local_day(market)
    return max(_sessions(ctx, market, day)[0], default=day)


def _why(trip: Trip) -> str:
    word = trip.rule.replace("_", " ")
    if trip.rule == "losing_streak":
        return f"{trip.observed:g} losses in a row, the last on {trip.day:%d %b}"
    return f"{word} limit broken on {trip.day:%d %b}"


def _journal(ctx: Context, market: str, made: Assessed) -> None:
    details = {
        "reasons": made.reasons, "losses": made.losses, "at_least": made.at_least, "row": made.row,
        "lifted": [t.id for t in made.lifted],
    }  # fmt: skip
    with ctx.space() as conn:
        record(conn, ctx, "breaker", market, made.day, made.state, details)


def record(conn, ctx: Context, kind: str, market: str, day: date, decision: str,
           details: dict) -> None:  # fmt: skip
    """One row for each different answer of a run, so the log holds what was really shown."""
    key = f"{ctx.run.id}:{ctx.prefix}{kind}:{digest(market, decision, details)}"
    conn.execute(
        "INSERT INTO risk_checks (tenant_id, key, kind, market, day, decision, details, at) VALUES "
        "(current_tenant(), %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, key) DO NOTHING",
        (key, kind, market, day, decision, Jsonb(plain(details)), saving.now(market)),
    )


# Capabilities


DIFFERENT = (
    "Stricter than the original skill on purpose: a pause after losses in a row lasts whole "
    "trading days and does not end after 24 hours.",
    "Falls of what you still hold count, and a sale counts from the close of the day before.",
    "Results are after charges.",
)


class BreakerInput(Given):
    open_change: PaperChange | None = Field(
        None, description="Change of your open positions in money; left out, it comes from the data"
    )
    prices_now: PRICES_NOW
    market: Market = MARKET


@capability(
    id="risk.loss_stop", service=SERVICE, title="Loss stop",
    does="Says whether your losses of today, this week and this month still allow a new trade",
    items=("skill:drawdown-circuit-breaker", "X-AT-054"), private=True, example={"market": "IN"},
)  # fmt: skip
def loss_stop(ctx: Context, given: BreakerInput) -> Answer:
    """Not marked as writing: it only keeps its own log, and that can only add a stop."""
    made = assess(ctx, given.market, given.open_change, once(given.prices_now))
    return _shown(made, MONEY[given.market], given.market)


def _shown(made: Assessed, money: str, market: str) -> Answer:
    part = float(made.limits.account) / 100
    halted = made.state in ("COOLDOWN", "HALTED")
    todo = steps.next_steps(made.asked, made.prices_needed)
    return Answer(
        headline=WORDS[made.state] + (f" ({'; '.join(made.reasons)})." if made.reasons else "."),
        facts=[
            Fact(label="Decision", value=made.state),
            *(Fact(label=f"Loss this {p}", value=made.losses[p], unit=money,
                   how="after charges, with falls of open positions" if made.losses[p] is not None
                   else "a price is missing, so only a part of it is known") for p in PERIODS),
            Fact(label="Losses in a row", value=made.row),
        ],
        tables=[
            *([steps.table(todo)] if todo else []),
            Table(title="Against your limits", columns=["Period", "Loss", "Known part", "Limit"],
                  units=["", money, money, money],
                  rows=[[p, made.losses[p], made.at_least[p],
                         round(float(getattr(made.limits, RULES[p])) * part, 2)]
                        for p in PERIODS]),
            *([Table(title="Stops running now", columns=["Rule", "Since", "Reached", "Limit"],
                     rows=[[t.rule.replace("_", " "), t.day, t.observed, t.threshold]
                           for t in made.active])] if made.active else []),
        ],
        notes=[*made.notes, "Losses count only if every trade is in your journal.", *DIFFERENT,
               *([f"{len(made.lifted)} stops are lifted: they rested on an entry you corrected."]
                 if made.lifted else [])],
        data={"decision": made.state, "allowed": not halted and made.state == "TRADING_ALLOWED",
              "reasons": made.reasons, "losses": made.losses, "at_least": made.at_least,
              "row": made.row, "active": [vars(t) for t in made.active],
              "prices_needed": made.prices_needed},
        as_of=made.day, market=market,
        status="partial" if made.state == "REVIEW_REQUIRED" else "ok",
        reason_code="not_judged" if made.state == "REVIEW_REQUIRED" else "",
    )  # fmt: skip


class TypedTrade(Given):
    day: date = Field(description="Day the trade ended")
    net: Decimal = Field(description="Result after charges, below zero for a loss")


class TryInput(Given):
    limits: RiskLimits = Field(description="The limits to try")
    trades: Annotated[list[TypedTrade], Field(min_length=1, max_length=1000)] = Field(
        description="Finished trades, in the order they ended"
    )
    on: date = Field(description="The day to judge")


@capability(
    id="risk.try_loss_stop", service=SERVICE, title="Try a loss stop",
    does="Shows what a loss stop would say to trades you type in, without saving anything",
    items=("skill:drawdown-circuit-breaker",), private=True,
    example={"limits": {"account": 100000}, "on": "2026-01-07",
             "trades": [{"day": "2026-01-06", "net": -900}, {"day": "2026-01-07", "net": -1200}]},
)  # fmt: skip
def try_loss_stop(ctx: Context, given: TryInput) -> Answer:
    days = [t.day for t in given.trades]
    if days != sorted(days):
        raise CannotDo("type the trades in the order they ended", "order")
    ctx.own("the trades you entered")
    trades = [Closed(t.day, float(t.net)) for t in given.trades if t.day <= given.on]
    found = {
        p: lost(sum(t.net for t in trades if start <= t.day), 0.0)
        for p, start in starts(given.on, given.on).items()
    }  # fmt: skip
    trips = broken(given.limits, given.on, given.on, found, _in_typed_order(trades))
    hard = [t for t in trips if t.rule != "losing_streak"]
    state: State = "HALTED" if hard else "COOLDOWN" if trips else "TRADING_ALLOWED"
    made = Assessed(
        state, tuple(Reason(state, _why(t), fix="loss_limit") for t in trips), tuple(trips),
        {p: round(x, 2) for p, x in found.items()}, found,
        losing_row(trades), given.limits, given.on, ("This is only a trial. Nothing is saved.",),
    )  # fmt: skip
    return _shown(made, MONEY[given.limits.market], given.limits.market)


def _in_typed_order(trades: list[Closed]) -> list[Closed]:
    """The user was asked for the order they ended, so it is known here."""
    return [
        Closed(t.day, t.net, datetime.combine(t.day, time(), UTC) + timedelta(seconds=n))
        for n, t in enumerate(trades)
    ]

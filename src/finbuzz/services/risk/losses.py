"""What the trades in the journal lost in a day, a week and a month, and what is not known.

A period is looked at in three ways, because each one alone can hide a loss:

- realised: results of the sales in the period, against what the shares had cost;
- held: change of what is still held, from the close before the period or from the purchase;
- moved: change of the whole account, from the close before the period, sales included. A share
  bought at 100, at 150 yesterday and sold at 120 today made a profit, and lost 30 today.

Something that cannot be worked out is None, never zero.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from uuid import UUID

import psycopg

from finbuzz.data.contracts import BESIDE, Bars, DataGap
from finbuzz.services import saving
from finbuzz.services.kit import Context
from finbuzz.services.saving import ZONES, local_day
from finbuzz.services.theses import store
from finbuzz.services.theses.ledger import SALES

PERIODS = ("day", "week", "month")
NEAR_DAYS = 5
"""Calendar days: a close older than this is not the price just before a day."""
STREAK_TRADES = 100


@dataclass(frozen=True)
class Closed:
    day: date
    net: float
    at: datetime | None = None


@dataclass(frozen=True)
class Move:
    """A purchase (above zero) or a sale (below zero), on the newest share count of the trade."""

    day: date
    quantity: float
    price: float
    charges: float
    realised: float | None
    at: datetime | None


@dataclass(frozen=True)
class Position:
    symbol: str
    short: bool
    point_value: float
    opened_on: date
    last_day: date
    splits: float
    """All splits in the journal, multiplied."""
    average: float
    moves: tuple[Move, ...]
    stated_on: date | None = None
    """Taken over from a statement of this day, so splits up to it are in the shares already."""
    bought_then: bool = False
    """The day it opened is when you say you bought it, not only the day of the statement."""

    @property
    def left(self) -> float:
        return self.before(date.max)

    def before(self, day: date) -> float:
        held = sum(m.quantity for m in self.moves if m.day < day)
        return 0.0 if abs(held) < 1e-9 else held


@dataclass(frozen=True)
class Book:
    """Every row of the journal that can matter, with the wrong ones that were corrected."""

    theses: dict[UUID, dict]
    rows: tuple[dict, ...]
    newest: int

    def now(self) -> list[Position]:
        return self._positions([r for r in self.rows if r["replaced_by"] is None])

    def as_known(self, up_to: int) -> list[Position]:
        """The journal as it stood when its newest entry was this one."""
        return self._positions([
            r for r in self.rows
            if r["id"] <= up_to and (r["replaced_by"] is None or r["replaced_by"] > up_to)
        ])  # fmt: skip

    def as_corrected(self, up_to: int) -> list[Position]:
        """The same entries with the corrections made since, and nothing that came later."""
        return self._positions([
            r for r in self.rows
            if (r["place"] or r["id"]) <= up_to and r["replaced_by"] is None
        ])  # fmt: skip

    def corrections(self, up_to: int) -> list[int]:
        return [r["id"] for r in self.rows
                if r["id"] > up_to and r["place"] and r["place"] <= up_to]  # fmt: skip

    def _positions(self, rows: Sequence[dict]) -> list[Position]:
        by: dict[UUID, list[dict]] = {}
        for row in rows:
            by.setdefault(row["thesis_id"], []).append(row)
        made = (_position(self.theses[i], own) for i, own in by.items())
        return [p for p in made if p]


def load(conn: psycopg.Connection, market: str, since: date) -> Book:
    """Trades that are open, had an entry since that day, or are among the last that ended."""
    theses = conn.execute(
        f"SELECT {store.NOT_MEASURED} FROM theses t "
        "WHERE market = %(market)s AND (status = ANY(%(open)s) "
        "OR EXISTS (SELECT 1 FROM thesis_events e WHERE e.thesis_id = t.id AND e.day >= %(since)s "
        "           AND e.quantity IS NOT NULL) "
        "OR id IN (SELECT id FROM theses WHERE market = %(market)s AND opened_on IS NOT NULL "
        "          AND status = ANY(%(ended)s) ORDER BY closed_on DESC LIMIT %(most)s))",
        {"market": market, "open": list(store.OPEN), "ended": list(store.ENDED), "since": since,
         "most": STREAK_TRADES},
    ).fetchall()  # fmt: skip
    rows = conn.execute(
        "SELECT e.*, n.id AS replaced_by FROM thesis_events e "
        "LEFT JOIN thesis_events n ON n.replaces = e.id "
        "WHERE e.thesis_id = ANY(%s) AND e.kind <> 'measured' "
        "ORDER BY COALESCE(e.place, e.id)",
        ([t["id"] for t in theses],),
    ).fetchall()
    newest = conn.execute("SELECT COALESCE(max(id), 0) AS id FROM thesis_events").fetchone()
    return Book({t["id"]: t for t in theses}, tuple(rows), newest["id"])


def _position(thesis: dict, rows: list[dict]) -> Position | None:
    deals = [r for r in rows if r["quantity"] is not None or r["kind"] == "split"]
    if not any(r["kind"] == "opened" for r in deals):
        return None
    moves, held, average = [], 0.0, 0.0
    for n, row in enumerate(deals):
        if row["kind"] == "split":
            continue
        later = float(store.split_factor(deals[n:]))
        quantity, price = float(row["quantity"]) * later, float(row["price"]) / later
        if row["kind"] in SALES:
            quantity = -quantity
        else:
            average = (held * average + quantity * price) / (held + quantity)
        held += quantity
        gained = None if row["realised"] is None else float(row["realised"])
        moves.append(Move(row["day"], quantity, price, float(row["charges"] or 0), gained,
                          row["at"]))  # fmt: skip
    return Position(
        thesis["symbol"], thesis["short"], float(thesis["point_value"]), deals[0]["day"],
        deals[-1]["day"], float(store.split_factor(deals)), average, tuple(moves),
        *_statement(next(r for r in deals if r["kind"] == "opened")),
    )  # fmt: skip


def _statement(opened: dict) -> tuple[date | None, bool]:
    if not (stated := opened["details"].get("stated_on")):
        return None, False
    own_day = opened["details"].get("held_since") or opened["details"].get("corrected")
    return date.fromisoformat(stated), bool(own_day)


# Holdings taken over from a statement


def without_old(
    ctx: Context, market: str, positions: Sequence[Position], first: date
) -> tuple[list[Position], list[str], list[str]]:
    """What a share gained or lost before it came into the journal is no gain or loss of now. So
    one from a statement counts from the last close before its day, not from what it cost.
    `first`: where the longest period begins. What came before it and was never sold does not
    need this. Gives also the symbols without such a close, whose trades are left out, and what
    to tell."""
    old = [p for p in positions if p.stated_on
           and (p.opened_on >= first or any(m.quantity < 0 for m in p.moves))]  # fmt: skip
    if not old:
        return list(positions), [], []
    bars: dict[tuple[str, date], Bars] = {}
    for day in {p.opened_on for p in old}:
        names = sorted({p.symbol for p in old if p.opened_on == day})
        found, _ = ctx.data.many_bars(names, day - timedelta(2 * NEAR_DAYS), day, market=market)
        bars |= {(symbol, day): b for symbol, b in found.items()}
    made, unknown = [], []
    for one in positions:
        if one not in old:
            made.append(one)
        elif price := _then(ctx, market, one, bars.get((one.symbol, one.opened_on))):
            made.append(_from(one, price))
        elif one.opened_on >= first or any(m.quantity < 0 and m.day >= first for m in one.moves):
            unknown.append(one.symbol)
        else:
            made.append(one)  # Sold before all of these periods. Only the row of losses has it.
    since = sorted({(p.opened_on, p.symbol) for p in old})
    told = [
        f"{', '.join(s for d, s in since if d == day)}: from a statement, so only what changed "
        f"since {day:%d %b %Y} counts here, not what was gained or lost before."
        for day in dict.fromkeys(d for d, _ in since)
    ]
    return made, sorted(set(unknown)), told


def _then(ctx: Context, market: str, one: Position, bars: Bars | None) -> float | None:
    """What a share was worth when it came, on the share count of the trade."""
    if bars is None or not bars.adjusted:
        return None
    try:
        actions = ctx.data.actions(one.symbol, market=market)
    except DataGap:
        return None
    # A trade that is over stays on the share count of its last day.
    after = math.prod(a.value for a in actions if a.kind in ("split", "bonus")
                      and one.left == 0 and a.ex_day > one.last_day)  # fmt: skip
    on_day = next((b for b in bars.rows if b.day == one.opened_on), None)
    paid = one.moves[0].price
    if one.bought_then and on_day and on_day.low <= paid / after <= on_day.high:
        return paid  # A price of that very day, so it is what you paid then.
    before = _close_before([(b.day, b.close) for b in bars.rows], one.opened_on)
    if before:
        return before * after
    return paid if one.bought_then else None


def _from(one: Position, price: float) -> Position:
    """The same trade as if it had been bought at this price."""
    held = cost = new_cost = 0.0
    moves = []
    for n, m in enumerate(one.moves):
        if m.quantity > 0:
            held += m.quantity
            cost += m.quantity * m.price
            new_cost += m.quantity * (m.price if n else price)
            moves.append(m if n else replace(m, price=price))
            continue
        # The result of the sale moves by what each share cost more or less.
        by = (cost - new_cost) / held * -m.quantity * one.point_value * (-1 if one.short else 1)
        moves.append(replace(m, realised=None if m.realised is None else m.realised + by))
        cost, new_cost = (c * (held + m.quantity) / held for c in (cost, new_cost))
        held += m.quantity
    average = new_cost / held if abs(held) > 1e-9 else price
    return replace(one, moves=tuple(moves), average=average)


# Trades that are over


def finished(positions: Sequence[Position]) -> list[Closed]:
    return [
        Closed(p.last_day, sum(m.realised or 0 for m in p.moves), p.moves[-1].at)
        for p in positions if p.left == 0
    ]  # fmt: skip


def part_losses(positions: Sequence[Position]) -> int:
    """Sales at a loss of trades that are still open."""
    return sum((m.realised or 0) < 0 for p in positions if p.left for m in p.moves)


def losing_rows(trades: Sequence[Closed]) -> tuple[int, int]:
    """The shortest and the longest row of losses at the end that fit what is known.

    They differ when a day has a trade without a time: nobody knows which one came last.
    """
    rows = []
    for untimed_loss_last in (False, True):

        def order(t: Closed, last: bool = untimed_loss_last) -> tuple:
            if t.at:
                return t.day, 1, t.at.timestamp()
            return t.day, 2 if (t.net < 0) == last else 0, 0.0

        rows.append(losing_row(sorted(trades, key=order)))
    return rows[0], rows[1]


def losing_row(trades: Sequence[Closed]) -> int:
    count = 0
    for trade in reversed(trades):
        if trade.net >= 0:
            break
        count += 1
    return count


def with_times(conn: psycopg.Connection, market: str, hours: int) -> list[tuple[str, datetime]]:
    """The losing sales that may lie within so many hours, each with its latest possible time."""
    day = local_day(market)
    rows = store.results(conn, market, day - timedelta(days=hours // 24 + 2), day)
    # Only the day is known: it may have been the last minute of it.
    return [
        (r["symbol"], r["at"] or datetime.combine(r["day"], time.max, ZONES[market]))
        for r in rows if r["realised"] < 0
    ]  # fmt: skip


def within(found: Sequence[tuple[str, datetime]], at: datetime, hours: int) -> list[str]:
    return sorted({symbol for symbol, when in found if at - when < timedelta(hours=hours)})


def just_lost(conn: psycopg.Connection, market: str, hours: int) -> list[str]:
    return within(with_times(conn, market, hours), saving.now(market), hours)


# The change in a period


@dataclass(frozen=True)
class Measured:
    """`held` and `moved` are only a part of the truth while something below is not empty."""

    realised: dict[str, float]
    held: dict[str, float]
    moved: dict[str, float | None]
    no_price: tuple[str, ...] = ()
    """Held, and the data has no recent price of it."""
    old_price: tuple[str, ...] = ()
    """Held, and the market has opened since its last price."""
    splits: tuple[str, ...] = ()
    """Held, and the data knows a split that the journal does not."""
    uncorrected: tuple[str, ...] = ()
    """Held or sold in the period, and its prices may miss a split."""
    unsure: tuple[str, ...] = ()
    """Whatever else is not known, in words."""
    slips: tuple[str, ...] = ()
    """Typed prices that cannot be right, in words."""
    notes: tuple[str, ...] = ()

    @property
    def blind(self) -> bool:
        return bool(self.old_price) or self._wrong

    @property
    def _wrong(self) -> bool:
        return bool(self.no_price or self.splits or self.uncorrected or self.unsure or self.slips)

    def loss(self, period: str, typed: float | None = None) -> float | None:
        """The largest loss of the three ways to look at it, or None when something is missing.

        `typed` is the user's own figure for the change of what is held. It stands in for prices
        of today that are not there yet, and for nothing else.
        """
        if self._wrong or (self.old_price and typed is None):
            return None
        return self.at_least(period, typed)

    def at_least(self, period: str, typed: float | None = None) -> float:
        """The same from what is known, for when something is not."""
        now = self.held[period] if typed is None else min(self.held[period], typed)
        return lost(self.realised[period], now, self.moved[period])

    def sure(self, period: str) -> float:
        """The loss that may be kept as a stop: what a missing price could make up for is out."""
        if self.no_price or self.splits or self.uncorrected:
            return lost(self.realised[period], 0.0)
        return self.at_least(period)


def lost(realised: float, held: float, moved: float | None = None) -> float:
    """Never below zero. A gain on paper hides no realised loss, nor the other way round."""
    return max(-realised, -held, -(realised + held), -(moved or 0.0), 0.0)


def measure(
    ctx: Context, market: str, positions: Sequence[Position], begin: dict[str, date], day: date,
    fresh: date | None = None, typed: Mapping[str, float] | None = None, widest: float = 20,
    unknown: Sequence[str] = (),
) -> Measured:  # fmt: skip
    """`fresh`: the day a price must be from to be the price now. `typed`: prices of now, which
    are a slip when they are further from the last close than the `widest` price band. `unknown`:
    symbols whose result cannot be known (`without_old`)."""
    missing = tuple(
        f"no price of {s} from before the day of its statement, so its change since then is not "
        "known" for s in unknown
    )  # fmt: skip
    typed, fresh = typed or {}, fresh or begin["day"]
    realised = {
        p: sum(m.realised or 0 for x in positions for m in x.moves if start <= m.day <= day)
        for p, start in begin.items()
    }  # fmt: skip
    held = [p for p in positions if p.left > 0]
    # Sold in one of these periods and bought before it: what it was worth then matters.
    sold = [p for p in positions if p.left == 0 and any(
        p.before(start) > 0 and p.last_day >= start for start in begin.values())]  # fmt: skip
    if not held and not sold:
        moved = _add(begin, positions, {}, day)
        return Measured(realised, dict.fromkeys(begin, 0.0), moved, unsure=missing)
    names = sorted({p.symbol for p in (*held, *sold)})
    found, _ = ctx.data.many_bars(
        names, min(begin.values()) - timedelta(20), day, market=market
    )  # fmt: skip
    prices, problems, notes, slips = {}, {}, [], set()
    for one in (*held, *sold):
        now = typed.get(one.symbol) if one.left else None
        try:
            prices[id(one)] = _prices(ctx, market, one, found.get(one.symbol), day, now)
        except DataGap as gap:
            if gap.reason_code == "never" and now is not None:
                prices[id(one)] = _from_what_was_paid(one, begin, day, now)
                notes.append(f"{one.symbol} counts from what you paid to the price you typed, "
                             "because the data has no price of it.")  # fmt: skip
                continue
            code = "no_price" if gap.reason_code == "never" else gap.reason_code
            problems.setdefault(code, set()).add(one.symbol)
            continue
        if now is not None:
            away = abs(now / prices[id(one)][-1][1] - 1) * 100
            if away > widest:
                slips.add(f"the price you typed for {one.symbol} is {away:.0f}% from its last "
                          "close")  # fmt: skip
            prices[id(one)] = _with_typed(prices[id(one)], now, day, short=one.short)
    needed = {id(p) for p in (*held, *sold)}
    known = [p for p in positions if id(p) in prices or id(p) not in needed]
    paper = {p: sum(_held(x, prices[id(x)], start) for x in held if id(x) in prices)
             for p, start in begin.items()}  # fmt: skip
    moved, unsure = _add(begin, known, prices, day), [*missing]
    if names := problems.get("sold"):
        unsure.append(f"no price of {', '.join(sorted(names))} from before you sold it, so the "
                      "change of the period is not known")  # fmt: skip
    elif None in moved.values():
        unsure.append("a price from before one of the periods is missing")
    return Measured(
        realised, paper, moved,
        no_price=tuple(sorted(problems.get("no_price", ()))),
        old_price=tuple(sorted({
            x.symbol for x in held if id(x) in prices and prices[id(x)][-1][0] < fresh})),
        splits=tuple(sorted(problems.get("split", ()))),
        uncorrected=tuple(sorted(problems.get("not_corrected", ()))), unsure=tuple(unsure),
        slips=tuple(sorted(slips)), notes=tuple(notes),
    )  # fmt: skip


def _from_what_was_paid(
    one: Position, begin: dict[str, date], day: date, now: float
) -> list[tuple[date, float]]:
    """Without any price from before, the purchase stands for the start of every period."""
    before = {start - timedelta(1) for start in begin.values() if start > one.opened_on}
    return [*((d, one.average) for d in sorted(before)), (day, now)]


def _with_typed(
    closes: list[tuple[date, float]], now: float, day: date, *, short: bool
) -> list[tuple[date, float]]:
    """The typed price is the newest one. If the data has today's too, the worse one counts."""
    last_day, last = closes[-1]
    if last_day < day:
        return [*closes, (day, now)]
    return [*closes[:-1], (last_day, max(last, now) if short else min(last, now))]


def _prices(
    ctx: Context, market: str, one: Position, bars: Bars | None, day: date,
    typed: float | None = None,
) -> list[tuple[date, float]]:  # fmt: skip
    """Closing prices on the share count of the trade. Raises DataGap when they cannot be used.

    With a `typed` price of now the last close may be old or bad: it is not the price now. A bad
    price before that stays in the list as nan, so no older one takes its place unseen.
    """
    rows = [(b.day, b.close if math.isfinite(b.close) and b.close > 0 else math.nan)
            for b in (bars.rows if bars else ())]  # fmt: skip
    good = [on for on, close in rows if close > 0]
    if not good:
        raise DataGap("never" if one.left > 0 else "sold", "")
    # A bad price of the last day must not be hidden behind the good one before it.
    old = (day - good[-1]).days > NEAR_DAYS or good[-1] != rows[-1][0]
    if one.left > 0 and typed is None and old:
        raise DataGap("no_price", "")
    rows = [r for r in rows if r[0] <= good[-1]]
    if not bars.adjusted:
        raise DataGap("not_corrected", "")
    try:
        actions = ctx.data.actions(one.symbol, market=market)
    except DataGap:
        raise DataGap("split" if one.left > 0 else "sold", "") from None
    until = day if one.left > 0 else one.last_day
    while_held = after = 1.0
    # A demerger or rights issue gave its value to the holder and is no loss. So its correction of
    # older prices is taken back: a typed purchase was at the price of its day.
    beside = [a for a in actions if a.kind in BESIDE]
    for action in actions:
        if action.kind in ("split", "bonus") and action.ex_day > (one.stated_on or one.opened_on):
            if action.ex_day <= until:
                while_held *= action.value
            else:
                after *= action.value
    if abs(while_held / one.splits - 1) > 0.001:
        raise DataGap("split" if one.left > 0 else "sold", "")
    # The data is on the share count of today, a trade that is over on that of its last day.
    return [(d, c * after * math.prod(a.value for a in beside if d < a.ex_day)) for d, c in rows]


def _held(one: Position, closes: list[tuple[date, float]], start: date) -> float:
    """What is left now, from the last close before the period, or from the purchase if later."""
    last, now = closes[-1]
    if last < start:
        return 0.0
    before = _close_before(closes, start)
    if one.opened_on >= start or before is None:
        base = one.average
    else:
        # Shares bought in the period count from their own price, the rest from the start of it.
        new = [m for m in one.moves if m.quantity > 0 and m.day >= start]
        bought = sum(m.quantity for m in new)
        fresh = min(bought, one.left)
        paid = sum(m.quantity * m.price for m in new) / bought if new else 0.0
        base = (fresh * paid + (one.left - fresh) * before) / one.left
    return (now - base) * one.left * one.point_value * (-1 if one.short else 1)


def _moved(one: Position, closes: list[tuple[date, float]], start: date, day: date) -> float | None:
    """Value now and money from sales, less value at the start and money for purchases."""
    before, left = one.before(start), one.left
    was = _close_before(closes, start) if before else 0.0
    if was is None or (left and not closes):
        return None
    now = closes[-1][1] if left else 0.0
    inside = [m for m in one.moves if start <= m.day <= day]
    paid = sum(m.quantity * m.price for m in inside)
    change = left * now - before * was - paid
    return change * one.point_value * (-1 if one.short else 1) - sum(m.charges for m in inside)


def _add(
    begin: dict[str, date], positions: Sequence[Position], prices: dict, day: date
) -> dict[str, float | None]:
    found: dict[str, float | None] = {}
    for period, start in begin.items():
        parts = [_moved(p, prices.get(id(p), []), start, day) for p in positions
                 if p.left or p.last_day >= start]  # fmt: skip
        found[period] = None if None in parts else sum(parts)
    return found


def _close_before(closes: list[tuple[date, float]], start: date) -> float | None:
    held = [(d, c) for d, c in closes if d < start]
    if not held or (start - held[-1][0]).days > NEAR_DAYS or math.isnan(held[-1][1]):
        return None
    return held[-1][1]

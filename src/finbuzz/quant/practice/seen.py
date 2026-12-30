"""What the market did on the days that an account has missed: prices, splits, dividends.

It is read once, before the transaction that works a day, because that one may last five seconds.
A day whose prices have not come yet is told from a day on which a share did not trade.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from finbuzz.core.contracts import SourceRef
from finbuzz.data import quality
from finbuzz.data.adjust import by_day, place
from finbuzz.data.contracts import Bar, DataGap
from finbuzz.data.order import over, settled
from finbuzz.finance.money import exact, paise
from finbuzz.quant import store
from finbuzz.quant.fills import TINY, DayBar, usable_from
from finbuzz.quant.practice.account import SHARES_CHANGE
from finbuzz.services import saving
from finbuzz.services.kit import CannotDo, Context, plain

BEFORE = timedelta(60)
"""So far back a split or dividend is still found that its source named late. Our choice."""
AFTER = timedelta(20)
"""Calendar days in which the money of a sale has arrived for certain."""
PAID, BANDS = "settlement.equity_days", "circuit.share_bands"
NO_RULE = "no_rule_for_day"


class Event(NamedTuple):
    symbol: str
    day: date
    """The market day on which it counts. For a split the day on which the prices show it."""
    kind: str
    value: Decimal
    source: dict


@dataclass(frozen=True)
class Seen:
    """The market on one day, as far as it touches one account."""

    day: date
    market: str
    asked: frozenset[str]
    """The symbols that somebody looked for. About any other nothing is known here."""
    bars: Mapping[str, DayBar] = field(default_factory=dict)
    """The real prices of the day. A share without them did not trade."""
    last: Mapping[str, Decimal] = field(default_factory=dict)
    """The newest real close up to the day, in shares of the day."""
    events: tuple[Event, ...] = ()
    """Up to the day, oldest first. Those of earlier days may have become known since."""
    rows: Mapping[str, Sequence[Bar]] = field(default_factory=dict)
    sources: Mapping[str, dict] = field(default_factory=dict)
    paid_on: date | None = None
    """The first day on which the money of a sale on this day can buy again."""
    waits: Mapping[str, str] = field(default_factory=dict)
    """Shares whose price of the day has not come yet, and why that is so."""
    doubts: Mapping[str, str] = field(default_factory=dict)
    """Shares whose price jumped so far that a split may be missing."""
    notes: tuple[str, ...] = ()

    def close_before(self, symbol: str, day: date) -> Decimal | None:
        """The last real close before that day, in shares of its own day."""
        rows = [r for r in self.rows.get(symbol, ()) if r.day < day]
        return _quoted(exact(rows[-1].close)) if rows else None


def read(
    ctx: Context, market: str, symbols: Collection[str], days: Sequence[date], until: date,
    past: bool = False,
) -> dict[date, Seen]:  # fmt: skip
    """One `Seen` for each of `days`. `until` is the newest market day that is over. `past`: these
    days were long ago, so a price that is not there will not come any more."""
    if not days:
        return {}
    asked = sorted(symbols)
    ctx.progress("Reading the prices of the days since then")
    raw = ctx.step(
        "market days", lambda: _raw(ctx, market, asked, days, until),
        {"symbols": asked, "days": [f"{d}" for d in days]},
    )  # fmt: skip
    return {day: _seen(ctx, market, asked, day, until, raw, past) for day in days}


def _raw(ctx: Context, market: str, symbols: list[str], days: Sequence[date], until: date) -> dict:
    after = _sessions_after(ctx, market, days, until)
    if not symbols:
        return {"rows": {}, "events": {}, "sources": {}, "gaps": {}, "notes": [], **after}
    # On its own, so that only the sources of these prices are asked for their leave.
    other = Context(ctx.run, ctx.data._data, ctx.prefix)
    found, gaps = other.data.many_bars(
        symbols, days[0] - BEFORE, until, market=market, adjusted=False
    )
    events, notes = {}, []
    for symbol, bars in found.items():
        events[symbol], said = _events(other, market, symbol, bars.rows)
        notes += said
    if found:
        store.allowed(other, "paper_trading")
    for source in other.sources.values():
        ctx.source(source)
    return {
        # A day whose prices cannot be true has none yet.
        "rows": {s: [r.model_dump(mode="json") for r in b.rows if not quality.impossible([r])]
                 for s, b in found.items()},
        "sources": {s: plain(b.source.model_dump()) for s, b in found.items()},
        "events": events, "gaps": {s: g.reason.rstrip(".") for s, g in gaps.items()},
        "notes": notes, **after,
    }  # fmt: skip


def _sessions_after(ctx: Context, market: str, days: Sequence[date], until: date) -> dict:
    """The market days from the first one on, for as long as the calendar is known."""
    first, last = days[0], max(until, days[-1])
    try:
        found = ctx.data.trading_days(first, last + AFTER, market=market)
    except DataGap:  # Next year's holidays are not known yet.
        found = ctx.data.trading_days(first, last, market=market)
    return {"sessions": [f"{d}" for d in found]}


def _events(
    ctx: Context, market: str, symbol: str, rows: Sequence[Bar]
) -> tuple[list[dict], list[str]]:
    """What happened to a share, each on the day that its real prices show. Sources differ by some
    days about a split, and a day too early would double the account for a day."""
    first = rows[0].day
    try:
        held = ctx.data.actions(symbol, market=market)
    except DataGap as gap:
        return [], [f"Nobody can say whether {symbol} had a split or dividend: "
                    f"{gap.reason.rstrip('.')}."]  # fmt: skip
    notes, new = list(getattr(held, "notes", ())), [a for a in held if a.ex_day > first]
    shown = {
        day: place(list(rows), day, factor)
        for day, factor in by_day((a.ex_day, a.value) for a in new if a.kind in SHARES_CHANGE)
    }
    made = []
    for one in new:
        day = shown[one.ex_day] if one.kind in SHARES_CHANGE else one.ex_day
        if day is None:
            notes.append(f"A {one.kind} of {symbol} is named for {one.ex_day:%d %b %Y}, and its "
                         "prices do not show it. The account does not count it.")  # fmt: skip
            continue
        made.append({"day": f"{day}", "kind": one.kind, "value": str(one.value),
                     "source": plain(one.source.model_dump())})  # fmt: skip
    return made, notes


# One day of it


def _seen(
    ctx: Context, market: str, asked: list[str], day: date, until: date, raw: dict, past: bool
) -> Seen:  # fmt: skip
    sessions = [date.fromisoformat(d) for d in raw["sessions"]]
    rows = {s: [Bar.model_validate(r) for r in held] for s, held in raw["rows"].items()}
    events = sorted(
        (Event(s, date.fromisoformat(e["day"]), e["kind"], exact(e["value"]), e["source"])
         for s, held in raw["events"].items() for e in held if e["day"] <= f"{day}"),
        key=lambda e: (e.day, e.kind != "dividend", e.symbol),
    )  # fmt: skip
    bars, last, doubts, waits = {}, {}, {}, {}
    for symbol in asked:
        mine = [r for r in rows.get(symbol, ()) if r.day <= day]
        splits = by_day((e.day, float(e.value)) for e in events
                        if e.symbol == symbol and e.kind in SHARES_CHANGE)  # fmt: skip
        if made := _bar(mine, splits, day):
            bars[symbol] = made
            if fault := _unnamed(made, splits):
                doubts[symbol] = fault
        elif (
            why := raw["gaps"].get(symbol, "")
            if past
            else _not_there(market, symbol, rows.get(symbol, []), day, until, sessions, raw)
        ):
            waits[symbol] = why
        if mine:
            last[symbol] = _since(mine[-1], splits)
    return Seen(
        day, market, frozenset(asked), bars, last, tuple(events), rows, raw["sources"],
        _paid_on(ctx, market, day, sessions), waits, doubts, tuple(dict.fromkeys(raw["notes"])),
    )  # fmt: skip


def _since(row: Bar, splits: Sequence[tuple[date, float]]) -> Decimal:
    """Its close, in shares of today."""
    price = exact(row.close)
    for day, factor in splits:
        if day > row.day:
            price /= exact(factor)
    return _quoted(price)


def _quoted(price: Decimal) -> Decimal:
    """As fills.DayBar has it: a source gives 1499.949951171875 for 1499.95."""
    return paise(price) if price >= 1 else price.quantize(TINY)


def _bar(rows: list[Bar], splits: Sequence[tuple[date, float]], day: date) -> DayBar | None:
    if len(rows) < 2 or rows[-1].day != day:
        return None
    before, now = rows[-2:]
    ends = (now.open, now.close)
    return DayBar(
        day=day, open=now.open, high=max(now.high, *ends), low=min(now.low, *ends),
        close=now.close, volume=now.volume, last_close=_since(before, splits),
    )  # fmt: skip


def _unnamed(bar: DayBar, splits: Sequence[tuple[date, float]]) -> str:
    def flat(day: date, price: Decimal) -> Bar:
        p = float(price)
        return Bar(day=day, open=p, high=p, low=p, close=p, volume=0)

    # A split moves the opening too. A share that fell during the day fell.
    pair = [flat(bar.day - timedelta(1), bar.last_close), flat(bar.day, bar.open)]
    # Also a jump of another size: a bonus of 1 for 2 takes a third off the price.
    return next((f.text for f in quality.jumps(pair, [d for d, _ in splits])), "")


def _not_there(
    market: str, symbol: str, rows: Sequence[Bar], day: date, until: date,
    sessions: Sequence[date], raw: dict,
) -> str:  # fmt: skip
    """Why the price may still come. Empty: the share did not trade on that day."""
    if any(r.day > day for r in rows) or any(r.day == day for r in rows):
        return ""
    later = sum(day < d <= until for d in sessions)
    # No answer is never "it did not trade", however old the day is: the source may be down today.
    if symbol in raw["gaps"]:
        return raw["gaps"][symbol]
    _, final = settled(market, day, saving.now(market))
    answered = SourceRef.model_validate(raw["sources"][symbol]).retrieved_at
    if later and answered >= final:
        return ""
    newest = f"{rows[-1].day:%d %b %Y}" if rows else "an earlier time"
    return f"the newest price that {raw['sources'][symbol]['provider']} gives is of {newest}"


def _paid_on(ctx: Context, market: str, day: date, sessions: Sequence[date]) -> date:
    settle = _settles(ctx, day) if market == "IN" else 1
    try:
        return usable_from(day, sessions, settle)
    except ValueError:
        if settle == 1:  # No market day lies between, so for every order this is the same day.
            return day + timedelta(1)
        raise CannotDo("the coming market days are not known, so nobody can say when the money of "
                       "a sale arrives", "no_holiday_list", "missing") from None  # fmt: skip


def _settles(ctx: Context, day: date) -> int:
    """On days before the rule book begins the oldest rule counts, as in a test."""
    try:
        return int(ctx.data.rule(PAID, day).value)
    except DataGap as gap:
        if gap.reason_code != NO_RULE:
            raise
    return int(ctx.data.rule(PAID).value)


def finished(market: str) -> date:
    """The newest calendar day that is over in this market."""
    return over(market, saving.now(market))

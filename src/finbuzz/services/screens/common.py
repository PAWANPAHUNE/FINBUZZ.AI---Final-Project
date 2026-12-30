"""What every screen shares: a list of shares, a day, and an account of those left out."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal, Self

from pydantic import Field, model_validator

from finbuzz.data import order
from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.kit import CannotDo, Context, Fact, Given, Table
from finbuzz.services.market.common import newest_priced, not_there
from finbuzz.services.priced import corrected_only
from finbuzz.services.theses.store import Symbol
from finbuzz.services.unknown import pointed

SERVICE = "Stock Discovery & Screening"
MOST_SHARES = 550
US_TUNED = (
    "The thresholds come from American shares and are not calibrated for India. They were not "
    "tested here: a high grade says that a share fits the method, not that it will rise."
)
Market = Literal["IN", "US"]


class ListInput(Given):
    index: str = Field(
        "", max_length=30, description="All members of this index on that day, such as NIFTY50"
    )
    symbols: list[Symbol] = Field(
        [], max_length=MOST_SHARES, description="Or your own list of exchange symbols"
    )
    on: date | None = Field(
        None, description="The day to screen as it stood then. Empty: the last finished day"
    )
    market: Market = Field("IN", description="IN for India, US for the United States")

    @model_validator(mode="after")
    def _one_list(self) -> Self:
        if bool(self.index) == bool(self.symbols):
            raise ValueError("give an index or your own list of symbols, one of the two")
        if self.index and self.market != "IN":
            raise ValueError("members of an index are known for India only. Give a list")
        return self


@dataclass
class World:
    """The shares of one list as they were known at the end of `day`."""

    day: date
    market: str
    asked: list[str]
    bars: dict[str, Bars]
    left: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    young: dict[str, int] = field(default_factory=dict)
    """Shares with fewer days of prices than the method looks at, and how many they have."""
    whole: int = 0

    def leave_out(self, symbol: str, why: str) -> None:
        self.bars.pop(symbol, None)
        self.young.pop(symbol, None)
        self.left[symbol] = why

    def facts(self, passed: int | None = None) -> list[Fact]:
        made = [
            Fact(label="Day", value=self.day),
            Fact(label="Shares looked at", value=len(self.asked)),
            Fact(label="With enough data", value=len(self.bars)),
            Fact(label="Left out", value=len(self.left)),
        ]
        return made if passed is None else [Fact(label="Shares that fit", value=passed), *made]

    def tables(self) -> list[Table]:
        made = []
        if self.young:
            made.append(Table(
                title=f"Judged on a short history, the method looks at {self.whole} days",
                columns=["Share", "Days of prices"],
                rows=[[*x] for x in sorted(self.young.items())],
            ))  # fmt: skip
        if self.left:
            made.append(Table(title="Left out and why", columns=["Share", "Why"],
                              rows=[[s, why] for s, why in sorted(self.left.items())]))  # fmt: skip
        return made

    @property
    def rest(self) -> str:
        """The end of a first line: what could not be looked at, or not in full."""
        said = ""
        if self.young:
            said += f" {len(self.young)} had too short a history for the whole check, listed below."
        if self.left:
            said += f" {len(self.left)} could not be looked at, listed below with the reason."
        return said

    @property
    def limits(self) -> dict:
        """`status` and `reason_code` of an answer: a share left out may have fitted."""
        return {"status": "partial", "reason_code": "shares_left_out"} if self.left else {}


def last_day(ctx: Context, on: date | None, market: str) -> tuple[date, list[str]]:
    """The last trading day up to `on` whose prices are final, and what is unsure about it. When no
    day was asked for and the source is a little late, it is the newest day that has prices."""
    done = order.over(market, datetime.now(UTC))
    if on and on > done:
        raise CannotDo(f"the prices of {on:%d %b %Y} are not final yet. The last finished day is "
                       f"{done:%d %b %Y} or earlier", "on")  # fmt: skip
    day = on or done
    days = ctx.data.trading_days(day - timedelta(14), day, market=market)
    if not days:
        raise DataGap("no_trading_day", f"no trading day is known shortly before {day:%d %b %Y}")
    if on:
        return days[-1], list(days.notes)
    newest = newest_priced(ctx, list(days), market)
    late = [not_there(days[-1], newest)] if newest < days[-1] else []
    return newest, [*late, *days.notes]


def load(
    ctx: Context, given: ListInput, sessions: int, least: int | None = None, whole: int = 0
) -> World:
    """Prices corrected for splits and bonuses known by then. A share that has fewer than `least`
    sessions, or did not trade on the day itself, is left out and said. One with fewer than
    `whole`, the days that the method looks at, stays and is named."""
    day, notes = last_day(ctx, given.on, given.market)
    if given.index:
        members = [i.symbol for i in ctx.data.members(given.index, day)]
    else:
        members = list(given.symbols)
        ctx.own("your list of shares")
    asked = sorted(dict.fromkeys(members))
    ctx.progress("Getting the prices of the list")
    start = day - timedelta(sessions * 7 // 5 + 25)
    found, gaps = corrected_only(
        *ctx.data.many_bars(asked, start, day, market=given.market, known_on=day)
    )
    world = World(day, given.market, asked, dict(sorted(found.items())),
                  {s: (g if given.index else pointed(g)).reason for s, g in gaps.items()},
                  notes, whole=whole)  # fmt: skip
    needed = least or sessions
    for symbol, bars in list(world.bars.items()):
        if bars.last.day != day:
            world.leave_out(symbol, f"no price on that day; the last is of {bars.last.day}")
        elif len(bars.rows) < needed:
            world.leave_out(symbol, f"only {len(bars.rows)} days of prices, {needed} are needed")
        elif len(bars.rows) < whole:
            world.young[symbol] = len(bars.rows)
    if not world.bars:
        why = next(iter(world.left.values()), "the list is empty")
        raise DataGap("no_shares", f"no share of the list can be screened on that day ({why})")
    if given.index:
        world.notes.append(
            "Members are those of the newest list known on that day. Shares that left the "
            "exchange are in it only if that list was saved then."
        )
    return world


BANDS = (5.0, 10.0, 20.0)


def usual_limit(move: float) -> float | None:
    """The usual daily limit that this move in percent has reached, up or down."""
    return next((b for b in BANDS if abs(abs(move) - b) <= 0.15), None)


def may_be_locked(bars: Bars) -> str:
    """At its daily limit a share often has no seller, so nobody could have bought it."""
    if bars.market != "IN" or len(bars.rows) < 2:
        return ""
    last, before = bars.rows[-1], bars.rows[-2]
    move = 100 * (last.close / before.close - 1)
    if usual_limit(move) and move > 0 and last.close == last.high:
        return "closed at its high, at a usual upper limit: buying may have been impossible"
    if usual_limit(move) and move < 0 and last.close == last.low:
        return "closed at its low, at a usual lower limit: selling may have been impossible"
    return ""

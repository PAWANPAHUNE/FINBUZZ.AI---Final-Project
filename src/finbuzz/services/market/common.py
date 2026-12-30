"""What the market readings share: the day they speak for, index prices and members of the past."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from typing import Literal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.data.order import settled
from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.market.saves import MEMBERS
from finbuzz.services.priced import corrected, corrected_only
from finbuzz.services.saving import local_day

SERVICE = "Market Intelligence"
Market = Literal["IN", "US"]
US_LIMITS = (
    "The method and its limits come from an open project and were chosen on the US market. "
    "They are not calibrated for India, so read the direction rather than the exact score."
)
PRICED, JUDGED = 0.98, 0.90
"""Parts of the members that need a price on a day, and enough earlier prices to be judged. The
second is lower because an index takes in newly listed companies. Our own choice."""
SHOWS_THE_DAY = {"IN": "NIFTY50", "US": "SP500"}
MOST_BEHIND = 3
"""Trading days that a source may be late before there is no reading. Our own choice."""
INDICES = {
    "NIFTY50": "Nifty 50", "NIFTYNEXT50": "Nifty Next 50", "NIFTY500": "Nifty 500",
    "NIFTYBANK": "Nifty Bank", "NIFTYIT": "Nifty IT", "NIFTYAUTO": "Nifty Auto",
    "NIFTYPHARMA": "Nifty Pharma", "NIFTYFMCG": "Nifty FMCG", "NIFTYMETAL": "Nifty Metal",
    "NIFTYREALTY": "Nifty Realty", "NIFTYENERGY": "Nifty Energy", "NIFTYMEDIA": "Nifty Media",
    "NIFTYINFRA": "Nifty Infrastructure", "NIFTYPSUBANK": "Nifty PSU Bank",
}  # fmt: skip


def title(index: str) -> str:
    """The name that people use. A share keeps its symbol."""
    return INDICES.get(index, index)


def members_gap(index: str, gap: DataGap) -> CannotDo:
    """Why nobody can say who is in the index, and what helps when the list is too old."""
    said = gap.reason.split(". Save", 1)[0].replace(index, title(index))
    if gap.reason_code == "members_old":
        said = f"{said}. {MEMBERS}"
    return CannotDo(said, gap.reason_code, "missing")


ON = Field(None, description="Read the market as it was known after the close of this day. Left "
                             "out, it is the last day with final prices")  # fmt: skip


class OnDay(Given):
    on: date | None = ON


def last_session(ctx: Context, on: date | None, market: str = "IN") -> date:
    """The last trading day up to `on` that is over, whether or not its prices are here."""
    return _sessions(ctx, on, market)[-1]


def reading_day(ctx: Context, on: date | None, market: str = "IN") -> date:
    """The day that a reading of prices speaks for. A free source is often a day behind: when no
    day was asked for, it is then the newest day that has prices, and `behind` says so."""
    days = _sessions(ctx, on, market)
    return days[-1] if on else newest_priced(ctx, days, market)


def newest_priced(ctx: Context, days: Sequence[date], market: str) -> date:
    """The newest of `days` that has prices, as the main index shows it. A source that is further
    behind than MOST_BEHIND gives the last day, so that the reading says what is missing."""
    try:
        rows = ctx.data.bars(SHOWS_THE_DAY[market], days[0], days[-1], market=market).rows
    except DataGap:
        return days[-1]  # The reading itself will say what is missing.
    newest = {r.day for r in rows}
    return next((d for d in reversed(days[-1 - MOST_BEHIND :]) if d in newest), days[-1])


def behind(ctx: Context, on: date | None, day: date, market: str = "IN") -> list[str]:
    """A note for a reading that had to take an earlier day, else nothing."""
    if on == local_day(market) and day < on and on in trading_days(ctx, on, on, market):
        return [f"The prices of {say_day(on)} are not final yet, so this is the reading of "
                f"{say_day(day)}. Run it again after the close."]  # fmt: skip
    if on or (last := last_session(ctx, on, market)) <= day:
        return []
    return [not_there(last, day)]


def not_there(last: date, day: date) -> str:
    return (f"The prices of {say_day(last)} are not there yet, so this is the reading of "
            f"{say_day(day)}. Run it again later for the newer day.")  # fmt: skip


def _sessions(ctx: Context, on: date | None, market: str) -> list[date]:
    today = local_day(market)
    if on and on > today:
        raise CannotDo(f"{on:%d %b %Y} has not come yet", "future_day")
    last, _ = settled(market, min(on or today, today), datetime.now(UTC))
    days = trading_days(ctx, last - timedelta(20), last, market)
    if not days:
        raise CannotDo("no trading day is known in the weeks before", "no_trading_day", "missing")
    return days


def trading_days(ctx: Context, start: date, end: date, market: str = "IN") -> list[date]:
    try:
        return list(ctx.data.trading_days(start, end, market=market))
    except DataGap as gap:
        raise CannotDo(f"the trading days are not known: {gap.reason}", gap.reason_code,
                       "missing") from gap  # fmt: skip


def short_days(ctx: Context, days: Sequence[date], market: str = "IN") -> set[date]:
    """Sessions out of the ordinary, such as the hour of Muhurat trading: their volume says
    nothing. They lie on a weekend or on a day that the list of holidays calls closed."""
    found = {d for d in days if d.weekday() >= 5}
    for year, held in groupby(sorted(days), key=lambda d: d.year):
        try:
            closed = ctx.data.rule(f"calendar.{market.lower()}.holidays", date(year, 6, 30)).value
        except DataGap:
            continue
        listed = {str(d) for d in closed}  # type: ignore[union-attr]
        found |= {d for d in held if str(d) in listed}
    return found


def frame(bars: Bars) -> pd.DataFrame:
    rows = [(r.open, r.high, r.low, r.close, r.volume) for r in bars.rows]
    on = pd.DatetimeIndex([r.day for r in bars.rows])
    return pd.DataFrame(rows, on, columns=["open", "high", "low", "close", "volume"], dtype=float)


def index_rows(ctx: Context, symbol: str, day: date, days: int, market: str = "IN") -> pd.DataFrame:
    """Daily prices up to `day` as known on it, about `days` trading days of them."""
    start = day - timedelta(int(days * 1.5) + 15)
    found = corrected(ctx.data.bars(symbol, start, day, market=market, known_on=day))
    return frame(found).tail(days)


@dataclass(frozen=True)
class Universe:
    closes: pd.DataFrame
    member: pd.DataFrame
    """Was the share in the index on that day?"""
    gaps: dict[str, DataGap]
    bars: Mapping[str, Bars]

    def column(self, name: str) -> pd.DataFrame:
        """Corrected open, high, low, close or volume of every share, by day."""
        return _column(self.bars, name, self.member)

    @property
    def priced(self) -> pd.Series:
        """Part of the members of each day that have a price on it."""
        return (self.member & self.closes.notna()).sum(axis=1) / self.member.sum(axis=1)


def roster(ctx: Context, index: str, days: Sequence[date]) -> pd.DataFrame:
    """Members of each day. The list is looked up on the first trading day of each month."""
    parts = []
    for _, held in groupby(days, key=lambda d: (d.year, d.month)):
        month = list(held)
        names = sorted({i.symbol for i in ctx.data.members(index, month[0])})
        parts.append(pd.DataFrame(True, index=pd.DatetimeIndex(month), columns=names))
    return pd.concat(parts).fillna(False).astype(bool).sort_index(axis=1)


def _only(ctx: Context, index: str, days: Sequence[date], day: date) -> pd.DataFrame:
    """The members of one day, counted on each of `days`."""
    names = sorted({i.symbol for i in ctx.data.members(index, day)})
    return pd.DataFrame(True, index=pd.DatetimeIndex(days), columns=names)


def universe(
    ctx: Context, index: str, day: date, days: int, of_the_day: bool = False
) -> Universe:  # fmt: skip
    """Corrected closes of everybody who was in the index in the last `days` trading days.
    `of_the_day`: the members of `day` count for all of them, when no earlier lists are known."""
    on = trading_days(ctx, day - timedelta(int(days * 1.5) + 15), day)[-days:]
    ctx.progress("Reading the members of each month")
    try:
        member = _only(ctx, index, on, day) if of_the_day else roster(ctx, index, on)
    except DataGap as gap:
        raise members_gap(index, gap) from gap
    ctx.progress("Reading the prices")
    names = list(member.columns)
    found, gaps = corrected_only(*ctx.data.many_bars(names, on[0], day, known_on=day))
    return Universe(_column(found, "close", member), member, gaps, found)


def _column(bars: Mapping[str, Bars], name: str, like: pd.DataFrame) -> pd.DataFrame:
    held = {
        s: pd.Series({pd.Timestamp(r.day): getattr(r, name) for r in b.rows})
        for s, b in bars.items()
    }
    return pd.DataFrame(held).reindex(index=like.index, columns=like.columns).astype(float)


SECTORS = ("NIFTYBANK", "NIFTYIT", "NIFTYPHARMA", "NIFTYFMCG", "NIFTYAUTO", "NIFTYMETAL",
           "NIFTYREALTY", "NIFTYENERGY", "NIFTYMEDIA")  # fmt: skip


def sector_of(ctx: Context, names: Sequence[str], day: date) -> dict[str, str]:
    """The Nifty sector index each share is in, the first one that holds it. Some are in none."""
    found: dict[str, str] = {}
    for index in SECTORS:
        try:
            held = {i.symbol for i in ctx.data.members(index, day)}
        except DataGap:
            continue
        found = {**{n: index for n in names if n in held}, **found}
    return found


def usable(held: Universe, judged: pd.DataFrame) -> pd.Series:
    """The days on which enough members have a price and enough can be judged."""
    share = judged.sum(axis=1) / held.member.sum(axis=1)
    return (held.priced >= PRICED) & (share >= JUDGED)


def next_step(gaps: Iterable[DataGap]) -> str:
    """What a person can do about prices that are missing. A clause, to end the sentence that says
    what is missing."""
    if any(g.status == "provider_error" for g in gaps):
        return "try again later, as a price source does not answer at the moment"
    return "see on the page Sources which source gives such prices and what it needs"


def no_price(ctx: Context, name: str, day: date, days: int) -> CannotDo:
    """Why an index has no usable prices up to that day. A source that does not work at the moment
    is named, because asking again later then helps."""
    try:
        index_rows(ctx, name, day, days)
    except DataGap as gap:
        return CannotDo(f"Daily prices of the {title(name)} are missing: {next_step([gap])}. What "
                        f"was found: {gap.reason.replace(name, title(name))}", gap.reason_code,
                        gap.status)  # fmt: skip
    return CannotDo(
        f"the {title(name)} has no price on {say_day(day)}: choose an earlier trading "
        "day, or try again once that day's prices are in",
        "old_prices",
        "missing",
    )


def too_few(held: Universe, judged: pd.DataFrame, index: str) -> CannotDo:
    """Why there is no reading for the last day, with the shares that are missing."""
    members = held.member.iloc[-1]
    names = members[members].index
    without = [s for s in names if pd.isna(held.closes[s].iloc[-1])]
    young = [s for s in names if s not in without and not judged[s].iloc[-1]]
    of = f"of {len(names)} members of {title(index)}"
    # A few without a price are allowed: name the shortfall that stopped the reading.
    unpriced = len(names) - len(without) < PRICED * len(names)
    short = (f"Prices are missing for {len(without)} {of}" if unpriced
             else f"{len(young)} {of} have too few earlier prices")  # fmt: skip
    step = next_step(held.gaps.values()) if unpriced else (
        "choose another index, as these were listed too recently or their source gives too short "
        "a history"
    )  # fmt: skip
    said = (
        f"{short}: {step}. "
        f"{len(names) - len(without)} of {len(names)} members have a price on that day and "
        f"{int(judged.iloc[-1].sum())} have the earlier prices the method needs. It needs "
        f"{PRICED:.0%} and {JUDGED:.0%}"
    )
    for what, missing in (("no price", without), ("too few earlier prices", young)):
        if missing:
            said += f"; {what}: {', '.join(missing[:8])}" + (
                " and others" if len(missing) > 8 else ""
            )
    # A source that does not work at the moment is the reason, and asking again later helps.
    down = next((g for s in without if (g := held.gaps.get(s)) and g.status != "missing"), None)
    if down:
        return CannotDo(f"{said}. {down.reason}", "too_few_members", down.status)
    return CannotDo(said, "too_few_members", "missing")


def say_day(day: date) -> str:
    return f"{day:%d %b %Y}"

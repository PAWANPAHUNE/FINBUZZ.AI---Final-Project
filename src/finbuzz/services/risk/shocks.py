"""What is coming up for your shares, and what the great falls of the past would do to them."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.finance import risk
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.portfolio import book as saved
from finbuzz.services.portfolio.asked import OR_WHICH
from finbuzz.services.priced import corrected_only, priced
from finbuzz.services.risk import quotes
from finbuzz.services.risk.common import (
    INDEX,
    MARKET,
    MONEY,
    SAMPLE,
    SERVICE,
    Market,
)  # fmt: skip
from finbuzz.services.risk.held import FUND_PAYS, Held, Worth, read
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

REACH = "the data does not say how far its list of company dates reaches"
BEFORE_DAYS = 12
"""A window may start on a holiday, so prices are read from a little earlier."""


class EventsInput(Given):
    symbols: list[Symbol] = Field(
        [], max_length=300, description="Shares you hold or want to buy, one on each line"
    )
    portfolio: str = OR_WHICH
    days: int = Field(10, ge=1, le=120, description="Look this many calendar days ahead")
    market: Market = MARKET

    @model_validator(mode="after")
    def _asks_for_something(self) -> Self:
        if not self.symbols and not self.portfolio:
            raise ValueError("enter a share or choose a saved portfolio")
        return self


@capability(
    id="risk.events", service=SERVICE, title="Events ahead",
    does="Results, dividends, board meetings and market events ahead for your shares",
    items=("X-AT-060",), private=True, example={"symbols": ["INFY", "HDFCBANK"], "days": 10},
)  # fmt: skip
def events(ctx: Context, given: EventsInput) -> Answer:
    market, lost, facts, more_notes = given.market, [], [], []
    # The calendar has the names of today, and a journal may have an old one.
    wanted = {quotes.name(ctx, s, market) or s for s in given.symbols}
    if given.portfolio:
        book = saved.load(ctx, given.portfolio)
        wanted |= {p.symbol for p in book.positions if p.symbol and not p.why and p.quantity > 0}
        lost = [p.name for p in book.lost]
        market, facts, more_notes = book.market, book.used, list(book.notes)
        if not wanted:
            raise CannotDo(f"nothing in {book.title} was matched to a security", "not_matched")
    today = local_day(market)
    until = today + timedelta(given.days)
    found = ctx.data.events(today, until, market=market)
    mine = [e for e in found if e.symbol in wanted]
    all_ = [e for e in found if not e.symbol]
    rows = [[e.day, e.symbol or "whole market", e.kind, e.title] for e in (*mine, *all_)]
    hit = sorted({e.symbol for e in mine})
    unsure = getattr(found, "notes", (REACH,))
    more = ", but it does not hold every day" if unsure else ""
    partial = "days_missing" if unsure else "not_matched" if lost else ""
    return Answer(
        headline=f"{len(hit)} of {len(wanted)} shares have an event by {until:%d %b %Y}{more}."
        if hit else f"This calendar has no event of your shares until {until:%d %b %Y}{more}.",
        facts=[Fact(label="Shares with an event", value=len(hit)),
               Fact(label="Events of the whole market", value=len(all_)),
               Fact(label="Next event of a share", value=mine[0].day if mine else "none found"),
               *facts],
        tables=[Table(title="Events", columns=["Day", "For", "Kind", "What"], rows=rows)],
        notes=[*(f"{note.rstrip('.')}." for note in unsure),
               "A calendar can miss an event or a changed day. Nothing found is not proof that "
               "nothing comes.",
               *([f"Not looked up, because nobody matched them: {', '.join(lost)}."] if lost
                 else []), *more_notes],
        status="partial" if partial else "ok", reason_code=partial, as_of=today, market=market,
        data={"with_event": hit, "unsure": list(unsure), "without": sorted(wanted - set(hit)),
              "events": [{"day": r[0], "for": r[1], "kind": r[2], "title": r[3]} for r in rows]},
    )  # fmt: skip


@dataclass(frozen=True)
class Window:
    name: str
    start: date
    """The high of the main index before the fall."""
    end: date
    """Its low."""


# High and low by closing price of the Nifty 50 (S&P 500 for the US). Written down from general
# knowledge and not yet compared with index prices; the answer says so.
WINDOWS: dict[str, dict[str, Window]] = {
    "IN": {
        "2008": Window("Financial crisis 2008", date(2008, 1, 8), date(2008, 10, 27)),
        "2015": Window("China scare 2015 to 2016", date(2015, 3, 3), date(2016, 2, 25)),
        "2018": Window("Credit scare 2018", date(2018, 8, 28), date(2018, 10, 26)),
        "2020": Window("Pandemic 2020", date(2020, 1, 14), date(2020, 3, 23)),
        "2022": Window("Rate rises 2021 to 2022", date(2021, 10, 18), date(2022, 6, 17)),
        "2024": Window("Fall of 2024 to 2025", date(2024, 9, 26), date(2025, 3, 4)),
    },
    "US": {
        "2008": Window("Financial crisis 2007 to 2009", date(2007, 10, 9), date(2009, 3, 9)),
        "2020": Window("Pandemic 2020", date(2020, 2, 19), date(2020, 3, 23)),
        "2022": Window("Rate rises 2022", date(2022, 1, 3), date(2022, 10, 12)),
    },
}


class SectorIndex(Given):
    sector: str = Field(min_length=1, max_length=100, description="Name of the sector")
    index: Symbol = Field(description="Index of that sector, such as NIFTYBANK")


class CrisisInput(Held):
    crisis: Literal["all", "2008", "2015", "2018", "2020", "2022", "2024", "own"] = Field(
        "all", description="Which fall to replay; own: the days you enter below"
    )
    start: date | None = Field(None, description="Only for own: last day before the fall")
    end: date | None = Field(None, description="Only for own: last day of the fall")
    sector_indexes: Annotated[list[SectorIndex], Field(max_length=60)] = Field(
        [], description="Index whose fall stands in for shares of a sector that came later"
    )
    index: Symbol | None = Field(
        None, description="Stands in where no sector index fits; left out, the main index"
    )
    market: Market = MARKET


@capability(
    id="risk.crisis_replay", service=SERVICE, title="Crisis replay",
    does="What 2008, 2020 and other falls would have done to what you hold, typed or saved",
    items=("N-42",), private=True, example={"holdings": SAMPLE, "crisis": "2020"},
)  # fmt: skip
def crisis_replay(ctx: Context, given: CrisisInput) -> Answer:
    held = read(ctx, given, given.market)
    windows = _windows(given, held.market)
    indexes = {s.sector.casefold(): s.index for s in given.sector_indexes}
    main = given.index or INDEX[held.market]
    # What is in a fund, or who stands behind a bond, nobody here knows. No index speaks for it.
    stands_in = {s: indexes.get(held.sector[s].casefold(), main)
                 for s in held.value if s not in held.closed}  # fmt: skip
    replays, gaps = [], {}
    for window in windows:
        try:
            replays.append(_replay(ctx, window, held, stands_in))
        except DataGap as gap:
            gaps[window.name] = gap.reason
    if not replays:
        raise DataGap("no_prices", f"no prices for these falls: {next(iter(gaps.values()))}")
    total, money = held.total, MONEY[held.market]
    blank = sorted({s for r in replays for s in r["unknown"]})
    worst = min(replays, key=lambda r: r["with_stand_in"] or r["loss"])
    whole = all(r["covered"] > 1 - 1e-9 for r in replays) and not gaps
    fall, only = worst["loss"], ""
    if worst["with_stand_in"] is not None:
        fall = worst["with_stand_in"]
        only = ", with an index for the shares not listed then" if worst["covered"] < 1 else ""
    elif worst["covered"] < 1:
        only = ", counting only what had a price then"
    unsure = held.unsure if whole else "not_listed_then"
    return Answer(
        headline=f"{worst['name']} would have taken {show(round(-fall), money)} of "
        f"{show(round(total), money)}{only}.",
        facts=[
            Fact(label="Value then" if given.on else "Value today", value=round(total, 2),
                 unit=money),
            Fact(label="Worst loss of shares that existed then", unit=money,
                 value=round(min(r["loss"] for r in replays), 2),
                 how="value today x price change from high to low of the index"),
            Fact(label="Part of the value that existed then", unit="%",
                 value=round(100 * worst["covered"], 1), how="in the fall named above"),
            *held.facts,
        ],
        tables=[
            Table(
                title="Falls", units=["", "", "", money, "%", money, "%"],
                columns=["Fall", "From", "To", "Loss of shares listed then", "Part listed then",
                         "Loss with an index for the rest", "Lowest point on the way"],
                rows=[[r["name"], r["start"], r["end"], round(r["loss"], 2),
                       round(100 * r["covered"], 1),
                       None if r["with_stand_in"] is None else round(r["with_stand_in"], 2),
                       None if r["lowest"] is None else round(100 * r["lowest"], 2)]
                      for r in replays],
            ),
            Table(
                title="Each holding", units=["", "", "%", ""],
                columns=["Fall", "Symbol", "Change", "From"],
                rows=[[r["name"], s, round(100 * c, 2), used]
                      for r in replays for s, (c, used) in r["changes"].items()],
            ),
        ],
        notes=[
            "Past price changes on the value of your holdings. The next fall will look different.",
            "Dividends and charges are not counted.",
            *([] if given.crisis == "own" else ["The first and last day of each fall are not yet "
                                                "checked against index prices."]),
            *([] if whole else ["A share that was not listed yet has no fall of its own. The "
                                "index in its place is only a stand-in and is shown apart."]),
            *([f"No price then and no index in its place, so not in every sum: "
               f"{', '.join(blank)}. Nobody here knows what a fund or a bond stands for."]
              if blank else []),
            *([FUND_PAYS] if held.navs and any(set(r["changes"]) & held.navs for r in replays)
              else []),
            *(f"{name} is left out: {why}." for name, why in gaps.items()), *held.notes,
        ],
        status="partial" if unsure else "ok", reason_code=unsure, as_of=held.day,
        market=held.market, data={"total": total, "replays": replays, "gaps": gaps},
    )  # fmt: skip


def _windows(given: CrisisInput, market: str) -> list[Window]:
    held = WINDOWS[market]
    if given.crisis == "all":
        return list(held.values())
    if given.crisis != "own":
        if given.crisis not in held:
            raise CannotDo(f"there is no {given.crisis} fall for this market", "no_window")
        return [held[given.crisis]]
    if not given.start or not given.end or given.start >= given.end:
        raise CannotDo("enter the first and the last day of the fall", "no_window")
    if given.end > local_day(market):
        raise CannotDo("the last day is in the future", "no_window")
    return [Window("Your own days", given.start, given.end)]


def _replay(ctx: Context, window: Window, held: Worth, stands_in: dict[str, str]) -> dict:
    worth, first = held.value, window.start - timedelta(BEFORE_DAYS)
    asked = sorted({*(s for s in held.symbols if s not in held.navs), *stands_in.values()})
    found, _ = corrected_only(*ctx.data.many_bars(asked, first, window.end, market=held.market)) \
        if asked else ({}, {})  # fmt: skip
    for fund in held.navs:
        with suppress(DataGap):
            found[fund] = priced(ctx.data.nav(fund, first, window.end))
    lines = {}
    for symbol, bars in found.items():
        line = bars.frame()["close"]
        known = line[: str(window.start)]
        # Listed only during the fall, or no longer traded at its end: no honest change.
        if len(known) and (window.end - bars.last.day).days <= BEFORE_DAYS:
            lines[symbol] = line[known.index[-1] :] / known.iloc[-1]
    if not lines:
        raise DataGap("no_prices", "neither the shares nor the index have prices for those days")
    own = {s: float(lines[s].iloc[-1]) - 1 for s in worth if s in lines}
    changes = {s: (c, "its own prices") for s, c in own.items()}
    borrowed = {
        s: float(lines[stands_in[s]].iloc[-1]) - 1
        for s in worth if s not in own and stands_in.get(s) in lines
    }  # fmt: skip
    changes |= {s: (c, f"index {stands_in[s]}") for s, c in borrowed.items()}
    loss = sum(worth[s] * c for s, c in own.items())
    known = sum(worth[s] for s in own)
    complete = len(own) + len(borrowed) == len(worth)
    return {
        "name": window.name, "start": window.start, "end": window.end, "loss": loss,
        "covered": known / sum(worth.values()), "changes": changes,
        "with_stand_in": loss + sum(worth[s] * c for s, c in borrowed.items())
        if complete else None,
        "lowest": _lowest({s: lines[s] for s in own}, worth) if own else None,
        "unknown": sorted(set(worth) - set(changes)),
    }  # fmt: skip


def _lowest(lines: dict, worth: dict[str, float]) -> float:
    """The worst fall of the shares together on the way, not only at the end."""
    import pandas as pd

    # A share whose first price is later stands still until then, so no day is lost.
    table = pd.DataFrame({s: line * worth[s] for s, line in lines.items()}).ffill().bfill()
    return risk.max_drawdown(table.sum(axis=1)).depth

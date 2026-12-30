"""How hot a theme is, and how far along: a few shares with one story behind them."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Annotated, NamedTuple

import pandas as pd
import yaml
from pydantic import Field, StringConstraints

from finbuzz.finance import indicators, sectors, uptrend
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market.common import (
    US_LIMITS,
    OnDay,
    behind,
    next_step,
    reading_day,
    say_day,
    trading_days,
)
from finbuzz.services.priced import corrected_only
from finbuzz.services.sectors.rotation import SERVICE, moves
from finbuzz.services.theses.store import Symbol

HISTORY = 300
FEWEST, PRICED = 4, 0.75
NEAR = 0.05
Name = Annotated[str, StringConstraints(min_length=2, max_length=60)]


class Theme(NamedTuple):
    name: str
    shares: tuple[str, ...]


@cache
def known_themes() -> dict[str, Theme]:
    held = yaml.safe_load(Path(__file__).with_name("themes.yaml").read_text(encoding="utf-8"))
    return {k: Theme(v["name"], tuple(map(str, v["shares"]))) for k, v in held.items()}


class ThemesInput(OnDay):
    name: Name | None = Field(None, description="Name of a theme of your own, if you add one")
    shares: list[Symbol] = Field(
        [], max_length=40, description="Shares of your own theme, at least four"
    )
    only_mine: bool = Field(False, description="Tick to read only your own theme")


class Reading(NamedTuple):
    theme: Theme
    priced: int
    move: float
    heat: float
    stage: str
    age: float
    lead: str
    parts: dict[str, float | None]


def _asked(given: ThemesInput) -> list[Theme]:
    mine = []
    if given.shares:
        names = tuple(dict.fromkeys(given.shares))
        if len(names) < FEWEST:
            raise CannotDo(f"a theme needs at least {FEWEST} different shares", "too_few_shares")
        mine = [Theme(given.name or "Your theme", names)]
    if given.only_mine and not mine:
        raise CannotDo("enter the shares of your own theme", "no_shares")
    return mine if given.only_mine else [*mine, *known_themes().values()]


@capability(
    id="sectors.themes", service=SERVICE, title="Market themes",
    does="Scores how hot each theme of the Indian market is and how far along, from prices",
    items=("skill:theme-detector", "X-AT-035"), example={}, slow=True,
)  # fmt: skip
def themes(ctx: Context, given: ThemesInput) -> Answer:
    asked = _asked(given)
    day = reading_day(ctx, given.on)
    days = trading_days(ctx, pd.Timestamp(day).date() - pd.Timedelta(days=470), day)[-HISTORY:]
    names = sorted({s for t in asked for s in t.shares})
    found, gaps = corrected_only(*ctx.data.many_bars(names, days[0], day, known_on=day))
    index = pd.DatetimeIndex(days)

    def column(name: str) -> pd.DataFrame:
        return pd.DataFrame({
            s: pd.Series({pd.Timestamp(r.day): getattr(r, name) for r in b.rows})
            for s, b in found.items()
        }).reindex(index).astype(float)  # fmt: skip

    close, volume = column("close"), column("volume")
    readings, unpriced, brief = [], [], []
    for theme in asked:
        held = [s for s in theme.shares if s in close and pd.notna(close[s].iloc[-1])]
        if len(held) < max(FEWEST, PRICED * len(theme.shares)):
            unpriced.append(f"{theme.name} ({len(held)} of {len(theme.shares)} shares have prices)")
        elif one := _read(theme, close[held], volume[held]):
            readings.append(one)
        else:
            brief.append(f"{theme.name} (less than six months of prices)")
    unread = unpriced + brief
    if not readings:
        if not unpriced:
            raise CannotDo(
                f"The shares of every theme have less than six months of prices up to "
                f"{say_day(day)}: choose shares that have been listed longer",
                "too_short", "missing",
            )  # fmt: skip
        down = any(g.status == "provider_error" for g in gaps.values())
        whose = "every theme" if not brief else f"{len(unpriced)} of {len(asked)} themes"
        raise CannotDo(
            f"Daily prices are missing for the shares of {whose}, so none can be read for "
            f"{say_day(day)}: {next_step(gaps.values())}. Per theme: {'; '.join(unread[:5])}",
            "too_few_members", "provider_error" if down else "missing",
        )  # fmt: skip
    readings.sort(key=lambda r: -r.heat)
    top = readings[0]
    short = f" {len(unread)} of {len(asked)} themes could not be read." if unread else ""
    thin = [r for r in readings if None in r.parts.values()]
    held = sum(v is not None for v in top.parts.values())
    of = f" from {held} of {len(top.parts)} parts" if held < len(top.parts) else ""
    if others := sum(r is not top for r in thin):
        short += (f" {others} other themes lack a part of the heat." if others > 1
                  else " One other theme lacks a part of the heat.")  # fmt: skip
    return Answer(
        headline=f"{top.theme.name} is the hottest theme on {say_day(day)}: "
                 f"{'rising' if top.move > 0 else 'falling'}, heat {top.heat:.0f} of 100{of}, "
                 f"{top.stage.lower()}.{short}",
        facts=[Fact(label="Hottest theme", value=top.theme.name),
               Fact(label="Its heat", value=round(top.heat, 1), how="0 to 100; also hot when it "
                                                                    "falls fast"),
               Fact(label="Rising themes", value=sum(r.move > 0 for r in readings)),
               Fact(label="Themes read", value=len(readings))],
        tables=[_table(readings), _parts(readings)],
        notes=[US_LIMITS, *behind(ctx, given.on, day),
               "The lists of shares are Finbuzz's own choice of today, so past moves look better "
               "than they were. They are in services/sectors/themes.yaml and can be changed.",
               "Price against profit and the number of funds are not read, so the age rests on how "
               "long and how far the theme has moved.",
               *(["A part that could not be read is blank under Parts of the heat, and that heat "
                  "is the weighted average of the others."] if thin else []),
               *([f"Not read: {'; '.join(unread)}."] if unread else []),
               *([f"No prices: {', '.join(sorted(gaps)[:10])}."] if gaps else [])],
        as_of=day, status="partial" if unread or thin else "ok",
        reason_code="theme_missing" if unread else "part_missing" if thin else "",
        data={"day": day, "score": score(readings),
              "themes": {r.theme.name: {"heat": round(r.heat, 2), "move": round(r.move, 2),
                                        "stage": r.stage, "age": round(r.age, 2)}
                         for r in readings}},
    )  # fmt: skip


def score(readings: Sequence[Reading]) -> int:
    """Strength of all themes for the exposure check, 50 when rising and falling ones balance."""
    signed = [r.heat if r.move > 0 else -r.heat for r in readings]
    return round(50 + sum(signed) / len(signed) / 2)


def _read(theme: Theme, close: pd.DataFrame, volume: pd.DataFrame) -> Reading | None:
    each = pd.DataFrame({s: moves(close[s].dropna()) for s in close})
    middle = {n: _middle(each.loc[n]) for n in sectors.SPANS}
    move = sectors.moved(middle)
    if move is None:
        return None
    up = move > 0
    member = pd.DataFrame(True, index=close.index, columns=close.columns)
    judged, rising = uptrend.states(close, member)
    trend = uptrend.with_trend(uptrend.ratio(judged, rising))
    now = trend.iloc[-1]
    enough = judged.iloc[-1].sum() >= FEWEST and now.notna().all()
    lately, before = (volume.tail(n).mean().sum() for n in (20, 60))
    same = float(((each.loc["month"] > 0) == up).mean())
    parts: dict[str, float | None] = {
        "strength": sectors.strength(move), "busy": sectors.busy(float(lately), float(before)),
        "uptrend": sectors.rising(now["ratio"], now["average"], now["slope"], up)
        if enough else None,
        "taking_part": sectors.taking_part(same),
    }  # fmt: skip
    old = {"lasting": sectors.lasting(middle, up), **_extremes(close, up),
           "price": None, "funds": None}  # fmt: skip
    age = sectors.age(old) or 0.0
    quarter = each.loc["quarter"].astype(float)
    lead = str(quarter.idxmax() if up else quarter.idxmin())
    return Reading(theme, len(close.columns), move, sectors.heat(parts) or 0.0,
                   sectors.stage(age), age, lead, parts)  # fmt: skip


def _middle(row: pd.Series) -> float | None:
    held = row.dropna()
    return float(held.median()) if len(held) >= FEWEST else None


def _extremes(close: pd.DataFrame, up: bool) -> dict[str, float | None]:
    """Shares that rose too fast, and shares within 5% of the end of their range of a year."""
    hot, near = [], []
    for name in close:
        own = close[name].dropna()
        if len(own) < 60:
            continue
        rsi = indicators.rsi(own).iloc[-1]
        hot.append(rsi > 70 if up else rsi < 30)
        year = own.tail(sectors.SPANS["year"])
        near.append(own.iloc[-1] >= year.max() * (1 - NEAR) if up
                    else own.iloc[-1] <= year.min() * (1 + NEAR))  # fmt: skip
    if not hot:
        return {"hot": None, "near_high": None}
    return {"hot": sectors.crowded(sum(hot), len(hot)),
            "near_high": sectors.crowded(sum(near), len(near))}  # fmt: skip


def _table(readings: Sequence[Reading]) -> Table:
    return Table(
        title="Themes, hottest first",
        columns=["Theme", "Direction", "Heat", "Stage", "Move of all spans", "Strongest mover",
                 "Shares read"],
        units=["", "", "", "", "%", "", "shares"],
        rows=[[r.theme.name, "rising" if r.move > 0 else "falling", round(r.heat, 1), r.stage,
               round(r.move, 1), r.lead, r.priced] for r in readings],
    )  # fmt: skip


def _parts(readings: Sequence[Reading]) -> Table:
    names: Mapping[str, str] = {"strength": "Size of the move", "busy": "Volume",
                                "uptrend": "Shares in an uptrend",
                                "taking_part": "Shares that move along"}  # fmt: skip
    return Table(title="Parts of the heat", columns=["Theme", *names.values()],
                 rows=[[r.theme.name, *(None if r.parts[n] is None else round(r.parts[n] or 0, 1)
                                        for n in names)] for r in readings])  # fmt: skip

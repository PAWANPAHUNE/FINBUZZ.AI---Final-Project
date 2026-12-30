"""Whether options are dear or cheap against their own past, and against what really happened."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import spreads
from finbuzz.finance.spreads import Market
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    CHAIN_HELP,
    RATE_FIELD,
    SERVICE,
    Name,
    dividend_from,
    implied,
    known_as,
    look_up,
    percent,
    years_to,
)  # fmt: skip
from finbuzz.services.priced import corrected
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

GAUGE = {"NIFTY50": "INDIAVIX"}
MONTH = 21
LEAST = 60
CHEAP, DEAR = 0.2, 0.8


class VolatilityInput(Given):
    symbol: Symbol = Field(description="Share or index, such as NIFTY50")
    now: Decimal | None = Field(
        None, gt=0, le=500, description="Volatility of its options now, in percent, as your broker "
        "shows it. Empty: from the saved file, or India VIX for Nifty"
    )  # fmt: skip
    years: int = Field(3, ge=1, le=15, description="How many years of its past to look at")
    rate: Decimal = RATE_FIELD
    old_file: bool = OLD_FILE


@capability(
    id="options.volatility", service=SERVICE, title="Is volatility cheap or dear?",
    does="Compares the volatility that options count with to its own past and to how much the "
    "share really moved", items=("N-24",), example={"symbol": "NIFTY50", "years": 3},
)  # fmt: skip
def volatility(ctx: Context, given: VolatilityInput) -> Answer:
    today = local_day("IN")
    given = given.model_copy(update={"symbol": known_as(given.symbol)})
    start = today - timedelta(given.years * 365)
    real = _real(ctx, given.symbol, start, today)
    now, day, past, source = _now(ctx, given, start, today)
    same = past is not None
    line = past if past is not None else real
    if len(line) < LEAST:
        raise CannotDo(f"there are only {len(line)} days of its past; {LEAST} are needed",
                       "too_short")  # fmt: skip
    below, place = spreads.place_in(now, list(line))
    moved = float(real.iloc[-1])
    after = _what_came(past, real) if past is not None else None
    word = "dear" if below >= DEAR else "cheap" if below <= CHEAP else "neither cheap nor dear"
    against = "its own past" if same else "how much the share moved in the past"
    old = (today - day).days > 5
    return Answer(
        headline=f"At {show(percent(now), '%')} the options of {given.symbol} are {word} against "
        f"{against}: {round(below * 100)} of 100 days were lower."
        + (f" The value is of {day:%d %b %Y}." if old else ""),
        facts=[
            Fact(label="Volatility of the options now", value=percent(now), unit="%",
                 how="a year"),
            Fact(label="Days that were lower", value=round(below * 100), unit="of 100",
                 how="days below today's value / all days"),
            Fact(label="Place between lowest and highest", value=round(place * 100),
                 unit="of 100"),
            Fact(label="How much it really moved in the last month", value=percent(moved),
                 unit="%", how="spread of 21 daily changes, for a year"),
            Fact(label="Options less real moves", value=percent(now - moved), unit="points"),
            *([Fact(label="Days on which options were dearer than what came", unit="of 100",
                    value=round(after * 100), how="option volatility against the moves of the "
                    "next 21 days")] if after is not None else []),
        ],
        tables=[Table(
            title="The past", columns=["What", "Lowest", "Middle", "Highest", "Days"],
            units=["", "%", "%", "%", ""],
            rows=[[said, percent(float(x.min())), percent(float(x.median())),
                   percent(float(x.max())), len(x)]
                  for said, x in (("Options", past), ("Real moves of 21 days", real))
                  if x is not None],
        )],
        charts=[_chart(past, real)],
        notes=[
            source,
            "Dear options can become dearer. Before results or elections they are dear for a "
            "reason.",
            *([] if same else [
                "There is no past of the options themselves yet: it grows with each daily file you "
                "save. So today's value is held against the real moves of the share, which are "
                "usually lower. That makes options look dearer than they are."]),
        ],
        data={"now": now, "below": below, "place": place, "moved": moved},
        status="stale" if old else "ok" if same else "partial",
        reason_code="old_value" if old else "" if same else "no_past_of_options", as_of=day,
        market="IN",
    )  # fmt: skip


def _real(ctx: Context, symbol: str, start: date, today: date) -> pd.Series:
    bars = corrected(ctx.data.bars(symbol, start - timedelta(60), today))
    changes = np.log(bars.frame()["close"]).diff()
    line = (changes.rolling(MONTH).std() * 252**0.5).dropna()
    if line.empty:
        raise CannotDo(f"there are too few prices of {symbol}", "too_short")
    return line


def _now(
    ctx: Context, given: VolatilityInput, start: date, today: date
) -> tuple[float, date, pd.Series | None, str]:
    """Today's value, its day, its past if there is one, and where it comes from."""
    gauge = GAUGE.get(given.symbol)
    past = _gauge(ctx, gauge, start, today) if gauge else None
    if given.now is not None:
        ctx.own("the volatility you entered")
        return float(given.now) / 100, today, past, "Today's value is the one you entered."
    if gauge and past is not None and len(past):
        said = f"{gauge} is the volatility for the next 30 days that Nifty options count with."
        return float(past.iloc[-1]), pd.Timestamp(past.index[-1]).date(), past, said
    try:
        name = look_up(ctx, given.symbol, None, today, need_chain=True, old_file=given.old_file)
    except CannotDo as error:
        said = f"{error.reason}. Or enter the volatility yourself"
        raise CannotDo(said, "no_volatility") from None
    found = nearest(name, float(given.rate) / 100)
    if found is None:
        raise CannotDo("no option in the file was traded near today's price. Enter the volatility",
                       "no_volatility")  # fmt: skip
    return found, name.chain.day, _saved(ctx, given, name, today), (
        f"From the option nearest to the price in the file of {name.chain.day:%d %b %Y}. "
        f"{CHAIN_HELP}.")  # fmt: skip


def _gauge(ctx: Context, symbol: str, start: date, today: date) -> pd.Series | None:
    try:
        line = ctx.data.bars(symbol, start, today).frame()["close"] / 100
    except DataGap:
        return None
    return line[line > 0]


def nearest(name: Name, rate: float) -> float | None:
    """The middle of call and put nearest to the price, of the first end at least a week away."""
    chain = name.chain
    if chain is None or not chain.spot:
        return None
    ends = [e for e in chain.expiries if (e - chain.day).days >= 7]
    for expiry in ends[:1]:
        years = years_to(expiry, chain.day)
        market = Market(chain.spot, rate, dividend_from(name, expiry, years, rate) or 0.0)
        traded = [c for c in chain.contracts if c.expiry == expiry and c.strike and c.volume]
        for strike in sorted({c.strike for c in traded}, key=lambda k: abs(k - chain.spot))[:3]:
            found = [v for c in traded if c.strike == strike
                     and (v := implied(c.kind, c.settle, market, strike, years))]  # fmt: skip
            if found:
                return sum(found) / len(found)
    return None


def _saved(ctx: Context, given: VolatilityInput, name: Name, today: date) -> pd.Series | None:
    """One value for each file that was saved before. Weeks of files are few, so all are read."""
    found: dict[date, float] = {}
    day = name.chain.day
    for _ in range(400):
        try:
            chain = ctx.data.chain(given.symbol, None, known_on=day)
        except DataGap:
            break
        held = Name(name.symbol, chain.spot or 0, chain.day, name.index, chain, today=today)
        if value := nearest(held, float(given.rate) / 100):
            found[chain.day] = value
        day = chain.day - timedelta(1)
    if len(found) < LEAST:
        return None
    line = pd.Series(found).sort_index()
    line.index = pd.DatetimeIndex(line.index)
    return line


def _what_came(past: pd.Series, real: pd.Series) -> float | None:
    """How often the options counted with more than the moves of the month after."""
    came = real.shift(-MONTH)
    both = pd.concat([past, came], axis=1, join="inner", sort=True).dropna()
    return float((both.iloc[:, 0] > both.iloc[:, 1]).mean()) if len(both) >= LEAST else None


def _chart(past: pd.Series | None, real: pd.Series) -> Chart:
    lines = {"Real moves of 21 days": real} | ({"Options": past} if past is not None else {})
    table = pd.concat(lines, axis=1, sort=True).resample("W").last().dropna(how="all")
    return Chart(
        title="Volatility over time", x=[d.date() for d in table.index], unit="%",
        series={k: [None if pd.isna(v) else percent(float(v)) for v in table[k]] for k in table},
    )  # fmt: skip

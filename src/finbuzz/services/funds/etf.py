"""An ETF's price against the value of what it holds, and how closely it follows its index."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from pydantic import Field

from finbuzz.finance import funds
from finbuzz.services.funds.common import FUND_HELP, SERVICE, day_of, fund, percent, values
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.priced import corrected, priced
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

FAR = 0.25
"""Further than this from its value the whole time, the number is that of another fund."""
WIDE = 0.01
RECENT = 7


class EtfInput(Given):
    symbol: Symbol = Field(description="The ETF on the exchange, such as NIFTYBEES")
    fund: str = Field(
        min_length=3, max_length=200, description=f"The same ETF at AMFI. {FUND_HELP}"
    )
    index: Symbol | None = Field(
        None, description="The index it follows, such as NIFTY50, to see how closely"
    )
    days: int = Field(365, ge=30, le=3650, description="How many days to look back")


@capability(
    id="funds.etf_price", service=SERVICE, title="Fair price of an ETF",
    does="Whether an ETF costs more or less than what it holds, and how closely it follows its "
    "index", items=("N-34",), example={"symbol": "NIFTYBEES", "fund": "140084",
                                       "index": "NIFTY50", "days": 365},
)  # fmt: skip
def etf_price(ctx: Context, given: EtfInput) -> Answer:
    today = local_day("IN")
    start = today - timedelta(given.days)
    held = fund(ctx, given.fund)
    worth = values(ctx, held.number, start, today)
    bars = priced(ctx.data.bars(given.symbol, start, today, adjusted=False))
    both = pd.concat([bars.frame()["close"], worth], axis=1, join="inner").dropna()
    if both.empty:
        raise CannotDo("there is no day with both a price and a value")
    over = (both.iloc[:, 0] / both.iloc[:, 1] - 1).round(6)
    if abs(float(over.median())) > FAR:
        raise CannotDo(
            f"{given.symbol} costs {both.iloc[-1, 0]:g} and one unit of {held.name} is worth "
            f"{both.iloc[-1, 1]:g}. These are not the same fund. Check the number", "other_fund",
        )  # fmt: skip
    last, now = day_of(both, -1), float(over.iloc[-1])
    old = (today - last).days > RECENT
    follows, about = _follow(ctx, given, worth, start, today)
    word = "more" if now >= 0 else "less"
    return Answer(
        headline=f"On {last:%d %b %Y} {given.symbol} cost {show(abs(percent(now)), '%')} {word} "
        "than what it holds.",
        facts=[
            Fact(label="Price against value", value=percent(now), unit="%",
                 how="closing price / value of one unit - 1"),
            Fact(label="Closing price", value=round(float(both.iloc[-1, 0]), 2), unit="INR"),
            Fact(label="Value of one unit", value=round(float(both.iloc[-1, 1]), 4), unit="INR",
                 how="from AMFI, at the end of the day"),
            Fact(label="Usual difference", value=percent(float(over.abs().median())), unit="%",
                 how="the middle one of all days, without its sign"),
            Fact(label="Days more than one percent apart", value=int((over.abs() > WIDE).sum()),
                 unit="days"),
            *follows,
        ],
        tables=[Table(
            title="Widest days", columns=["Day", "Price", "Value", "Difference"],
            units=["", "INR", "INR", "%"],
            rows=[[pd.Timestamp(d).date(), round(float(both.loc[d].iloc[0]), 2),
                   round(float(both.loc[d].iloc[1]), 4), percent(float(over[d]))]
                  for d in over.abs().sort_values(ascending=False).index[:5]],
        )],
        charts=[Chart(title="Price against value", x=[pd.Timestamp(d).date() for d in over.index],
                      unit="%", series={"Difference": [percent(float(v)) for v in over]})],
        notes=[
            "Both are from the end of the day. In the day the fund house shows a live value on "
            "its own site; compare with that before you buy, and use a limit order.",
            "An ETF on foreign shares can stay far above its value for months, because the fund "
            "may not buy more abroad.", *about, *bars.notes,
        ],
        data={"premium": now, "price": float(both.iloc[-1, 0]), "value": float(both.iloc[-1, 1]),
              "day": last},
        status="stale" if old else "ok", reason_code="old_value" if old else "", as_of=last,
        market="IN",
    )  # fmt: skip


def _follow(
    ctx: Context, given: EtfInput, worth: pd.Series, start: date, today: date
) -> tuple[list[Fact], list[str]]:
    if not given.index:
        return [], ["Name its index to see how closely it follows."]
    if ctx.data.instrument(given.index).kind != "index":
        raise CannotDo(f"{given.index} is no index")
    index = corrected(ctx.data.bars(given.index, start, today))
    try:
        found = funds.follow(worth, index.frame()["close"])
    except ValueError as few:
        return [], [f"How closely it follows cannot be said: {few}."]
    return [
        Fact(label="Behind or ahead of the index a year", value=percent(found.gap), unit="%",
             how="growth of the value - growth of the index, a year"),
        Fact(label="Unsteadiness against the index", value=percent(found.error), unit="%",
             how="yearly spread of the daily differences"),
    ], [
        f"Compared from {found.first:%d %b %Y} to {found.last:%d %b %Y}. {given.index} is "
        "a price index without dividends. The fund keeps them, so it should be ahead by about the "
        "dividends less its cost.", *index.notes,
    ]  # fmt: skip

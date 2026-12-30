"""One fund: its AMFI number, its name and its values. What cannot be told apart is asked for."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from finbuzz.data.contracts import DataGap
from finbuzz.finance import funds
from finbuzz.finance.funds import Named
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.priced import priced

SERVICE = "Mutual Funds, ETFs & Gold"
FUND_HELP = (
    "Its AMFI number, such as 122639, or enough of its name to mean only one plan. 'Find an "
    "instrument' shows the numbers"
)
MOST_SHOWN = 6


@dataclass(frozen=True)
class Fund:
    number: str
    name: str
    said: Named

    @property
    def commission(self) -> bool:
        """A plan that is not called direct pays whoever sold it. An ETF has no plans."""
        return self.said.plan != "direct" and not self.etf

    @property
    def etf(self) -> bool:
        return funds.traded(self.name)


def fund(ctx: Context, text: str) -> Fund:
    text = " ".join(text.split())
    if text.isdigit():
        try:
            known = ctx.data.instrument(text)
        except DataGap as gap:
            raise CannotDo(f"no fund has the AMFI number {text}: {gap.reason}", "no_fund") from gap
        if known.kind not in ("fund", "etf"):
            raise CannotDo(f"{text} is not the number of a fund", "no_fund")
        return Fund(text, known.name, funds.read_name(known.name))
    found = [i for i in ctx.data.find(text, "IN") if i.kind == "fund"]
    if len(found) != 1:
        some = "; ".join(f"{i.symbol}: {i.name}" for i in found[:MOST_SHOWN])
        raise CannotDo(
            f"{len(found) or 'no'} plans are called so. Enter the number of one"
            + (f", such as {some}" if some else ""), "which_fund",
        )  # fmt: skip
    return Fund(found[0].symbol, found[0].name, funds.read_name(found[0].name))


def values(ctx: Context, number: str, start: date, end: date | None = None) -> pd.Series:
    """The value of one unit by day. A unit that was split or joined on the way is refused."""
    bars = priced(ctx.data.nav(number, start, end))
    line = bars.frame()["close"]
    if found := funds.jump(line):
        day, before, after = found
        raise CannotDo(
            f"one unit of {number} went from {before:g} to {after:g} on {day:%d %b %Y}. No market "
            "does that in a day: the units were split or joined, or the value is wrong. Take a "
            "first day after it", "unit_changed",
        )  # fmt: skip
    return line


def growth_only(held: Fund) -> None:
    if held.said.option == "payout":
        raise CannotDo(
            f"{held.name} pays money out, and its value falls each time. The payments are not in "
            "the data, so its return would look too low. Enter the growth option of the same fund",
            "payout_plan",
        )  # fmt: skip


def day_of(line: pd.Series, at: int) -> date:
    return pd.Timestamp(line.index[at]).date()


def percent(value: float | None) -> float | None:
    return None if value is None else round(value * 100, 2)

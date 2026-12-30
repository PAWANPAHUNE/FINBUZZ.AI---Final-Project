"""How much today's holdings moved in the past: volatility, loss limits, beta and drawdown."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import risk
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.priced import corrected
from finbuzz.services.risk.common import (
    INDEX,
    MARKET,
    MONEY,
    SAMPLE,
    SERVICE,
    SESSIONS,
    Market,
    day_of,
    fits,
)  # fmt: skip
from finbuzz.services.risk.held import FUND_PAYS, Held, Worth, past, read
from finbuzz.services.risk.size import PriceRow
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol

LEAST_DAYS = 60
MOST_PAIRS = 10


class MovesInput(Held):
    index: Symbol | None = Field(
        None, description="Index to compare with. Left empty, the Nifty 50, or SPY for the US"
    )
    days: int = Field(365, ge=120, le=3650, description="Look back over this many calendar days")
    confidence: Decimal = Field(
        Decimal(95),
        ge=90,
        le=Decimal("99.5"),
        description="How sure the loss limit is, in percent",
    )
    market: Market = MARKET


@capability(
    id="risk.moves", service=SERVICE, title="Volatility and loss on a bad day",
    does="Volatility, usual bad-day loss, beta and correlation of what you hold, typed or saved",
    items=("X-AT-057",), private=True, example={"holdings": SAMPLE, "index": "NIFTY50"},
)  # fmt: skip
def moves(ctx: Context, given: MovesInput) -> Answer:
    held = read(ctx, given, given.market)
    worth, today = held.value, day_of(given.on, held.market)
    table, missing = past(ctx, held, today - timedelta(given.days), given.on)
    young = [s for s in table if table[s].count() < LEAST_DAYS]
    missing |= dict.fromkeys(young, "it has too few days of prices")
    changes = table.drop(columns=young).pct_change(fill_method=None).dropna()
    if len(changes) < LEAST_DAYS or changes.shape[1] == 0:
        raise DataGap("too_short", f"needs {LEAST_DAYS} days on which all shares have prices")
    total = held.total
    known = sum(worth[s] for s in changes)
    parts = [worth[s] / known for s in changes]
    mix, sure = risk.portfolio_returns(parts, changes), float(given.confidence) / 100
    try:
        found = _measured(mix, sure, known)
        shares = risk.risk_shares(parts, changes)
    except ValueError as problem:
        raise fits(problem) from None
    beta, notes = _beta(ctx, given.index or INDEX[held.market], held, today, given, mix)
    pairs = _pairs(changes)
    money = MONEY[held.market]
    notes += [FUND_PAYS] if held.navs & set(changes) else []
    if missing:
        notes.append(
            f"Without {', '.join(sorted(missing))}: the figures cover "
            f"{100 * known / total:.1f}% of the value."
        )
    facts = [
        Fact(label="Volatility in a year", value=round(100 * found["volatility"], 2), unit="%"),
        Fact(label="Loss on a bad day", value=round(found["var"], 2), unit=money,
             how="historical VaR: reached or passed on the worst days of the period"),
        Fact(label="Average loss on those days", value=round(found["shortfall"], 2), unit=money,
             how="expected shortfall"),
        Fact(label="Loss on a bad day by the bell curve", value=round(found["var_normal"], 2),
             unit=money, how="parametric VaR"),
        Fact(label="Beta", value=beta, unit="x", how="move for each 1% move of the index"),
        Fact(label="Worst fall of this mix", value=round(100 * found["drawdown"], 2), unit="%",
             how="from a high to the low after it, in this period"),
        Fact(label="Days used", value=len(changes), unit="days"), *held.facts,
    ]  # fmt: skip
    unsure = "no_prices" if missing else held.unsure
    return Answer(
        headline=f"On the worst {100 - float(given.confidence):g}% of days this mix lost "
        f"{100 * found['var'] / known:.2f}% or more.",
        facts=[f for f in facts if f.value is not None],
        tables=[
            Table(title="Where the risk comes from", units=["", "%", "%"],
                  columns=["Symbol", "Share of the value", "Share of the risk"],
                  rows=[[s, round(100 * w, 2), round(100 * r, 2)]
                        for s, w, r in sorted(zip(changes, parts, shares, strict=True),
                                              key=lambda x: -x[2])]),
            Table(title="Pairs that move together most", rows=pairs,
                  columns=["First", "Second", "Correlation"]),
        ],
        notes=["These holdings with the price moves of the past. The next bad day can be worse.",
               *notes, *held.notes],
        status="partial" if unsure else "ok", reason_code=unsure,
        as_of=min(held.day, changes.index[-1].date()), market=held.market,
        data=found | {"beta": beta, "covered": known / total, "missing": missing, "pairs": pairs,
                      "risk_shares": dict(zip(changes, map(float, shares), strict=True))},
    )  # fmt: skip


def _measured(mix: pd.Series, sure: float, money: float) -> dict[str, float]:
    return {
        "volatility": risk.volatility(mix, SESSIONS),
        "var": risk.var_historical(mix, sure) * money,
        "shortfall": risk.shortfall_historical(mix, sure) * money,
        "var_normal": risk.var_normal(mix, sure) * money,
        "drawdown": risk.worst_fall(mix),
    }


def _beta(
    ctx: Context, name: str, held: Worth, today: date, given: MovesInput, mix: pd.Series
) -> tuple[float | None, list[str]]:
    start = today - timedelta(given.days)
    try:
        bars = ctx.data.bars(name, start, given.on, market=held.market)
        index = corrected(bars).frame()["close"]
        return round(risk.beta(mix, index.pct_change(fill_method=None)), 3), []
    except (DataGap, ValueError) as gap:
        return None, [f"Beta is left out: {gap}."]


def _pairs(changes: pd.DataFrame) -> list[list]:
    table = changes.corr()
    names = list(table)
    pairs = [
        [a, b, round(float(table.loc[a, b]), 3)]
        for i, a in enumerate(names) for b in names[i + 1 :] if pd.notna(table.loc[a, b])
    ]  # fmt: skip
    return sorted(pairs, key=lambda p: -p[2])[:MOST_PAIRS]


class DrawdownInput(Given):
    symbol: Symbol | None = Field(None, description="Share, index or fund to read from the data")
    values: list[PriceRow] = Field(
        [], max_length=5000, description="Or the value of your account on each day, oldest first"
    )
    days: int = Field(1095, ge=30, le=9000, description="Look back over this many calendar days")
    market: Market = MARKET


@capability(
    id="risk.drawdown", service=SERVICE, title="Falls from a high",
    does="The worst fall from a high, how long it lasted and how far below the high you are now",
    items=("X-AT-053",), private=True,
    example={"values": [{"day": "2026-01-01", "close": 100000}, {"day": "2026-02-01",
             "close": 90000}, {"day": "2026-03-01", "close": 95000}]},
)  # fmt: skip
def drawdown(ctx: Context, given: DrawdownInput) -> Answer:
    if given.values:
        ctx.own("the values you entered")
        try:
            on = pd.DatetimeIndex([date.fromisoformat(v.day) for v in given.values])
        except ValueError:
            raise CannotDo("write each day as 2026-01-31", "bad_day") from None
        if not on.is_monotonic_increasing or not on.is_unique:
            raise CannotDo("the days must be in order, each only once", "bad_day")
        line = pd.Series([v.close for v in given.values], index=on)
    elif given.symbol:
        start = local_day(given.market) - timedelta(given.days)
        line = corrected(ctx.data.bars(given.symbol, start, market=given.market)).frame()["close"]
    else:
        raise CannotDo("enter a symbol or your own values", "no_prices")
    worst, under = risk.max_drawdown(line), risk.drawdowns(line)
    now = float(under.iloc[-1])
    shown = [d.date().isoformat() for d in line.index]
    needed = 1 / (1 + worst.depth) - 1
    return Answer(
        headline=f"The worst fall was {abs(100 * worst.depth):.2f}%; "
        f"now it is {abs(100 * now):.2f}% below the high.",
        facts=[
            Fact(label="Worst fall", value=round(100 * worst.depth, 2), unit="%"),
            Fact(label="High before it", value=worst.peak),
            Fact(label="Lowest day", value=worst.trough),
            Fact(label="Back at the old high", value=worst.back or "not yet"),
            Fact(label="Below the high now", value=round(100 * now, 2), unit="%"),
            Fact(label="Gain needed after the worst fall", value=round(100 * needed, 2), unit="%"),
        ],
        charts=[Chart(title="Below the highest value so far", kind="area", x=shown, unit="%",
                      series={"Fall": [round(100 * float(v), 2) for v in under]})],
        notes=["Money you put in or took out must not be in the values: it looks like a gain or "
               "a loss."] if given.values else [],
        as_of=line.index[-1].date(), market=given.market,
        data={"worst": worst.depth, "peak": worst.peak, "trough": worst.trough,
              "back": worst.back, "now": now},
    )  # fmt: skip

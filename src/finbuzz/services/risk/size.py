"""How much to buy: by risk, by average range, by Kelly, by volatility target and for futures."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import indicators, returns, risk, sizing
from finbuzz.finance.money import percent_of
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk import limits as own_limits
from finbuzz.services.risk import words
from finbuzz.services.risk.common import (
    MARKET,
    MONEY,
    SERVICE,
    SESSIONS,
    Market,
    Percent,
    Positive,
    fits,
    recent,
)  # fmt: skip
from finbuzz.services.risk.cost import BROKER, RATES, STEP, US_RATES
from finbuzz.services.risk.quotes import BANDS, about_band, about_entry, widest_band
from finbuzz.services.risk.rates import (
    Broker,
    Segment,
    Tariff,
    TypedRates,
    TypedUsRates,
    named_etf,
    price_step,
    tariff,
)
from finbuzz.services.risk.totals import contract, to_stop
from finbuzz.services.saving import local_day
from finbuzz.services.theses import store
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import grouped, show

ACCOUNT = Field(
    description="Value of your whole trading account", json_schema_extra={"yours": "limits.account"}
)
USUAL_LOSS = Decimal(1)
MOST_LOSS = Field(
    None, gt=0, le=100, json_schema_extra={"yours": "limits.risk_per_trade"},
    description="Most you may lose, in percent of the account. Left empty, your saved limit "
    f"counts, or {USUAL_LOSS} if you saved none",
)  # fmt: skip
ATR_DAYS = 14


class SizeInput(Given):
    account: Positive = ACCOUNT
    entry: Positive = Field(description="Price at which you would buy")
    method: Literal["stop", "atr", "kelly"] = Field(
        "stop",
        description="stop: from your own stop. atr: the stop follows the usual daily range. "
        "kelly: from the results of your earlier trades",
    )
    stop: Positive | None = Field(None, description="Price at which you would give up")
    risk_percent: Percent | None = MOST_LOSS
    symbol: Symbol | None = Field(
        None, description="The share. What you hold of it in your journal then counts, and for atr "
        "its range is read from the data",
    )  # fmt: skip
    atr: Positive | None = Field(None, description="Average true range in money, if you know it")
    atr_times: Decimal = Field(Decimal(2), gt=0, le=20, description="Stop this many ranges away")
    win_rate: Percent | None = Field(None, description="Only for kelly: wins in percent of trades")
    average_win: Positive | None = Field(None, description="Only for kelly: average win")
    average_loss: Positive | None = Field(
        None, description="Only for kelly: average loss, as a positive number"
    )
    kelly_part: Percent = Field(Decimal(50), description="Part of full Kelly to use, in percent")
    short: bool = Field(False, description="Tick if you sell first and buy back later")
    lot: int = Field(1, ge=1, le=10**6, description="Shares in one lot; 1 for shares")
    cash: Positive | None = Field(None, description="Money free to spend; left out, the account")
    most_position: Percent | None = Field(
        None, description="Most in one share, in percent of the account"
    )
    most_sector: Percent | None = Field(
        None, description="Most in one sector, in percent of the account"
    )
    sector_now: Percent = Field(
        Decimal(0), description="Already in this sector, in percent of the account"
    )
    segment: Segment = Field("delivery", description="Decides which taxes and charges count")
    market: Market = MARKET
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES
    us_rates: TypedUsRates | None = US_RATES
    price_step: Decimal | None = STEP
    band: Percent | None = Field(
        None,
        gt=0,
        description="Price band of the share today, in percent, as the exchange shows it",
    )


@capability(
    id="risk.position_size", service=SERVICE, title="Position size",
    does="How many shares fit your risk, your limits and your cash, with charges counted",
    items=("skill:position-sizer", "X-AT-058"), private=True,
    example={"account": 500000, "entry": 1500, "stop": 1425, "risk_percent": 1,
             "most_position": 25},
)  # fmt: skip
def position_size(ctx: Context, given: SizeInput) -> Answer:
    try:
        return _kelly(ctx, given) if given.method == "kelly" else _by_stop(ctx, given)
    except ValueError as problem:
        raise fits(problem) from None


SAVED = "saved limit for one trade"


@dataclass(frozen=True)
class Own:
    """What your saved limits leave for one trade and for one share, in money."""

    risk: Decimal | None = None
    position: Decimal | None = None
    broker: Broker | None = None
    percent: Decimal | None = None
    """For one trade. It counts when no percent is entered."""
    held: Decimal = Decimal(0)
    """What you hold of this share already, at the new price."""
    at_stop: Decimal = Decimal(0)
    """What that loses at its stop."""
    bare: bool = False
    """A part of it has no stop."""
    invested: Decimal = Decimal(0)
    """What all your open trades cost."""

    def most_loss(self, typed: Decimal | None) -> tuple[Decimal, list[str]]:
        """In percent, and where it comes from when none was entered."""
        if typed is not None:
            return typed, []
        if self.percent is None:
            return USUAL_LOSS, [f"You entered no limit for the loss, so {USUAL_LOSS}% of the "
                                "account counts."]  # fmt: skip
        saved = show(float(self.percent), "%")
        return self.percent, [
            f"You entered no limit for the loss, so your saved {saved} for one trade counts."
        ]

    def budget(self, typed: Decimal, market: str) -> tuple[Decimal, list[str]]:
        """The smaller loss of the two: the check before a trade would refuse the larger one."""
        if self.risk is None:
            return typed, []
        left = max(self.risk - self.at_stop, Decimal(0))
        if typed <= left:
            return typed, []
        most, taken = (show(float(x), MONEY[market]) for x in (self.risk, self.at_stop))
        if self.at_stop:
            return left, [f"Your saved limit is {most} for one trade. What you hold of this share "
                          f"loses {taken} of it at its stop, so only the rest counts."]  # fmt: skip
        return left, [f"Your saved limit of {most} for one trade counts, not the larger risk you "
                      "entered."]  # fmt: skip


def _own(ctx: Context, market: str, symbol: str | None = None, entry: Decimal = Decimal(0)) -> Own:
    with ctx.space() as conn:
        held = own_limits.newest(conn, market)
        broker = words.read(conn, market, local_day(market)).broker
        # A future ties up its margin only, which is not known here.
        trades = [t for t in store.listing(conn, statuses=store.OPEN, market=market)
                  if t["point_value"] == 1 and not contract(t["symbol"])]  # fmt: skip
    if held or broker:
        ctx.own("your risk limits and your broker's charges")
    if trades:
        ctx.own("your trade journal")
    same = [t for t in trades if t["symbol"] == symbol]
    there = Own(
        broker=broker, held=sum((t["quantity"] for t in same), Decimal(0)) * entry,
        at_stop=sum((to_stop(t) for t in same if t["stop"] is not None), Decimal(0)),
        bare=any(t["stop"] is None for t in same),
        invested=sum((t["quantity"] * t["average_entry"] for t in trades), Decimal(0)),
    )  # fmt: skip
    if held is None:
        return there
    return replace(
        there, risk=percent_of(held.risk_per_trade, held.account),
        position=percent_of(held.most_position, held.account), percent=held.risk_per_trade,
    )  # fmt: skip


def _limits(given: SizeInput, own: Own) -> dict[str, Decimal]:
    """Money that each rule leaves for this position, next to what you hold already."""
    none = Decimal(0)
    free = max(given.account - own.invested, none)
    limits = {"cash": given.cash if given.cash is not None else free}
    if given.most_position is not None:
        most = percent_of(given.most_position, given.account)
        limits["position limit"] = max(most - own.held, none)
    if given.most_sector is not None:
        left = max(given.most_sector - given.sector_now, Decimal(0))
        limits["sector limit"] = percent_of(left, given.account)
    if own.position is not None:
        limits["saved position limit"] = max(own.position - own.held, none)
    return limits


def _held_already(given: SizeInput, own: Own) -> list[str]:
    money, said = MONEY[given.market], []
    if own.held:
        said.append(
            f"You hold {given.symbol} already, worth {show(float(own.held), money)} at this price. "
            "It counts in the limit for one share."
        )
        if own.bare:
            said.append(f"A part of your {given.symbol} has no stop, so what it can lose is not "
                        "taken off.")  # fmt: skip
    elif given.symbol is None and (own.position is not None or given.most_position is not None):
        said.append(
            "Enter the symbol too, or shares of it that you hold already are not counted in the "
            "limit for one share."
        )
    if own.invested and given.cash is None:
        said.append(
            f"The money that is free is your account less the {show(float(own.invested), money)} "
            "that your open trades cost. Enter the cash if you know it better."
        )
    return said


def _by_stop(ctx: Context, given: SizeInput) -> Answer:
    own = _own(ctx, given.market, given.symbol, given.entry)
    most, notes = own.most_loss(given.risk_percent)
    budget, said = own.budget(percent_of(most, given.account), given.market)
    notes += said
    rule = SAVED if said else "risk"
    stop, day, last = given.stop, None, None
    if given.method == "atr":
        atr, day, last = (given.atr, None, None) if given.atr else _atr(ctx, given)
        step, said = price_step(ctx, given.market, given.segment, given.entry, given.price_step)
        notes += said
        stop = sizing.atr_stop(given.entry, atr, given.atr_times, tick=step, short=given.short)
    elif stop is None:
        raise CannotDo("enter the stop price", "no_stop")
    each = sizing.distance(given.entry, stop, short=given.short)
    held, more = _tariff(ctx, given, own)
    notes += [*more, *_bands(ctx, given, stop, last)]
    cost = held and held.round_trip(given.entry, stop, given.short)
    by_risk = sizing.within(budget, each, lot=given.lot, cost=cost)
    return _answer(given, own, by_risk, stop, held, notes, day=day, rule=rule)


def _bands(
    ctx: Context, given: SizeInput, stop: Decimal | None, last: Decimal | None = None
) -> list[str]:
    """Futures and options have price ranges of their own, which are not known here."""
    if given.market != "IN" or given.segment not in ("delivery", "intraday"):
        return []
    widest, narrowest = widest_band(ctx, given.market, local_day(given.market))
    if last is None:
        far = "Your entry was not compared with the market."
    else:
        far = about_entry(given.entry, last, given.band, widest, f" of {given.symbol}")
    said = about_band(
        stop, last or given.entry, given.band, narrowest,
        start_is="the last close" if last else "the entry",
    )  # fmt: skip
    return [*([f"{far[0].upper()}{far[1:].rstrip('.')}."] if far else []), *said, BANDS]


def _atr(ctx: Context, given: SizeInput) -> tuple[Decimal, date, Decimal]:
    if given.symbol is None:
        raise CannotDo("enter the average true range, or the symbol to read it", "no_atr")
    today = local_day(given.market)
    bars = recent(ctx.data.bars(given.symbol, today - timedelta(120), market=given.market), today)
    last = indicators.atr(bars.frame(), ATR_DAYS).iloc[-1]
    if pd.isna(last):
        raise DataGap("too_short", f"needs more than {ATR_DAYS} days of prices")
    return Decimal(str(round(last, 4))), bars.last.day, Decimal(str(bars.last.close))


def _tariff(ctx: Context, given: SizeInput, own: Own) -> tuple[Tariff | None, list[str]]:
    try:
        held = tariff(ctx, given.market, given.segment, given.broker or own.broker, given.rates,
                      given.us_rates, etf=named_etf(given.symbol))  # fmt: skip
    except DataGap as gap:
        return None, [f"Charges are not counted: {gap.reason}."]
    said = [] if given.broker or not own.broker else ["Your broker's charges are the ones you "
                                                       "said once."]  # fmt: skip
    return held, [*held.notes, *said]


def _kelly(ctx: Context, given: SizeInput) -> Answer:
    if given.win_rate is None or given.average_win is None or given.average_loss is None:
        raise CannotDo("enter your win rate, average win and average loss", "no_record")
    full = sizing.kelly_percent(given.win_rate / 100, given.average_win, given.average_loss)
    if full == 0:
        raise CannotDo("these results lose money on average, so Kelly gives no size", "no_edge")
    part = full * given.kelly_part / 100
    notes = [
        "Kelly needs results of many trades. With few trades the size is far too large.",
    ]
    own, rule = _own(ctx, given.market, given.symbol, given.entry), "risk"
    budget = percent_of(part, given.account)
    held, more = _tariff(ctx, given, own)
    notes += [*more, *_bands(ctx, given, given.stop)]
    if given.stop is None:
        opening = held and held.opening(given.entry, given.short)
        by_risk = sizing.within(budget, given.entry, lot=given.lot, cost=opening)
        notes.append(
            "Without a stop the Kelly amount is money put in, not money at risk, so the most you "
            "may lose is not limited. Enter a stop to limit it."
        )
    else:
        cost = held and held.round_trip(given.entry, given.stop, given.short)
        each = sizing.distance(given.entry, given.stop, short=given.short)
        percent, said = own.most_loss(given.risk_percent)
        notes += said
        most = percent_of(percent, given.account)
        if most < budget:
            budget = most
            notes.append(
                f"Kelly alone would risk {show(round(float(part), 2), '%')} of the account. The "
                f"{show(float(percent), '%')} that you may lose at most counts."
            )
        budget, said = own.budget(budget, given.market)
        notes += said
        rule = SAVED if said else rule
        by_risk = sizing.within(budget, each, lot=given.lot, cost=cost)
    more = [
        Fact(label="Full Kelly", value=round(float(full), 2), unit="%", how="W - (1 - W) / R"),
        Fact(label="Kelly part used", value=round(float(part), 2), unit="%"),
    ]
    return _answer(given, own, by_risk, given.stop, held, notes, more, rule=rule)


def _counted(held: Tariff | None) -> str:
    """Words for the charges that are in a sum, and for those that are not."""
    if held is None:
        return "; charges are not known and not counted"
    return " + charges" + (f" without {' and '.join(held.missing)}" if held.missing else "")


def _answer(
    given: SizeInput, own: Own, by_risk: int, stop: Decimal | None, held: Tariff | None,
    notes: list[str], more: list[Fact] = (), day: date | None = None, rule: str = "risk",
) -> Answer:  # fmt: skip
    notes = [*notes, *_held_already(given, own)]
    opening = held and held.opening(given.entry, given.short)
    size = sizing.capped(by_risk, given.entry, _limits(given, own), lot=given.lot, cost=opening)
    money, shares, counted = MONEY[given.market], size.shares, _counted(held)
    # What a person typed and what they saved are not the same rule: name the one that counts.
    sets = rule if size.binding == "risk" else size.binding
    charged = Decimal(0)
    if held and stop and shares:
        charged = held.round_trip(given.entry, stop, given.short)(shares)
    needed = given.entry * shares + (opening(shares) if opening and shares else 0)
    lost = abs(given.entry - stop) * shares if stop else None
    facts = [
        Fact(label="Shares", value=shares, unit="shares", how="rounded down to whole lots"),
        Fact(label="Set by", value=sets),
        Fact(label="Money needed", value=float(needed), unit=money,
             how=f"entry x shares{counted}"),
        Fact(label="Stop", value=float(stop) if stop else None, unit=money),
        Fact(label="Loss at the stop", unit=money, how=f"(entry - stop) x shares{counted}",
             value=float(lost + charged) if lost is not None else None),
        Fact(label="Loss in percent of the account", unit="%",
             value=round(float((lost + charged) / given.account * 100), 3)
             if lost is not None else None),
        Fact(label="Charges if stopped out", unit=money,
             how=f"both orders, without {' and '.join(held.missing)}" if held and held.missing
             else "both orders",
             value=float(charged) if held and stop else None),
        *more, *(held.facts if held else [Fact(label="Charges", value="not known, not counted")]),
    ]  # fmt: skip
    if stop:
        notes = [*notes, "A price can jump past a stop, so the loss can be larger."]
    said = f"{'Sell' if given.short else 'Buy'} at most {grouped(shares, 0)} shares"
    if shares == 0:
        said = "Not even one lot fits"
        notes = [*notes, f"The rule that leaves no room: {sets}."]
    return Answer(
        headline=f"{said}; the limit is your {sets}.",
        facts=[f for f in facts if f.value is not None], notes=notes, market=given.market,
        as_of=day, status="ok" if held and not held.missing else "partial",
        reason_code="" if held and not held.missing else "charges_missing",
        tables=[
            Table(title="What each rule allows", columns=["Rule", "Shares"],
                  rows=[[rule, size.by_risk], *([c.rule, c.shares] for c in size.caps)])
        ],
        data={"shares": shares, "by_risk": size.by_risk, "binding": sets, "stop": stop,
              "entry": given.entry, "loss": None if lost is None else lost + charged,
              "charges": charged, "value": given.entry * shares, "needed": needed},
    )  # fmt: skip


class FutureInput(Given):
    account: Positive = ACCOUNT
    entry: Positive = Field(description="Price of the future at which you would trade")
    stop: Positive = Field(description="Price at which you would give up")
    lot_size: int = Field(gt=0, le=10**7, description="Units in one contract")
    risk_percent: Percent | None = MOST_LOSS
    short: bool = Field(False, description="Tick if you sell first")
    margin: Positive | None = Field(None, description="Margin your broker asks for one contract")
    cash: Positive | None = Field(None, description="Money free for margin; left out, the account")
    market: Market = MARKET


@capability(
    id="risk.futures_size", service=SERVICE, title="Futures size",
    does="How many whole contracts fit your risk and your margin", private=True,
    example={"account": 1000000, "entry": 24000, "stop": 23900, "lot_size": 75, "margin": 250000},
)  # fmt: skip
def futures_size(ctx: Context, given: FutureInput) -> Answer:
    own = _own(ctx, given.market)
    most, notes = own.most_loss(given.risk_percent)
    budget, said = own.budget(percent_of(most, given.account), given.market)
    said = [*notes, *said]
    try:
        lots = sizing.futures_lots(
            given.account, given.entry, given.stop, budget / given.account * 100,
            lot_size=given.lot_size, short=given.short, margin_each=given.margin,
            funds=given.cash,
        )  # fmt: skip
        each = sizing.distance(given.entry, given.stop, short=given.short)
    except ValueError as problem:
        raise fits(problem) from None
    try:
        held = tariff(ctx, given.market, "future", own.broker, None)
        cost, more = held.round_trip(given.entry, given.stop, given.short), held.notes
    except (DataGap, CannotDo) as gap:
        held, cost, more = None, None, [f"Charges are not counted: {gap.reason}."]
    said = [*said, *more]
    by_risk = sizing.within(budget, each, lot=given.lot_size, cost=cost) // given.lot_size
    lots = min(lots, by_risk)
    one, value = abs(given.entry - given.stop) * given.lot_size, given.entry * given.lot_size
    if own.position is not None and value * lots > own.position:
        lots = int(own.position // value)
        said = [*said, "Your saved limit for one share counts for the value of the contracts."]
    money, counted = MONEY[given.market], _counted(held)
    charged = cost(lots * given.lot_size) if cost and lots else Decimal(0)
    known = held is not None and not held.missing
    return Answer(
        headline="Not even one contract fits." if not lots
        else f"{lots} contracts fit." if lots > 1 else "1 contract fits.",
        facts=[
            Fact(label="Contracts", value=lots),
            Fact(label="Loss at the stop", value=float(one * lots + charged), unit=money,
                 how=f"(entry - stop) x lot size x contracts{counted}"),
            Fact(label="Loss of one contract at the stop", value=float(one), unit=money,
                 how="without charges"),
            *([Fact(label="Charges if stopped out", value=float(charged), unit=money)]
              if cost else []),
            Fact(label="Value of the contracts", unit=money,
                 value=float(value * lots)),
            Fact(label="Charges", value="not counted"),
        ],
        status="ok" if known else "partial", reason_code="" if known else "charges_missing",
        notes=[*said, "Check the lot size on the exchange: it changes."]
        + ([] if given.margin else ["Enter the margin, or the size may need more money than "
                                    "you have."]),
        data={"contracts": lots, "loss": one * lots + charged, "charges": charged},
        market=given.market,
    )  # fmt: skip


class PriceRow(Given):
    day: str = Field(max_length=10, description="Day, as 2026-01-31")
    close: float = Field(gt=0, description="Closing price, corrected for splits")


class TargetInput(Given):
    symbol: Symbol | None = Field(None, description="Share, index or fund to read from the data")
    prices: Annotated[list[PriceRow], Field(max_length=5000)] = Field(
        [], description="Or your own closing prices, oldest first"
    )
    target: Percent = Field(Decimal(15), description="Volatility you want in a year, in percent")
    days: int = Field(20, ge=5, le=500, description="Look back over this many daily changes")
    most: Decimal = Field(
        Decimal(100), gt=0, le=300, description="Largest weight, in percent of the account"
    )
    band: Percent = Field(Decimal(5), description="Do nothing for a change smaller than this")
    now: Decimal = Field(
        Decimal(0), ge=0, le=300, description="Weight you hold now, in percent of the account"
    )
    account: Positive | None = Field(None, description="Account value, to get a number of shares")
    trend_days: int | None = Field(
        None, ge=5, le=500, description="Hold less while the price is below its average of N days"
    )
    weak_part: Percent = Field(Decimal(50), description="Part of the weight kept when it is below")
    lot: int = Field(1, ge=1, le=10**6, description="Shares in one lot")
    sessions: int = Field(SESSIONS, ge=200, le=366, description="Trading days in a year")
    market: Market = MARKET


@capability(
    id="risk.volatility_size", service=SERVICE, title="Size by volatility",
    does="The weight that gives a steady yearly volatility, and the trade needed to get there",
    items=("skill:volatility-target-sizer", "X-AT-057"),
    example={"symbol": "NIFTYBEES", "target": 12, "account": 500000, "now": 80},
)  # fmt: skip
def volatility_size(ctx: Context, given: TargetInput) -> Answer:
    prices, day = _prices(ctx, given)
    need = max(given.days + 1, given.trend_days or 0)
    if len(prices) < need:
        raise DataGap("too_short", f"needs {need} days of prices, has {len(prices)}")
    changes = returns.simple(prices).dropna().tail(given.days)
    average = prices.tail(given.trend_days).mean() if given.trend_days else None
    weak = average is not None and prices.iloc[-1] < average
    part = float(given.weak_part) / 100 if weak else 1.0
    try:
        realised = risk.volatility(changes, given.sessions)
        made = sizing.volatility_target(
            float(given.target) / 100, realised, float(given.most) / 100,
            float(given.band) / 100, float(given.now) / 100, part,
        )  # fmt: skip
    except ValueError as problem:
        raise fits(problem) from None
    last, money = float(prices.iloc[-1]), MONEY[given.market]
    trade = None
    if given.account is not None:
        trade = sizing.trade_to_weight(made.after, given.now / 100, given.account, last, given.lot)
    word = "buy" if (trade or 0) > 0 else "sell"
    said = f"Hold {round(made.after * 100, 1)}% of the account in it"
    if not made.moved:
        said = "Change nothing: the difference is inside your band"
    elif trade:
        said += f": {word} {grouped(abs(trade), 0)} shares"
    return Answer(
        headline=f"{said}.",
        facts=[f for f in [
            Fact(label="Weight to hold", value=round(made.after * 100, 2), unit="%"),
            Fact(label="Volatility now", value=round(realised * 100, 2), unit="%",
                 how="spread of daily changes x root of trading days in a year"),
            Fact(label="Weight before the limits", value=round(made.raw * 100, 2), unit="%",
                 how="target volatility / volatility now"),
            Fact(label="Shares to trade", value=trade, unit="shares",
                 how="rounded toward zero; below zero means sell"),
            Fact(label="Last price", value=last, unit=money),
            Fact(label="Below its average", value=weak if average is not None else None),
        ] if f.value is not None],
        notes=["Volatility of the past says little about a sudden shock.",
               "Trade at the next opening price; the share count uses the last close.",
               "Your saved limit for one share is not used here. The check before a trade uses it."]
        + ([] if float(given.most) <= 100 else ["A weight above 100% needs borrowed money."]),
        data={"realised": realised, "raw": made.raw, "capped": made.capped, "after": made.after,
              "moved": made.moved, "trade": trade, "close": last, "average": average,
              "weak": weak},
        as_of=day, market=given.market,
    )  # fmt: skip


def _prices(ctx: Context, given: TargetInput) -> tuple[pd.Series, object]:
    if given.prices:
        ctx.own("the prices you entered")
        try:
            on = pd.DatetimeIndex([p.day for p in given.prices])
        except ValueError:
            raise CannotDo("write each day as 2026-01-31", "bad_day") from None
        if not on.is_monotonic_increasing or not on.is_unique:
            raise CannotDo("the days must be in order, each only once", "bad_day")
        return pd.Series([p.close for p in given.prices], index=on), on[-1].date()
    if given.symbol is None:
        raise CannotDo("enter a symbol or your own prices", "no_prices")
    need = max(given.days + 1, given.trend_days or 0)
    start = local_day(given.market) - timedelta(need * 2 + 20)
    today = local_day(given.market)
    bars = recent(ctx.data.bars(given.symbol, start, market=given.market), today)
    return bars.frame()["close"], bars.last.day

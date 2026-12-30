"""One combination of options, futures and shares: cost, limits, break-even, risk and size."""

from __future__ import annotations

import math
import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import options, spreads
from finbuzz.finance.spreads import READY, Market, Part
from finbuzz.services import written
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    LOT,
    MARGIN,
    MODEL,
    RATE_FIELD,
    SERVICE,
    SPOT,
    Name,
    charges,
    dividend_from,
    example_end,
    implied,
    look_up,
    lot_size,
    no_limit,
    past_volatility,
    percent,
    settlement,
    spot_line,
    years_to,
)  # fmt: skip
from finbuzz.services.risk.common import MARKET, MONEY, Percent
from finbuzz.services.risk.common import Market as Place
from finbuzz.services.risk.cost import BROKER
from finbuzz.services.risk.rates import Broker, brokerage
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

Strategy = Literal[
    "own", "covered_call", "cash_secured_put", "poor_mans_covered_call", "protective_put",
    "collar", "bull_call_spread", "bull_put_spread", "bear_call_spread", "bear_put_spread",
    "long_straddle", "long_strangle", "short_straddle", "short_strangle", "iron_condor",
    "iron_butterfly", "calendar", "diagonal", "ratio_spread",
]  # fmt: skip
PAST_DAYS = 30


class Leg(Given):
    side: Literal["buy", "sell"] = Field(description="buy or sell")
    kind: Literal["call", "put", "future", "share"] = Field(description="What it is")
    strike: Decimal | None = Field(None, gt=0, description="Only for options")
    price: Decimal | None = Field(None, gt=0, description="For one unit. Empty: looked up")
    lots: int = Field(1, ge=1, le=40_000, description="How many lots")
    expiry: date | None = Field(None, description="Empty: the day entered below")


MOST = 10_000_000
"""No strike or price of an option is above it, in rupees or dollars."""
LEGS = rows_of(Leg, "side", "kind", "strike", "price", "lots", "expiry")


class StrategyInput(Given):
    symbol: Symbol | None = Field(None, description="Share or index, such as NIFTY50")
    spot: Decimal | None = SPOT
    strategy: Strategy = Field(
        "own", description="A ready combination, built from your strikes. own: your own lines below"
    )
    strikes: str = Field(
        "", max_length=80, pattern=r"^[\d.,; ]*$", description="Strikes of a ready combination, "
        "from the lowest up, as: 24000; 24500",
    )  # fmt: skip
    premiums: str = Field(
        "", max_length=80, pattern=r"^[\d.,; ]*$", description="Prices of its options in the "
        "order of the strikes, puts before calls, as: 120; 85. Empty: from the saved file, or "
        "worked out from the volatility",
    )  # fmt: skip
    legs: LEGS = lines(
        "Your own combination, one part on each line: buy or sell, call, put, future or share, "
        "strike, price, lots and, if it differs, its last day, as: sell, call, 24500, 85, 1", 12
    )  # fmt: skip
    lots: int = Field(1, ge=1, le=10_000, description="Lots of a ready combination")
    expiry: date = Field(description="Last day of the options")
    later_expiry: date | None = Field(
        None, description="Last day of the longer option of a calendar or diagonal"
    )
    lot: int | None = LOT
    volatility: Decimal | None = Field(
        None, gt=0, le=500, description="Volatility a year in percent. Empty: from the prices of "
        "the options, or from the past of the share"
    )  # fmt: skip
    rate: Decimal = RATE_FIELD
    dividend: Percent = Field(Decimal(0), description="Dividend a year in percent of the price")
    risk_money: Money | None = Field(
        None, gt=0, description="Most you may lose, to see how many of these fit"
    )
    broker: Broker | None = BROKER
    market: Place = MARKET
    old_file: bool = OLD_FILE


@capability(
    id="options.strategy", service=SERVICE, title="Option strategy",
    does="Cost, most profit and most loss, break-even, chance, sensitivity and size of calls and "
    "puts bought and sold: a covered call, a spread, a straddle or any mix with futures and shares",
    items=("skill:options-strategy-advisor", "X-DIV-12", "X-WF-06"),
    private=True,
    example=lambda: {"symbol": "NIFTY50", "spot": 24000, "strategy": "bull_call_spread",
             "strikes": "24000; 24500", "premiums": "310; 120", "expiry": example_end(),
             "lot": 65, "risk_money": 25000},
)  # fmt: skip
def strategy(ctx: Context, given: StrategyInput) -> Answer:
    today = local_day(given.market)
    name = look_up(ctx, given.symbol, given.spot, today, market=given.market,
                   old_file=given.old_file)  # fmt: skip
    size = lot_size(ctx, name, given.lot, given.expiry, today, given.market)
    legs = _legs(given)
    for leg in legs:
        years_to(leg.expiry or given.expiry, today)
    ctx.own("the combination you entered")
    # Time is counted from the day of the price, or an older price would look too volatile.
    market, wide, about = _market(ctx, given, name, name.day)
    parts, rows, guessed = _parts(given, legs, name, market, wide, size, name.day)
    found = spreads.outcome(parts, market)
    end = spreads.first_end(parts)
    money = MONEY[given.market]
    paid = sum(p.units * p.price for p in parts if p.kind != "future")
    chance = spreads.chance_of_gain(parts, market, wide) if end > 0 else None
    now = spreads.greeks(parts, market)
    cost, cost_notes = charges(ctx, parts, given.broker, given.market, today)
    loss = found.most_loss
    title = READY[given.strategy][0] if given.strategy != "own" else "This combination"
    return Answer(
        headline=f"{title}: {_limit(found.most_profit, 'gain', money)}, "
        f"{_limit(loss, 'loss', money)}"
        + (f", break-even at {' and '.join(show(round(b, 2)) for b in found.break_evens)}."
           if found.break_evens else ", and no price at which it breaks even.")
        + (f" {len(guessed)} of its prices {'were' if len(guessed) > 1 else 'was'} worked out and "
           "not seen in the market." if guessed else "") + name.first,
        facts=[
            Fact(label="You pay" if paid >= 0 else "You take in", value=round(abs(paid), 2),
                 unit=money, how="prices x units, without charges"),
            Fact(label="Most gain", unit=money, value=no_limit(found.most_profit)),
            Fact(label="Most loss", unit=money, value=no_limit(loss)),
            Fact(label="Chance of a gain", value=None if chance is None else percent(chance),
                 unit="%", how="at the first end, if the volatility is right; before charges"
                 if chance is not None else "on the last day the hours that are left decide"),
            Fact(label="Charges to open", value=None if cost is None else round(cost, 2),
                 unit=money),
            brokerage(given.broker, given.market),
            Fact(label="Units in one lot", value=size),
            Fact(label="Volatility used", value=percent(wide), unit="%"),
            *_size(given, loss, cost, money),
        ],
        tables=[
            Table(title="The parts",
                  columns=["What", "Units", "Price", "Model price", "Volatility in the price",
                           "Ends"], units=["", "", money, money, "%", ""], rows=rows),
            Table(title="How it reacts now", columns=["If", "It changes by"], units=["", money],
                  rows=[["the share rises by one", round(now.delta, 2)],
                        ["one day passes", round(now.theta, 2)],
                        ["volatility rises by one point", round(now.vega, 2)],
                        ["interest rises by one point", round(now.rho, 2)],
                        ["the first of these, once the share rose by one", round(now.gamma, 4)]]),
            _shock(parts, market, money),
        ],
        charts=[_chart(parts, market, end, found, money)],
        notes=[
            *([f"No price is known of: {', '.join(guessed)}. It was worked out from the volatility "
               "and can be far from the real one, and so can every sum here. Enter the prices."]
              if guessed else []),
            *name.notes, *about, MODEL,
            *([] if spreads.one_end(parts) else [
                "The parts end on different days. Gain and loss are those on the first of them, "
                "with the rest at its model value."]),
            *([MARGIN] if _sells(parts) else []),
            *([_bad(parts, market, end, money)] if loss is None else []),
            *settlement(ctx, name, today, given.market), *_results(ctx, given, today), *cost_notes,
        ],
        data={"paid": paid, "most_profit": found.most_profit, "most_loss": loss,
              "break_evens": list(found.break_evens), "chance": chance, "greeks": vars(now)},
        status="stale" if name.old else "partial" if guessed else "ok",
        reason_code="old_prices" if name.old else "price_worked_out" if guessed else "",
        as_of=name.day, market=given.market,
    )  # fmt: skip


def _limit(value: float | None, word: str, money: str) -> str:
    return f"no limit to the {word}" if value is None else (
        f"most {word} {show(abs(round(value, 2)), money)}")  # fmt: skip


def _numbers(text: str) -> list[Decimal]:
    """24,000; 24,500 or 24000 24500. A comma belongs to the number where it can."""
    made = [written.number(part.strip(",")) for part in re.split(r"[;\s]+", text)
            if part.strip(",")]  # fmt: skip
    if None in made:
        raise CannotDo("write a semicolon between the numbers, as: 24000; 24500")
    if not all(0 < x <= MOST for x in made):
        raise CannotDo("strikes and prices must be numbers above zero")
    return made


def _legs(given: StrategyInput) -> list[Leg]:
    if given.strategy == "own":
        if not given.legs:
            raise CannotDo("choose a ready combination, or enter the parts of your own")
        for leg in given.legs:
            if leg.kind in ("call", "put") and leg.strike is None:
                raise CannotDo("an option needs a strike")
        return given.legs
    if given.legs:
        raise CannotDo("choose a ready combination or enter your own parts, not both")
    title, plan = READY[given.strategy]
    strikes, prices = _numbers(given.strikes), _numbers(given.premiums)
    needed, count = spreads.strikes_needed(given.strategy), sum(k != "share" for _, k, _, _ in plan)
    if len(strikes) != needed or sorted(set(strikes)) != strikes:
        raise CannotDo(f"{title} needs {needed} strike{'s' if needed > 1 else ''}, from the lowest "
                       "up", "strikes")  # fmt: skip
    if prices and len(prices) != count:
        raise CannotDo(f"{title} has {count} options, so it needs {count} prices or none", "prices")
    if any(later for *_, later in plan) and given.later_expiry is None:
        raise CannotDo(f"{title} needs a second, later last day")
    order = sorted((n for n, (_, k, _, _) in enumerate(plan) if k != "share"),
                   key=lambda n: (plan[n][2], plan[n][1] == "call"))  # fmt: skip
    at = {n: prices[place] for place, n in enumerate(order)} if prices else {}
    return [
        Leg(side="buy" if sign > 0 else "sell", kind=kind, lots=abs(sign) * given.lots,
            strike=None if kind == "share" else strikes[place], price=at.get(n),
            expiry=given.later_expiry if later else None)
        for n, (sign, kind, place, later) in enumerate(plan)
    ]  # fmt: skip


def _market(
    ctx: Context, given: StrategyInput, name: Name, today: date
) -> tuple[Market, float, list[str]]:
    """Interest, dividend and the volatility that stands for all, with where they come from."""
    rate, dividend, notes = float(given.rate) / 100, float(given.dividend) / 100, []
    years = years_to(given.expiry, today)
    carried = dividend_from(name, given.expiry, years, rate)
    if not given.dividend and carried is not None:
        dividend = carried
        notes.append("Interest and dividends are taken from the price of the future of that day.")
    market = Market(name.spot, rate, dividend)
    if given.volatility is not None:
        return market, float(given.volatility) / 100, notes
    near = _near(given, name, market, years)
    if near is not None:
        return market, near, [*notes, "The volatility is that of the option nearest to today's "
                              "price."]  # fmt: skip
    if max(years_to(x.expiry or given.expiry, today) for x in _legs(given)) <= 0:
        return market, 0.0, notes
    if given.symbol is None:
        raise CannotDo("enter a volatility, or the prices of all options", "no_volatility")
    try:
        found = past_volatility(ctx, given.symbol, today, PAST_DAYS, given.market)
    except DataGap as gap:
        raise CannotDo(f"no volatility is known: {gap.reason}. Enter one", "no_volatility") from gap
    return market, found, [*notes, f"The volatility is that of the last {PAST_DAYS} trading days. "
                           "The one the market counts with can be higher or lower."]  # fmt: skip


def _near(given: StrategyInput, name: Name, market: Market, years: float) -> float | None:
    """From the priced option closest to the price now, typed or saved."""
    if years <= 0:
        return None
    typed = [(float(x.strike), x.kind, float(x.price)) for x in _legs(given)
             if x.strike and x.price and x.expiry in (None, given.expiry)]  # fmt: skip
    known = typed or [(c.strike, c.kind, c.settle) for c in name.priced(
        lambda c: c.strike and c.expiry == given.expiry and c.open_interest)]  # fmt: skip
    for strike, kind, price in sorted(known, key=lambda x: abs(x[0] - market.spot))[:6]:
        if found := implied(kind, price, market, strike, years):
            return found
    return None


def _parts(
    given: StrategyInput, legs: list[Leg], name: Name, market: Market, wide: float, size: int,
    today: date,
) -> tuple[list[Part], list[list], list[str]]:  # fmt: skip
    """The parts, a row for each, and those whose price nobody knows."""
    parts, rows, guessed = [], [], []
    for leg in legs:
        units = leg.lots * size * (1 if leg.side == "buy" else -1)
        ends = leg.expiry or given.expiry
        years = years_to(ends, today)
        strike = float(leg.strike or 0)
        price = None if leg.price is None else float(leg.price)
        if leg.kind in ("share", "future"):
            if price is None and leg.kind == "future" and (c := name.contract("future", ends)):
                price = c.settle
            part = Part(leg.kind, units, market.spot if price is None else price)
            rows.append([leg.kind.capitalize(), units, round(part.price, 2), None, None,
                         ends if leg.kind == "future" else None])  # fmt: skip
        else:
            if price is None and (c := name.contract(leg.kind, ends, strike)):
                price = c.settle
            own = implied(leg.kind, price, market, strike, years) if price and years > 0 else None
            used = own or wide
            fair = spreads.worth(Part(leg.kind, 1, 0, strike, years, wide), market.spot, market)
            if price is None:
                if years <= 0:
                    raise CannotDo("enter the prices: on the last day no price can be worked out",
                                   "no_price")  # fmt: skip
                price = fair
                guessed.append(f"{leg.kind} {show(strike)}")
            part = Part(leg.kind, units, price, strike, years, used)
            rows.append([f"{leg.kind.capitalize()} {show(strike)}", units, round(price, 2),
                         round(fair, 2), None if own is None else percent(own), ends])  # fmt: skip
        parts.append(part)
    if not any(p.is_option for p in parts):
        raise CannotDo("there is no option in it. 'Futures premium' looks at futures alone")
    return parts, rows, guessed


def _sells(parts: list[Part]) -> bool:
    return any(p.units < 0 and p.is_option or p.kind == "future" for p in parts)


def _bad(parts: list[Part], market: Market, end: float, money: str) -> str:
    """Only a rise can cost without a limit. The first of these that loses is named."""
    said = "There is no limit to the loss."
    for rise in (20, 50, 100, 200, 400):
        cost = spreads.result(parts, market.spot * (1 + rise / 100), market, end)
        if cost < 0:
            return f"{said} A rise of {rise}% would cost about {show(round(-cost, 2), money)}."
    return said


def _size(given: StrategyInput, loss: float | None, cost: float | None, money: str) -> list[Fact]:
    """How many of the whole combination fit the loss that was allowed."""
    if given.risk_money is None:
        return []
    if loss is None or loss >= 0:
        return [Fact(label="How many of these fit your risk", value=None,
                     how="not known: the loss has no limit, or there is none")]  # fmt: skip
    # Closing costs about as much as opening.
    one = -loss + 2 * (cost or 0)
    return [Fact(label="How many of these fit your risk", value=math.floor(
                 float(given.risk_money) / one),
                 how="most you may lose / (most loss + charges twice), rounded down")]  # fmt: skip


def _shock(parts: list[Part], market: Market, money: str) -> Table:
    """Tomorrow, with another price and another volatility: after results it often falls at once."""
    end = min(1 / options.DAYS, spreads.first_end(parts))
    changes = (-0.3, 0.0, 0.3)
    return Table(
        title="Tomorrow, if price and volatility jump",
        columns=["Price changes by", *(f"Volatility {c * 100:+.0f}%" if c else "Volatility same"
                                       for c in changes)],
        units=["%", money, money, money],
        rows=[[round(move * 100), *(round(spreads.result(parts, market.spot * (1 + move), market,
                                                         end, 1 + c), 2) for c in changes)]
              for move in (-0.1, -0.05, 0.0, 0.05, 0.1)],
    )  # fmt: skip


def _chart(
    parts: list[Part], market: Market, end: float, found: options.Outcome, money: str
) -> Chart:
    points = sorted({*spot_line(market.spot, 0.2, 21), *(p.strike for p in parts if p.strike),
                     *(round(b, 2) for b in found.break_evens)})  # fmt: skip
    points = [p for p in points if market.spot * 0.6 <= p <= market.spot * 1.4]
    return Chart(
        title="Gain and loss by price", x=points, unit=money,
        series={"At the first end": [round(spreads.result(parts, p, market, end), 2)
                                     for p in points],
                "Today": [round(spreads.result(parts, p, market), 2) for p in points]},
    )  # fmt: skip


def _results(ctx: Context, given: StrategyInput, today: date) -> list[str]:
    """Results before the end make options dear, and the volatility falls right after them."""
    if given.symbol is None:
        return []
    try:
        found = ctx.data.events(today, given.expiry, symbols=[given.symbol], market=given.market)
    except DataGap:
        return ["Whether results come before the end is not known here. Look it up: after them the "
                "volatility often falls at once."]  # fmt: skip
    days = [e.day for e in found if e.kind == "results"]
    return [f"Results are due on {days[0]:%d %b %Y}, before the options end. Options are dear "
            "before them and the volatility often falls right after. The table for tomorrow shows "
            "what that does."] if days else []  # fmt: skip

"""Shares you own with a call sold, a put bought, or both, next to doing nothing."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import spreads
from finbuzz.finance.spreads import Market, Part
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    LOT,
    MARGIN,
    RATE_FIELD,
    SERVICE,
    SPOT,
    Name,
    charges,
    example_end,
    look_up,
    lot_size,
    no_limit,
    past_volatility,
    percent,
    rupees,
    settlement,
    spot_line,
    years_to,
)  # fmt: skip
from finbuzz.services.risk.cost import BROKER
from finbuzz.services.risk.rates import Broker, brokerage
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

USUAL = 0.05


class ProtectInput(Given):
    symbol: Symbol = Field(description="The share you own, such as INFY")
    shares: int = Field(gt=0, le=10**9, description="How many you own")
    expiry: date = Field(description="Last day of the options")
    put_strike: Decimal | None = Field(
        None, gt=0, description="Strike of the put you would buy. Empty: the one nearest to 5% "
        "below, from the saved file"
    )  # fmt: skip
    put_price: Decimal | None = Field(None, gt=0, description="Its price. Empty: looked up")
    call_strike: Decimal | None = Field(
        None, gt=0, description="Strike of the call you would sell. Empty: the one nearest to 5% "
        "above, from the saved file"
    )  # fmt: skip
    call_price: Decimal | None = Field(None, gt=0, description="Its price. Empty: looked up")
    spot: Decimal | None = SPOT
    lot: int | None = LOT
    volatility: Decimal | None = Field(
        None, gt=0, le=500, description="Volatility a year in percent, to work out a price that is "
        "not known"
    )  # fmt: skip
    rate: Decimal = RATE_FIELD
    broker: Broker | None = BROKER
    old_file: bool = OLD_FILE


@capability(
    id="options.protect", service=SERVICE, title="Protect my shares",
    does="Compares a covered call, a protective put and a collar on shares you own with doing "
    "nothing: cost, worst case and what you give up", items=("N-26", "X-DIV-12"), private=True,
    example=lambda: {"symbol": "INFY", "shares": 800, "expiry": example_end(),
             "spot": 1500, "lot": 400,
             "put_strike": 1420, "put_price": 22, "call_strike": 1580, "call_price": 25},
)  # fmt: skip
def protect(ctx: Context, given: ProtectInput) -> Answer:
    today = local_day("IN")
    years = years_to(given.expiry, today)
    ctx.own("the shares you entered")
    name = look_up(ctx, given.symbol, given.spot, today, old_file=given.old_file)
    if name.index:
        raise CannotDo(f"{given.symbol} is an index. For a whole portfolio open 'Portfolio hedge'")
    size = lot_size(ctx, name, given.lot, given.expiry, today)
    lots, spot = given.shares // size, name.spot
    if not lots:
        raise CannotDo(f"one lot is {show(size)} shares and you own {show(given.shares)}. An "
                       "option would be larger than what you own", "less_than_lot")  # fmt: skip
    put, call, about, unseen = _options(ctx, given, name, years, today)
    units, over = lots * size, given.shares - lots * size
    own = Part("share", given.shares, spot)
    put_part, call_part = (Part(k, s * units, p, float(x)) for k, s, (x, p) in
                           (("put", 1, put), ("call", -1, call)))  # fmt: skip
    ways = {"Do nothing": [own], "Covered call": [own, call_part],
            "Protective put": [own, put_part], "Collar": [own, put_part, call_part]}  # fmt: skip
    market = Market(spot)
    rows, notes = [], []
    for said, parts in ways.items():
        found = spreads.outcome(parts, market)
        paid = sum(p.units * p.price for p in parts[1:])
        cost, more = charges(ctx, parts[1:], given.broker, "IN", today)
        notes += [n for n in more if n not in notes]
        rows.append([said, round(paid, 2), None if cost is None else round(cost, 2),
                     round(found.most_loss, 2),
                     no_limit(found.most_profit),
                     round(found.break_evens[0], 2) if found.break_evens else None])  # fmt: skip
    line = spot_line(spot)
    put_row = rows[2]
    return Answer(
        headline=f"A put at {show(float(put[0]))} costs {rupees(put_row[1])}, like "
        f"{show(percent(put_row[1] / (spot * given.shares), 2), '%')} of your shares, and holds "
        f"the loss at {rupees(abs(put_row[3]))}"
        + (" with the shares that no lot covers." if over else ".")
        + (f" The price of the {' and the '.join(unseen)} was worked out and not seen in the "
           "market." if unseen else "") + name.first,
        facts=[
            Fact(label="Your shares are worth", value=round(spot * given.shares, 2), unit="INR"),
            Fact(label="Shares covered", value=units, unit="shares", how="whole lots only"),
            Fact(label="Shares not covered", value=over, unit="shares"),
            Fact(label="Cost of the put", value=put_row[1], unit="INR"),
            Fact(label="Taken in for the call", value=round(-rows[1][1], 2), unit="INR"),
            Fact(label="Cost of both together", value=rows[3][1], unit="INR",
                 how="below zero: you take in more than you pay"),
            brokerage(given.broker, "IN"),
        ],
        tables=[
            Table(title="Side by side", columns=["Way", "Paid for options", "Charges", "Worst case",
                                                 "Best case", "Even at a price of"],
                  units=["", "INR", "INR", "INR", "INR", "INR"], rows=rows),
            Table(title="Gain and loss if the price ends at", columns=["Price", "Change", *ways],
                  units=["INR", "%", *["INR"] * 4],
                  rows=[[p, percent(p / spot - 1),
                         *(round(spreads.result(w, p, market), 2) for w in ways.values())]
                        for p in line]),
        ],
        charts=[Chart(title="Gain and loss by price", x=line, unit="INR",
                      series={k: [round(spreads.result(w, p, market), 2) for p in line]
                              for k, w in ways.items()})],
        notes=[
            "Counted from today's price and not from what you paid. The worst case of an "
            "unprotected share is a price of zero.",
            f"With the call you give up every gain above {show(float(call[0]))} on the covered "
            "shares.", *about, *name.notes, MARGIN, *settlement(ctx, name, today, "IN"),
            "Shares that are taken from you through a call count as sold: tax on the gain is due.",
            *notes,
        ],
        data={"ways": {r[0]: {"paid": r[1], "worst": r[3],
                               "best": None if isinstance(r[4], str) else r[4]} for r in rows},
              "covered": units},
        status="stale" if name.old else "partial" if unseen else "ok",
        reason_code="old_prices" if name.old else "price_worked_out" if unseen else "",
        as_of=name.day, market="IN",
    )  # fmt: skip


def _options(
    ctx: Context, given: ProtectInput, name: Name, years: float, today: date
) -> tuple[tuple[float, float], tuple[float, float], list[str], list[str]]:
    """Strike and price of both, what must be said about them, and whose price nobody knows."""
    made, said, unseen = [], [], []
    for kind, strike, price, sign in (
        ("put", given.put_strike, given.put_price, -1),
        ("call", given.call_strike, given.call_price, 1),
    ):
        at = float(strike) if strike else _nearest(name, kind, given.expiry, sign)
        if (at - name.spot) * sign < 0:
            said.append(f"The {kind} is already in the money, so it costs more and does more.")
        if price is None and (held := name.contract(kind, given.expiry, at)):
            price = held.settle
        if price is None and years <= 0:
            raise CannotDo(f"enter the price of the {kind}: on the last day none can be worked "
                           "out", "no_price")  # fmt: skip
        if price is None:
            wide = _wide(ctx, given, today)
            part = Part(kind, 1, 0, at, years, wide)
            price = spreads.worth(part, name.spot, Market(name.spot, float(given.rate) / 100))
            unseen.append(kind)
            said.append(f"No price of the {kind} is known. It was worked out from a volatility "
                        f"of {percent(wide)}% and can be far from the real one.")  # fmt: skip
        made.append((at, float(price)))
    if made[0][0] >= made[1][0]:
        raise CannotDo("the strike of the put must be below that of the call")
    return made[0], made[1], said, unseen


def _nearest(name: Name, kind: str, expiry: date, sign: int) -> float:
    held = [c.strike for c in name.priced(
        lambda c: c.kind == kind and c.expiry == expiry and c.volume
        and (c.strike - name.spot) * sign > 0)]  # fmt: skip
    if not held:
        raise CannotDo(f"enter the strike of the {kind}: no saved file has options for that day"
                       + name.unused, "no_strike")  # fmt: skip
    return min(held, key=lambda k: abs(k - name.spot * (1 + sign * USUAL)))


def _wide(ctx: Context, given: ProtectInput, today: date) -> float:
    if given.volatility is not None:
        return float(given.volatility) / 100
    try:
        return past_volatility(ctx, given.symbol, today, 60, "IN")
    except DataGap as gap:
        raise CannotDo(f"enter the prices of the options, or a volatility: {gap.reason}",
                       "no_price") from gap  # fmt: skip

"""How many index futures or puts would offset a fall of your shares, and what is left open."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import risk, spreads
from finbuzz.finance.spreads import Market, Part
from finbuzz.services import held
from finbuzz.services.funds.common import values
from finbuzz.services.held import HOLDINGS
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    LOT,
    MARGIN,
    SERVICE,
    Name,
    charges,
    example_end,
    look_up,
    lot_size,
    percent,
    rupees,
    years_to,
)  # fmt: skip
from finbuzz.services.priced import corrected
from finbuzz.services.risk.common import Percent
from finbuzz.services.risk.cost import BROKER
from finbuzz.services.risk.rates import Broker, brokerage
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

LOOK_BACK, LEAST = 365, 60
FALLS = (-0.2, -0.1, -0.05, 0.0, 0.05, 0.1)
LOOSE = 0.5


class HedgeInput(Given):
    holdings: HOLDINGS = held.typed()
    file: UUID | None = held.statement()
    index: Symbol = Field("NIFTY50", description="The index whose futures and puts you would use")
    spot: Decimal | None = Field(None, gt=0, description="The index now. Empty: its last close")
    expiry: date = Field(description="Last day of the contracts")
    future_price: Decimal | None = Field(
        None, gt=0, description="Price of the future. Empty: from the saved file"
    )
    put_strike: Decimal | None = Field(
        None, gt=0, description="Strike of the put. Empty: the nearest to the index in the file"
    )
    put_price: Decimal | None = Field(
        None, gt=0, description="Price of the put. Empty: from the saved file"
    )
    part: Percent = Field(Decimal(100), description="How much of the fall to offset, in percent")
    beta: Decimal | None = Field(
        None, gt=0, le=5, description="How strongly your shares follow the index, if you know it. "
        "1 is as much as the index. Empty: measured over one year"
    )  # fmt: skip
    lot: int | None = LOT
    broker: Broker | None = BROKER
    old_file: bool = OLD_FILE


@dataclass(frozen=True)
class Mix:
    value: float
    beta: float
    fits: float | None
    """How much of its moves are moves of the index, 0 to 1."""
    rows: list[list]
    missing: dict[str, str]
    notes: list[str]
    day: date


@capability(
    id="options.hedge", service=SERVICE, title="Portfolio hedge",
    does="How many Nifty futures or puts would offset a fall of your holdings, what each costs, "
    "and what is left after a fall or a rise", items=("N-27", "X-DIV-12"), private=True, slow=True,
    example=lambda: {"holdings": "INFY, 400\nHDFCBANK, 600\nITC, 1500", "expiry": example_end(),
             "future_price": 24120, "put_strike": 24000, "put_price": 260, "lot": 65},
)  # fmt: skip
def hedge(ctx: Context, given: HedgeInput) -> Answer:
    today = local_day("IN")
    years_to(given.expiry, today)
    asked, notes = held.read(ctx, given.holdings, given.file)
    name = look_up(ctx, given.index, given.spot, today, old_file=given.old_file)
    if not name.index:
        raise CannotDo(f"{given.index} is no index with futures. Use NIFTY50 or NIFTYBANK")
    size = lot_size(ctx, name, given.lot, given.expiry, today)
    mix = _mix(ctx, given, asked, today)
    exposed = mix.value * mix.beta * float(given.part) / 100
    lots = round(exposed / (name.spot * size))
    one = name.spot * size
    ways = _ways(given, name, lots * size)
    market = Market(name.spot)
    rows, costs = [], []
    for said, parts in ways.items():
        cost, more = charges(ctx, parts, given.broker, "IN", today)
        costs += [n for n in more if n not in costs]
        paid = sum(p.units * p.price for p in parts if p.is_option)
        after = [round(_after(mix, parts, market, f), 2) for f in (-0.1, 0.0, 0.1)]
        rows.append([said, lots, round(paid, 2), None if cost is None else round(cost, 2), *after])
    status, code = _state(lots, mix, name)
    return Answer(
        headline=_headline(lots, given, mix, one, ways)
        + (f" Not counted, because too little is known: {', '.join(mix.missing)}." if mix.missing
           else "") + name.first,
        facts=[
            Fact(label="Your holdings are worth", value=round(mix.value, 2), unit="INR"),
            Fact(label="They follow the index by", value=round(mix.beta, 2),
                 how="beta: 1 is as much as the index; from daily changes of one year"),
            Fact(label="Worth in index terms", value=round(mix.value * mix.beta, 2), unit="INR",
                 how="worth x beta"),
            Fact(label="Moves that are those of the index", unit="%",
                 value=None if mix.fits is None else percent(mix.fits),
                 how="square of the correlation of daily changes"),
            Fact(label="Lots", value=lots, how="worth in index terms x part / one lot, rounded"),
            Fact(label="One lot is worth", value=round(one, 2), unit="INR"),
            Fact(label="Left open or too much", value=round(exposed - lots * one, 2), unit="INR",
                 how="because only whole lots exist; below zero is too much"),
            brokerage(given.broker, "IN"),
        ],
        tables=[
            Table(title="Side by side",
                  columns=["Way", "Lots", "Paid for puts", "Charges", "Index falls 10%",
                           "Index stays", "Index rises 10%"],
                  units=["", "", "INR", "INR", "INR", "INR", "INR"],
                  rows=[["Do nothing", 0, 0, 0, *(round(mix.value * mix.beta * f, 2)
                                                  for f in (-0.1, 0.0, 0.1))], *rows]),
            Table(title="Your holdings", columns=["Share", "Worth", "Follows the index by"],
                  units=["", "INR", ""], rows=mix.rows),
            Table(title="Left out", columns=["Share", "Why"],
                  rows=[[s, w] for s, w in mix.missing.items()]),
        ],
        charts=[Chart(title="Result at the end by move of the index", unit="INR",
                      x=[f"{percent(f):+g}%" for f in FALLS],
                      series={"Do nothing": [round(mix.value * mix.beta * f, 2) for f in FALLS]}
                      | {k: [round(_after(mix, w, market, f), 2) for f in FALLS]
                         for k, w in ways.items()})],
        notes=[
            "It offsets moves of the whole market. A fall of one of your shares alone stays with "
            "you, and beta changes: in a crash most shares follow the index more closely.",
            *([f"Only {percent(mix.fits)}% of the moves of your shares were those of the index. "
               "This hedge fits badly: it can lose while your shares lose too."]
              if mix.fits is not None and mix.fits < LOOSE else []),
            "With futures you also give up the gain when the market rises, and pay losses every "
            "day in cash. A put costs its price and no more.",
            *_unpriced(ways), *mix.notes, *notes, *name.notes, MARGIN, *costs,
        ],
        data={"value": mix.value, "beta": mix.beta, "lots": lots, "fits": mix.fits,
              "missing": mix.missing},
        status=status, reason_code=code, as_of=min(mix.day, name.day), market="IN",
    )  # fmt: skip


def _headline(lots: int, given: HedgeInput, mix: Mix, one: float, ways: dict) -> str:
    if not lots:
        return (f"One lot of {given.index} is worth {rupees(one)}, more than twice what there is "
                "to offset. No whole lot fits.")  # fmt: skip
    how = " or ".join(w.lower() for w in ways) or "contracts"
    many, wanted = "s" if lots > 1 else "", float(given.part)
    # Only whole lots exist, so what they offset is not quite what was asked for.
    part = round(lots * one / (mix.value * mix.beta) * 100)
    asked = "" if part == round(wanted) else f" You asked for {show(wanted, '%')}."
    return (f"{lots} lot{many} of {given.index} ({how}) would offset about {part}% of what a move "
            f"of the index does to your holdings.{asked}")  # fmt: skip


def _state(lots: int, mix: Mix, name: Name) -> tuple[str, str]:
    if name.old:
        return "stale", "old_prices"
    if not lots:
        return "partial", "less_than_lot"
    return ("partial", "not_all_known") if mix.missing else ("ok", "")


def _mix(ctx: Context, given: HedgeInput, asked: list, today: date) -> Mix:
    start = today - timedelta(LOOK_BACK)
    index = corrected(ctx.data.bars(given.index, start, today)).frame()["close"].pct_change()
    changes, worth, rows, missing, days = {}, {}, [], {}, []
    for n, h in enumerate(asked, 1):
        ctx.progress(f"Reading holding {n} of {len(asked)}")
        try:
            line = (values(ctx, h.symbol, start, today) if h.symbol.isdigit() else
                    corrected(ctx.data.bars(h.symbol, start, today)).frame()["close"])  # fmt: skip
        except (DataGap, CannotDo) as gap:
            missing[h.symbol] = gap.reason
            continue
        both = pd.concat([line.pct_change(), index], axis=1, join="inner").dropna()
        if len(both) < LEAST and given.beta is None:
            missing[h.symbol] = f"only {len(both)} days in common with the index"
            continue
        worth[h.symbol] = float(h.quantity) * float(line.iloc[-1])
        changes[h.symbol] = line.pct_change()
        days.append(pd.Timestamp(line.index[-1]).date())
        rows.append([h.symbol, round(worth[h.symbol], 2), None if len(both) < LEAST
                     else round(risk.beta(both.iloc[:, 0], both.iloc[:, 1]), 2)])  # fmt: skip
    if not worth:
        raise CannotDo("no price of these holdings is known. " + "; ".join(
            f"{s}: {w}" for s, w in missing.items()), "no_price")  # fmt: skip
    whole = sum(worth.values())
    table = pd.DataFrame(changes)
    weights = pd.Series(worth) / whole
    # Only days on which all of them traded, so that no share counts as still.
    mix = (table * weights).sum(axis=1, min_count=len(weights)).dropna()
    both = pd.concat([mix, index], axis=1, join="inner").dropna()
    notes, fits = [], None
    if len(both) >= LEAST:
        fits = risk.correlation(both.iloc[:, 0], both.iloc[:, 1]) ** 2
    if given.beta is not None:
        beta = float(given.beta)
        notes.append(f"Beta {beta:g} is the one you entered.")
    elif len(both) >= LEAST:
        beta = risk.beta(both.iloc[:, 0], both.iloc[:, 1])
    else:
        raise CannotDo("your holdings have too few days in common. Enter a beta", "no_beta")
    if beta <= 0:
        raise CannotDo("your holdings did not move with this index, so its contracts would not "
                       "protect them", "no_link")  # fmt: skip
    return Mix(whole, beta, fits, sorted(rows, key=lambda r: -r[1]), missing, notes, min(days))


def _ways(given: HedgeInput, name: Name, units: int) -> dict[str, list[Part]]:
    if not units:
        return {}
    ways = {}
    future = given.future_price or getattr(name.contract("future", given.expiry), "settle", None)
    if future:
        ways["Futures sold"] = [Part("future", -units, float(future))]
    strike = float(given.put_strike) if given.put_strike else _nearest(name, given.expiry)
    price = given.put_price
    if strike and price is None:
        price = getattr(name.contract("put", given.expiry, strike), "settle", None)
    if strike and price:
        ways[f"Puts at {show(strike)}"] = [Part("put", units, float(price), strike)]
    if not ways:
        raise CannotDo("enter the price of the future, or a put with its strike and price: no "
                       "saved file has them for that day" + name.unused, "no_price")  # fmt: skip
    return ways


def _nearest(name: Name, expiry: date) -> float | None:
    found = [c.strike for c in name.priced(
        lambda c: c.kind == "put" and c.expiry == expiry and c.volume)]  # fmt: skip
    return min(found, key=lambda k: abs(k - name.spot), default=None)


def _unpriced(ways: dict) -> list[str]:
    if len(ways) != 1:
        return []
    lacks = "puts" if "Futures sold" in ways else "futures"
    return [f"No price of {lacks} is known for that day, so only one way is shown."]


def _after(mix: Mix, parts: list[Part], market: Market, move: float) -> float:
    """At the end of the contracts, if the shares follow the index as they did."""
    return mix.value * mix.beta * move + spreads.result(parts, market.spot * (1 + move), market)

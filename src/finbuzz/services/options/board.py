"""Where the open options of a name stand: by strike, puts against calls, and what changed."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import Field

from finbuzz.finance import spreads
from finbuzz.finance.spreads import Market
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    CHAIN_HELP,
    RATE_FIELD,
    SERVICE,
    dividend_from,
    implied,
    look_up,
    percent,
    years_to,
)  # fmt: skip
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

SHOWN = 10


class BoardInput(Given):
    symbol: Symbol = Field(description=f"Share or index, such as NIFTY50. {CHAIN_HELP}")
    expiry: date | None = Field(None, description="Last day of the options. Empty: the next one")
    around: int = Field(SHOWN, ge=3, le=40, description="How many strikes to show on each side")
    rate: Decimal = RATE_FIELD
    old_file: bool = OLD_FILE


@capability(
    id="options.board", service=SERVICE, title="Options position board",
    does="Open interest by strike, puts against calls, max pain and how they changed on the last "
    "saved day", items=("N-23", "X-DIV-12"),
    example={"symbol": "NIFTY50", "around": 10},
)  # fmt: skip
def board(ctx: Context, given: BoardInput) -> Answer:
    today = local_day("IN")
    name = look_up(ctx, given.symbol, None, today, need_chain=True, old_file=given.old_file)
    chain = name.chain
    ahead = [e for e in chain.expiries if e >= chain.day
             and any(c.kind != "future" and c.expiry == e for c in chain.contracts)]  # fmt: skip
    if not ahead:
        raise CannotDo(f"the saved file holds no options of {given.symbol}", "no_options")
    expiry = given.expiry or next((e for e in ahead if e >= today), ahead[0])
    if expiry not in ahead:
        days = ", ".join(f"{e:%d %b %Y}" for e in ahead[:8])
        raise CannotDo(f"no options end on {expiry:%d %b %Y}. In the file: {days}", "no_expiry")
    held = [c for c in chain.contracts if c.expiry == expiry and c.strike]
    calls = {c.strike: c for c in held if c.kind == "call"}
    puts = {c.strike: c for c in held if c.kind == "put"}
    sums = {
        k: tuple(sum(getattr(c, part) for c in side.values())
                 for part in ("open_interest", "oi_change", "volume"))
        for k, side in (("calls", calls), ("puts", puts))
    }  # fmt: skip
    if not sums["calls"][0] and not sums["puts"][0]:
        raise CannotDo("nobody holds an option for that day", "nothing_open")
    pain = spreads.pain({k: c.open_interest for k, c in calls.items()},
                        {k: c.open_interest for k, c in puts.items()})  # fmt: skip
    spot = chain.spot or name.spot
    ratio = _ratio(sums["puts"][0], sums["calls"][0])
    before = _ratio(sums["puts"][0] - sums["puts"][1], sums["calls"][0] - sums["calls"][1])
    strikes = sorted(calls.keys() | puts.keys())
    near = sorted(sorted(strikes, key=lambda k: abs(k - spot))[: 2 * given.around + 1])
    middle = min(calls.keys() & puts.keys(), key=lambda k: abs(k - spot), default=None)
    years = max(years_to(expiry, chain.day), 0)
    rate = float(given.rate) / 100
    market = Market(spot, rate, dividend_from(name, expiry, years, rate) or 0.0)
    old = (today - chain.day).days > 5
    return Answer(
        headline=f"On {chain.day:%d %b %Y} the open puts on {given.symbol} were {show(ratio)} "
        f"times the open calls, for {expiry:%d %b %Y}." if ratio is not None else
        f"On {chain.day:%d %b %Y} no call on {given.symbol} was open for {expiry:%d %b %Y}.",
        facts=[
            Fact(label="Puts for each call", value=ratio, how="open puts / open calls"),
            Fact(label="The day before", value=before, how="from the change that the file states"),
            Fact(label="Puts for each call in trades", value=_ratio(sums["puts"][2],
                                                                    sums["calls"][2])),
            Fact(label="Max pain", value=pain,
                 how="the strike at which all options together pay out least"),
            Fact(label="Price of the share or index", value=round(spot, 2), unit="INR"),
            Fact(label="Move that the options count with", unit="%",
                 value=_move(calls, puts, middle, spot),
                 how="price of a call and a put at the nearest strike / price"),
        ],
        tables=[
            Table(title="By strike",
                  columns=["Strike", "Calls open", "Change", "Call price", "Call volatility",
                           "Puts open", "Change ", "Put price", "Put volatility"],
                  units=["INR", "units", "units", "INR", "%", "units", "units", "INR", "%"],
                  rows=[[k, *_side(calls.get(k), market, years), *_side(puts.get(k), market, years)]
                        for k in near]),
            Table(title="Where most is open", columns=["Kind", "Strike", "Open", "Change"],
                  units=["", "INR", "units", "units"],
                  rows=[[said, c.strike, c.open_interest, c.oi_change]
                        for said, side in (("Calls", calls), ("Puts", puts))
                        for c in sorted(side.values(), key=lambda c: -c.open_interest)[:3]]),
        ],
        charts=[Chart(title="Open by strike", kind="bar", x=near, unit="units", series={
            "Calls": [calls[k].open_interest if k in calls else 0 for k in near],
            "Puts": [puts[k].open_interest if k in puts else 0 for k in near]})],
        notes=[
            "Every open option has a buyer and a seller. The board does not say who of them is "
            "right, or who is a bank and who a private person.",
            "Max pain and the ratio of puts to calls have no proven power to tell where the price "
            "goes.", *name.notes,
        ],
        data={"ratio": ratio, "pain": pain, "expiry": expiry, "day": chain.day},
        status="stale" if old else "ok", reason_code="old_file" if old else "", as_of=chain.day,
        market="IN",
    )  # fmt: skip


def _ratio(puts: float, calls: float) -> float | None:
    return round(puts / calls, 2) if calls > 0 and puts >= 0 else None


def _move(calls: dict, puts: dict, strike: float | None, spot: float) -> float | None:
    if strike is None:
        return None
    return percent((calls[strike].settle + puts[strike].settle) / spot)


def _side(held, market: Market, years: float) -> list:
    if held is None:
        return [None, None, None, None]
    # The price of an option in which nobody trades is an old one.
    wide = implied(held.kind, held.settle, market, held.strike, years) if held.volume else None
    return [held.open_interest, held.oi_change, held.settle, None if wide is None
            else percent(wide)]  # fmt: skip

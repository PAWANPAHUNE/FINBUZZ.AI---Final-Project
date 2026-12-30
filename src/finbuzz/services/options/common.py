"""What the option services share: the saved chain, lot sizes, rates, costs and honest limits."""

from __future__ import annotations

import math
from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
from pydantic import Field

from finbuzz.data.contracts import Chain, Contract, DataGap
from finbuzz.data.order import COMES, NOW
from finbuzz.data.symbols import ALIASES
from finbuzz.finance import options
from finbuzz.finance.spreads import Market, Part
from finbuzz.services import saved
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.priced import corrected
from finbuzz.services.risk.rates import Broker, tariff
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

SERVICE = "Derivatives & Hedging Lab"
RATE = Decimal(6)
OLD = 5
NEAR = 0.005
US_LOT = 100
INDICES = {*saved.LOTS, "SENSEX", "BANKEX"}
CHAIN_HELP = f"Finbuzz reads it from NSE's daily derivatives file. {COMES}. {NOW}"
RATE_FIELD = Field(
    RATE, ge=0, le=30, description="Interest a year without risk that you assume, in percent"
)
SPOT = Field(None, gt=0, description="Price of the share or index now. Empty: its last close")
LOT = Field(None, ge=1, le=10**6, description="Units in one lot. Empty: looked up")
MARGIN = (
    "Whoever sells an option or trades a future must leave margin with the broker. Its sum is not "
    "in here: the exchange's risk file is not read by Finbuzz. Your broker's margin calculator "
    "shows it."
)
TUESDAY = 1
"""On which weekday the contracts of NSE end."""


def example_end(months: int = 0) -> str:
    """The last Tuesday of a month, at least three weeks away, for the examples: they may not stand
    on contracts that have ended. A holiday on that day is not looked up."""
    day = local_day("IN") + timedelta(21)
    while True:
        last = day.replace(day=monthrange(day.year, day.month)[1])
        last -= timedelta((last.weekday() - TUESDAY) % 7)
        if last >= day and not months:
            return last.isoformat()
        months -= last >= day
        day = (day.replace(day=1) + timedelta(32)).replace(day=1)


def example_week_end() -> str:
    """The next Tuesday, on which the options of the week end. It can be today."""
    today = local_day("IN")
    return (today + timedelta((TUESDAY - today.weekday()) % 7)).isoformat()


MODEL = (
    "Worth before the end is a model value (Black-Scholes, European options, one steady "
    "volatility). Real prices differ, most of all far from today's price."
)


@dataclass
class Name:
    """One share or index with what is known of its derivatives."""

    symbol: str
    spot: float
    day: date
    index: bool
    chain: Chain | None = None
    notes: list[str] = field(default_factory=list)
    old: bool = False
    fits: bool = True
    """Whether the saved prices belong to the price now. An option of last week does not."""
    left: Chain | None = None
    """A file that is too old and was not used, because nobody said yes to it."""
    today: date | None = None
    took: bool = False
    """Whether something in the answer is from the file."""

    def contract(self, kind: str, expiry: date, strike: float | None = None) -> Contract | None:
        return next(
            iter(
                self.priced(
                    lambda c: (c.kind, c.expiry) == (kind, expiry) and strike in (None, c.strike)
                )
            ),
            None,
        )

    def priced(self, wanted: Callable[[Contract], bool]) -> list[Contract]:
        """Contracts whose saved price belongs to the price now."""
        found = [c for c in (self.chain.contracts if self.chain and self.fits else ())
                 if wanted(c)]  # fmt: skip
        if found:
            self.take()
        return found

    def take(self) -> None:
        self.took = True
        self.old = self.old or bool(saved.why_too_old(self.chain, self.today))

    @property
    def first(self) -> str:
        """For the end of the headline: the day of a file that is not of these days."""
        if not self.took or (self.today - self.chain.day).days <= saved.RECENT:
            return ""
        return f" From the saved file of {self.chain.day:%d %b %Y}."

    @property
    def unused(self) -> str:
        """For the end of a refusal."""
        if self.left is None:
            return ""
        return (
            f". The saved file of {self.left.day:%d %b %Y} was not used: "
            f"{saved.why_too_old(self.left, self.today)}. {NOW}, or {saved.YES}"
        )


def known_as(symbol: str | None) -> str | None:
    """NIFTY and BANKNIFTY are what most people write."""
    return ALIASES.get(symbol, symbol) if symbol else symbol


def look_up(
    ctx: Context, symbol: str | None, spot: Decimal | None, today: date, *, market: str = "IN",
    need_chain: bool = False, old_file: bool = False,
) -> Name:  # fmt: skip
    """Typed prices win. Without a chain the caller needs typed ones."""
    symbol = known_as(symbol)
    if spot is None and not symbol:
        raise CannotDo("enter a symbol, or the price now")
    chain = left = None
    if symbol and market == "IN":
        chain, left = _file(ctx, symbol, today, need_chain, old_file)
    notes = [f"The saved options of {left.day:%d %b %Y} were not used: "
             f"{saved.why_too_old(left, today)}."] if left else []  # fmt: skip
    if spot is not None:
        ctx.own("the price you entered")
        near = bool(chain and chain.spot and abs(float(spot) / chain.spot - 1) <= NEAR)
        if chain:
            said = "were used for prices you did not enter"
            if not near:
                said = "belong to another price and were not used. Enter the prices of today"
            notes.append(f"The saved options of {chain.day:%d %b %Y} {said}.")
        return Name(symbol or "Your share", float(spot), today, symbol in INDICES, chain, notes,
                    fits=near, left=left, today=today)  # fmt: skip
    if chain:
        notes.append(f"Options and futures are from the saved file of {chain.day:%d %b %Y}, at the "
                     "end of that day.")  # fmt: skip
    if chain and chain.spot:
        last, day = chain.spot, chain.day
    else:
        until = chain.day if chain else today
        try:
            bar = ctx.data.bars(symbol, until - timedelta(14), until, market=market,
                                adjusted=False).last  # fmt: skip
        except DataGap as gap:
            raise CannotDo(f"there is no recent price of {symbol}: {gap.reason}. Enter it",
                           "no_price") from gap  # fmt: skip
        last, day = bar.close, bar.day
    notes.append(f"The price of {symbol} is the close of {day:%d %b %Y}. Enter the price now for "
                 "a decision today.")  # fmt: skip
    name = Name(symbol, float(last), day, symbol in INDICES, chain, notes,
                (today - day).days > OLD, not chain or day == chain.day, left, today)  # fmt: skip
    if chain:
        name.take()
    return name


def _file(
    ctx: Context, symbol: str, today: date, needed: bool, yes: bool
) -> tuple[Chain | None, Chain | None]:
    """The newest saved file, in the first place if it may be used and else in the second."""
    try:
        chain = ctx.data.chain(symbol)
    except DataGap as gap:
        if needed:
            raise CannotDo(gap.reason, "no_chain") from gap
        return None, None
    why = saved.why_too_old(chain, today)
    if not why or yes:
        return chain, None
    if needed:
        raise CannotDo(f"the newest saved file of {symbol} is of {chain.day:%d %b %Y}: {why}. "
                       f"{NOW}, or {saved.YES}", "old_file")  # fmt: skip
    return None, chain


def lot_size(ctx: Context, name: Name, typed: int | None, expiry: date | None, today: date,
             market: str = "IN") -> int:  # fmt: skip
    if typed:
        return typed
    if market == "US":
        return US_LOT
    # Whoever said yes to an old file has it in name.chain; without a yes it is in name.left.
    if found := saved.lot(ctx, name.symbol, name.chain, expiry, today, yes=True):
        if found.file:
            name.take()
        name.notes += [found.note] if found.note else []
        return found.units
    said = f"the lot size of {name.symbol} is not known. Enter it, as your broker shows it"
    if name.left and (old := saved.lot(ctx, name.symbol, name.left, expiry, today, yes=True)):
        said = (f"the lot size of {name.symbol} is known only from the saved file of "
                f"{name.left.day:%d %b %Y}, {old.units} units, and "
                f"{saved.why_too_old(name.left, today)}. Lots change. Enter the lot that your "
                f"broker shows, or {saved.YES}")  # fmt: skip
        raise CannotDo(said, "old_lot")
    raise CannotDo(said, "no_lot")


def years_to(expiry: date, today: date) -> float:
    if expiry < today:
        raise CannotDo(f"{expiry:%d %b %Y} has passed. Enter a day that is still ahead")
    return (expiry - today).days / options.DAYS


def dividend_from(name: Name, expiry: date, years: float, rate: float) -> float | None:
    """The future of the same day says what the market counts for interest and dividends."""
    if years <= 0 or not name.chain or not name.chain.spot or not name.fits:
        return None
    if (held := name.contract("future", expiry)) is None:
        return None
    return rate - math.log(held.settle / name.chain.spot) / years


def past_volatility(ctx: Context, symbol: str, today: date, days: int, market: str) -> float:
    """From the daily changes of so many sessions, as a fraction a year."""
    bars = corrected(ctx.data.bars(symbol, today - timedelta(days * 2 + 20), market=market))
    changes = np.diff(np.log(bars.frame()["close"].to_numpy()))[-days:]
    if len(changes) < min(days, 20):
        raise DataGap("too_few", f"there are only {len(changes)} daily changes of {symbol}")
    return float(changes.std(ddof=1) * 252**0.5)


def implied(
    kind: str, price: float, market: Market, strike: float, years: float
) -> float | None:  # fmt: skip
    try:
        return options.implied_volatility(
            kind,
            price,
            market.spot,
            strike,
            years,
            market.rate,
            market.dividend,  # type: ignore[arg-type]
        )
    except (options.NoVolatility, ValueError):
        return None


def charges(
    ctx: Context, parts: list[Part], broker: Broker | None, market: str, today: date
) -> tuple[float | None, list[str]]:
    """Of opening all parts. A future counts with its whole value, an option with its premium."""
    names = {"share": "delivery", "future": "future", "call": "option", "put": "option"}
    total, notes = Decimal(0), []
    try:
        for part in parts:
            if not part.price or not part.units:
                continue
            held = tariff(ctx, market, names[part.kind], broker, None, None, today)  # type: ignore[arg-type]
            side = "buy" if part.units > 0 else "sell"
            total += held.bill(side, Decimal(str(part.price)), round(abs(part.units))).total
            notes += [n for n in held.notes if n not in notes]
    except (DataGap, CannotDo) as gap:
        return None, [f"Charges are left out: {gap.reason}."]
    return float(total), notes


def settlement(ctx: Context, name: Name, today: date, market: str) -> list[str]:
    """What happens at the end, in one or two sentences."""
    if market == "US":
        return ["US options on shares can be exercised on any day before the end; a sold option "
                "can bring you shares early, often just before a dividend."]  # fmt: skip
    if name.index:
        return ["Index options end in money: no shares change hands."]
    rule = ctx.data.rule("fo.share_settlement", today)
    sure = "" if rule.verified else " (not verified at the official page)"
    return [
        f"Options and futures on single shares end in delivery of the shares{sure}. One that is in "
        "the money at the end needs the whole sum or the shares, and brokers ask for more margin "
        "in the last days. 'Expiry-day risk' shows the sum."
    ]


def spot_line(spot: float, widest: float = 0.2, steps: int = 9) -> list[float]:
    return [round(spot * (1 + widest * (2 * n / (steps - 1) - 1)), 2) for n in range(steps)]


def percent(value: float, places: int = 1) -> float:
    return round(value * 100, places)


def no_limit(value: float | None) -> float | str:
    return "no limit" if value is None else round(value, 2)


def rupees(value: float) -> str:
    return show(round(value, 2), "INR")

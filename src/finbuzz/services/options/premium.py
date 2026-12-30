"""Futures against the price of the share, and the cost of moving to the next month."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import Field

from finbuzz.finance.spreads import Part
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    CHAIN_HELP,
    LOT,
    MARGIN,
    SERVICE,
    SPOT,
    charges,
    example_end,
    look_up,
    lot_size,
    percent,
    rupees,
    settlement,
)  # fmt: skip
from finbuzz.services.risk.cost import BROKER
from finbuzz.services.risk.rates import Broker, brokerage
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

THIN = 0.02


class Month(Given):
    expiry: date = Field(description="Its last day")
    price: Decimal = Field(gt=0, description="Its price now")


MONTHS = rows_of(Month, "expiry", "price")


class PremiumInput(Given):
    symbol: Symbol = Field(description="Share or index, such as NIFTY50")
    spot: Decimal | None = SPOT
    futures: MONTHS = lines(
        "Futures and their prices, one on each line, as: 2027-01-26, 24120. Empty: from the saved "
        f"file. {CHAIN_HELP}", 6
    )  # fmt: skip
    lots: int | None = Field(None, ge=1, le=10_000, description="Lots you hold, to see the cost "
                             "of moving them")  # fmt: skip
    short: bool = Field(False, description="Tick it if you sold them")
    lot: int | None = LOT
    broker: Broker | None = BROKER
    old_file: bool = OLD_FILE


@capability(
    id="options.futures", service=SERVICE, title="Futures premium and rollover",
    does="How far each future is from the price of the share, what that is a year, and what it "
    "costs to move to the next month", items=("N-28", "X-DIV-12"), private=True,
    example=lambda: {"symbol": "NIFTY50", "spot": 24000, "lots": 2, "lot": 65,
                     "futures": f"{example_end()}, 24120\n{example_end(1)}, 24260"},
)  # fmt: skip
def premium(ctx: Context, given: PremiumInput) -> Answer:
    today = local_day("IN")
    name = look_up(ctx, given.symbol, given.spot, today, need_chain=not given.futures,
                   old_file=given.old_file)  # fmt: skip
    months, day, open_ = _months(ctx, given, name, today)
    spot = name.spot
    rows, wrong = [], []
    for expiry, price in months:
        left = (expiry - day).days
        gap = price / spot - 1
        yearly = gap * 365 / left if left > 0 else None
        a_year = None if yearly is None else percent(yearly, 2)
        rows.append([expiry, round(price, 2), round(price - spot, 2), percent(gap, 2), a_year,
                     left, open_.get(expiry)])  # fmt: skip
        if abs(gap) > 0.1:
            wrong.append(expiry)
    if wrong:
        raise CannotDo(
            f"the future of {wrong[0]:%d %b %Y} is more than 10% from the price. Check the price: "
            "it may be from before a split, or of another day", "far_off",
        )  # fmt: skip
    first = rows[0]
    word = "above" if first[2] >= 0 else "below"
    roll, facts, notes = _roll(ctx, given, name, months, open_, today) if len(months) > 1 else (
        None, [], ["There is only one future, so the cost of moving on is not known."])  # fmt: skip
    return Answer(
        headline=f"The next future of {given.symbol} is {rupees(abs(first[2]))} {word} the price"
        + (f", like {show(abs(first[4]), '%')} a year." if first[4] is not None else ".")
        + name.first,
        facts=[
            Fact(label="Price of the share or index", value=round(spot, 2), unit="INR"),
            Fact(label="Next future against it", value=first[2], unit="INR",
                 how="future - price"),
            Fact(label="The same a year", value=first[4], unit="%",
                 how="(future / price - 1) x 365 / days left"),
            *facts,
        ],
        tables=[Table(title="Futures", columns=["Ends", "Price", "Against the price", "In percent",
                                                "A year", "Days left", "Open"],
                      units=["", "INR", "INR", "%", "%", "days", "units"], rows=rows)],
        charts=[Chart(title="Price by month", x=["Now", *(f"{r[0]:%d %b %Y}" for r in rows)],
                      unit="INR", series={"Price": [round(spot, 2), *(r[1] for r in rows)]})],
        notes=[
            "A future is usually above the price by about the interest until its end, less the "
            "dividends of that time. Below the price: a dividend is near, or many want to sell.",
            *notes, *name.notes, MARGIN, *settlement(ctx, name, today, "IN"),
        ],
        data={"rows": rows, "roll": roll}, status="stale" if name.old else "ok",
        reason_code="old_file" if name.old else "", as_of=day, market="IN",
    )  # fmt: skip


def _months(
    ctx: Context, given: PremiumInput, name, today: date
) -> tuple[list[tuple[date, float]], date, dict[date, float]]:
    if given.futures:
        ctx.own("the futures you entered")
        months = sorted((f.expiry, float(f.price)) for f in given.futures)
        if len({m[0] for m in months}) < len(months):
            raise CannotDo("two futures have the same last day")
        if months[0][0] < today:
            raise CannotDo(f"the future of {months[0][0]:%d %b %Y} has ended")
        return months, today, {}
    if not name.fits:
        raise CannotDo("the saved futures belong to another price. Enter the futures of today, or "
                       "leave the price empty", "other_day")  # fmt: skip
    chain = name.chain
    # A month that has ended since is not the next one, unless nothing else is in an old file.
    all_ = sorted((c for c in chain.contracts if c.kind == "future"), key=lambda c: c.expiry)
    held = [c for c in all_ if c.expiry >= today] or [c for c in all_ if c.expiry >= chain.day]
    if not held:
        raise CannotDo(f"the saved file holds no future of {given.symbol}", "no_future")
    return ([(c.expiry, c.settle) for c in held], chain.day,
            {c.expiry: c.open_interest for c in held})  # fmt: skip


def _roll(
    ctx: Context, given: PremiumInput, name, months: list[tuple[date, float]],
    open_: dict[date, float], today: date,
) -> tuple[dict, list[Fact], list[str]]:  # fmt: skip
    """Closing the near one and opening the next one."""
    (near, now), (later, then) = months[:2]
    apart, days = then - now, (later - near).days
    facts = [
        Fact(
            label="Next month less this month",
            value=round(apart, 2),
            unit="INR",
            how="price of the second future - price of the first",
        ),
        Fact(label="The same a year ", value=percent(apart / now * 365 / days, 2), unit="%"),
    ]
    whole = sum(open_.values())
    if whole:
        facts.append(Fact(label="Already in later months", unit="%",
                          value=percent(1 - open_[near] / whole),
                          how="open in all later futures / open in all"))  # fmt: skip
    if not given.lots:
        return {"apart": apart}, facts, []
    units = given.lots * lot_size(ctx, name, given.lot, near, today)
    sign = -1 if given.short else 1
    cost, said = charges(
        ctx, [Part("future", -sign * units, now), Part("future", sign * units, then)],
        given.broker, "IN", today,
    )  # fmt: skip
    pays = apart * units * sign
    facts += [
        Fact(
            label="Price difference for your lots",
            value=round(pays, 2),
            unit="INR",
            how="next month less this month x units; below zero is in your favour",
        ),
        Fact(
            label="Charges for moving them",
            value=None if cost is None else round(cost, 2),
            unit="INR",
            how="closing one and opening the other",
        ),
        brokerage(given.broker, "IN"),
    ]
    return {"apart": apart, "pays": pays, "charges": cost}, facts, [
        "The price difference is not lost at once: the later future comes back to the price of the "
        "share by its end. It is what holding on for that month costs.", *said]  # fmt: skip

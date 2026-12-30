"""The last days of an option: how fast it can turn, and which shares or sums it brings with it."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.options.common import (
    LOT,
    MARGIN,
    SERVICE,
    SPOT,
    example_week_end,
    look_up,
    lot_size,
    past_volatility,
    percent,
    rupees,
)  # fmt: skip
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

NEAR_DAYS = 7
MOVES = (-0.05, -0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.05)


class Open(Given):
    side: Literal["buy", "sell"] = Field(description="buy if you own it, sell if you sold it")
    kind: Literal["call", "put", "future"] = Field(description="What it is")
    strike: Decimal | None = Field(None, gt=0, description="Only for options")
    price: Decimal = Field(gt=0, description="Its price now, for one unit")
    lots: int = Field(1, ge=1, le=10_000, description="How many lots")


OPEN = rows_of(Open, "side", "kind", "strike", "price", "lots")


class ExpiryInput(Given):
    symbol: Symbol = Field(description="Share or index, such as NIFTY50 or INFY")
    expiry: date = Field(description="Last day of the contracts")
    positions: OPEN = lines(
        "What is open, one on each line: buy or sell, call, put or future, strike, price now, "
        "lots, as: sell, call, 24500, 12.5, 2", 20, needed=True,
    )  # fmt: skip
    spot: Decimal | None = SPOT
    lot: int | None = LOT
    shares: int = Field(0, ge=0, le=10**9, description="Shares of it you own")
    cash: Money | None = Field(None, description="Money you could pay on that day, in rupees")
    old_file: bool = OLD_FILE


@capability(
    id="options.expiry", service=SERVICE, title="Expiry-day risk",
    does="What a small move does to options near their end, and the shares or money that share "
    "options ask for when they end", items=("N-25", "X-DIV-12"), private=True,
    example=lambda: {"symbol": "NIFTY50", "spot": 24480, "expiry": example_week_end(),
                     "positions": "sell, call, 24500, 12.5, 2", "lot": 65},
)  # fmt: skip
def expiry_risk(ctx: Context, given: ExpiryInput) -> Answer:
    today = local_day("IN")
    left = (given.expiry - today).days
    if left < 0:
        raise CannotDo(f"these contracts ended on {given.expiry:%d %b %Y}")
    if any(p.kind != "future" and p.strike is None for p in given.positions):
        raise CannotDo("an option needs a strike")
    ctx.own("the contracts you entered")
    name = look_up(ctx, given.symbol, given.spot, today, old_file=given.old_file)
    size = lot_size(ctx, name, given.lot, given.expiry, today)
    spot = name.spot
    held = [(p, p.lots * size * (1 if p.side == "buy" else -1)) for p in given.positions]
    line = [(m, sum(u * (_end(p, spot * (1 + m)) - float(p.price)) for p, u in held))
            for m in MOVES]  # fmt: skip
    usual, about = _usual(ctx, given.symbol, today)
    worst = min(line, key=lambda x: x[1])
    best = max(line, key=lambda x: x[1])
    sold = [(p, u) for p, u in held if u < 0 and p.kind != "future"]
    shares = _shares(held, spot) if not name.index else None
    by_move = [] if name.index else [
        [percent(m), round(spot * (1 + m), 2), _shares(held, spot * (1 + m)),
         round(_money(held, spot * (1 + m)), 2)] for m in MOVES]  # fmt: skip
    needs, why, urgent = _needs(given, by_move)
    return Answer(
        headline=_headline(left, given, worst, best, sold) + urgent + name.first,
        facts=[
            Fact(label="Days to the end", value=left, unit="days"),
            Fact(label="Price of the share or index", value=round(spot, 2), unit="INR"),
            Fact(label="If the price ends where it is", unit="INR",
                 value=round(next(v for m, v in line if m == 0), 2),
                 how="worth at the end - worth now"),
            Fact(label="Worst within a move of 5%", value=round(worst[1], 2), unit="INR"),
            Fact(label="Best within a move of 5%", value=round(best[1], 2), unit="INR"),
            Fact(label="A usual day moves it by", value=None if usual is None else
                 percent(usual, 2), unit="%", how="spread of the last 60 daily changes"),
            *([Fact(label="Shares you must deliver", value=max(-shares, 0), unit="shares"),
               Fact(label="Shares you must take", value=max(shares, 0), unit="shares"),
               Fact(label="Money for the shares", unit="INR",
                    value=round(_money(held, spot), 2),
                    how="strikes and futures prices of all that end in the money; below zero "
                    "is money you get")] if shares is not None else []),
        ],
        tables=[
            Table(title="If it ends after this move", columns=["Move", "Price", "Against now"],
                  units=["%", "INR", "INR"],
                  rows=[[percent(m), round(spot * (1 + m), 2), round(v, 2)] for m, v in line]),
            Table(title="Shares and money, if it ends there",
                  columns=["Move", "Price", "Shares in or out", "Money you pay"],
                  units=["%", "INR", "shares", "INR"], rows=by_move),
            Table(title="One by one",
                  columns=["What", "Units", "In the money by", "Can still bring",
                           "A move of 1% against it costs"], units=["", "", "INR", "INR", "INR"],
                  rows=[_row(p, u, spot) for p, u in held]),
        ],
        charts=[Chart(title="Result by price at the end", unit="INR",
                      x=[round(spot * (1 + m), 2) for m in MOVES],
                      series={"Against now": [round(v, 2) for _, v in line]})],
        notes=_notes(ctx, given, left, sold, name.index, today, usual) + about + why + name.notes,
        data={"days": left, "worst": worst[1], "best": best[1], "shares": shares},
        status="partial" if needs else "stale" if name.old else "ok",
        reason_code=needs or ("old_prices" if name.old else ""), as_of=name.day, market="IN",
    )  # fmt: skip


def _end(p: Open, spot: float) -> float:
    if p.kind == "future":
        return spot
    return max((spot - float(p.strike)) * (1 if p.kind == "call" else -1), 0.0)


def _usual(ctx: Context, symbol: str, today: date) -> tuple[float | None, list[str]]:
    try:
        return past_volatility(ctx, symbol, today, 60, "IN") / 252**0.5, []
    except DataGap:
        return None, ["How much it usually moves in a day is not known here."]


def _shares(held: list[tuple[Open, int]], spot: float) -> int:
    """Above zero: shares come in. Contracts of one share and one end count against each other."""
    return sum(u if p.kind in ("future", "call") else -u for p, u in held
               if p.kind == "future" or _end(p, spot) > 0)  # fmt: skip


def _money(held: list[tuple[Open, int]], spot: float) -> float:
    total = 0.0
    for p, units in held:
        if p.kind == "future":
            total += units * spot
        elif _end(p, spot) > 0:
            total += units * float(p.strike) * (1 if p.kind == "call" else -1)
    return total


def _needs(given: ExpiryInput, by_move: list[list]) -> tuple[str, list[str], str]:
    """The code, the note and the words for the first line.

    Every move is looked at, because an option just out of the money can end in it.
    """
    if not by_move:
        return "", [], ""
    out = min(by_move, key=lambda r: r[2])
    dear = max(by_move, key=lambda r: r[3])
    if (lack := -out[2] - given.shares) > 0:
        return (
            "shares_missing",
            [
                f"If it ends at {rupees(out[1])} you must deliver {show(-out[2])} shares and own "
                f"{show(given.shares)}. The missing {show(lack)} would be bought in an auction, "
                "often at a much higher price. Close the contracts before the end."
            ],
            f" You may have to deliver {show(lack)} shares that you do not own.",
        )
    if dear[3] <= 0:
        return "", [], ""
    if given.cash is None:
        return "", [f"If it ends at {rupees(dear[1])} you must pay {rupees(dear[3])} for shares. "
                    "Enter the money you could pay, to see whether it is enough."], ""  # fmt: skip
    if float(given.cash) < dear[3]:
        return (
            "money_missing",
            [
                f"If it ends at {rupees(dear[1])} you must pay {rupees(dear[3])} for shares, and "
                f"you could pay {rupees(float(given.cash))}. Close the contracts before the end."
            ],
            f" You may have to pay {rupees(dear[3])} for shares, more than you have for it.",
        )
    return "", [], ""


def _headline(left: int, given: ExpiryInput, worst, best, sold) -> str:
    when = "end today" if left == 0 else f"end in {left} day{'s' if left > 1 else ''}"
    if sold and left <= 1:
        most = sum(float(p.price) * -u for p, u in sold)
        return (f"The contracts {when}. What you sold can bring at most {rupees(most)}; a move of "
                f"{show(abs(percent(worst[0])), '%')} would cost {rupees(abs(worst[1]))}."
                if worst[1] < 0 else f"The contracts {when}.")  # fmt: skip
    return (f"The contracts {when}. Within a move of 5% the result lies between "
            f"{rupees(worst[1])} and {rupees(best[1])}.")  # fmt: skip


def _row(p: Open, units: int, spot: float) -> list:
    inside, price = _end(p, spot), float(p.price)
    said = p.kind.capitalize() if p.kind == "future" else f"{p.kind.capitalize()} {show(p.strike)}"
    # A call you sold loses when the price rises, one you own when it falls.
    up = (p.kind != "put") == (units < 0)
    moved = _end(p, spot * (1.01 if up else 0.99))
    now = max(inside, 0.0) if p.kind != "future" else spot
    return [said, units, None if p.kind == "future" else round(inside, 2),
            round(price * -units, 2) if units < 0 and p.kind != "future" else None,
            round(max((moved - now) * -units, 0.0), 2)]  # fmt: skip


def _notes(
    ctx: Context, given: ExpiryInput, left: int, sold: list, index: bool, today: date,
    usual: float | None,
) -> list[str]:  # fmt: skip
    said = []
    if left <= NEAR_DAYS:
        said.append("Near the end an option close to the price turns from nothing to full worth "
                    "within minutes. A stop order may be filled far beyond its price.")  # fmt: skip
    if sold and left == 0:
        said.append("Sold on its last day, an option brings little and can cost many times that. "
                    "The price can still jump in the last half hour.")  # fmt: skip
    if index:
        said.append("Index options end in money, at the average price of the index over the last "
                    "half hour and not at its last price.")  # fmt: skip
    else:
        rule = ctx.data.rule("fo.share_settlement", today)
        sure = "" if rule.verified else " (not verified at the official page)"
        said.append(f"Contracts on single shares end in delivery of the shares{sure}.")
        said.append(
            "Missing here: the extra margin that the exchange asks for in the last four days "
            "before delivery. Your broker shows it, and may close your contract."
        )
    if any(p.side == "buy" and p.kind != "future" for p in given.positions):
        rate = ctx.data.rule("stt.option.exercise", today).value
        said.append(f"An option you own that ends in the money costs {rate}% transaction tax on "
                    "the amount in the money. It is not taken off above.")  # fmt: skip
    if sold or any(p.kind == "future" for p in given.positions):
        said.append(MARGIN)
    return said

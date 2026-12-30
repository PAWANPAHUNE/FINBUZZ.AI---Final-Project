"""Bonds you hold: their yield, how much a change of rates moves them, and when money comes back."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.finance import bonds as fixed
from finbuzz.finance.bonds import Bond
from finbuzz.services.income.paper import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

LARGE = 40
"""Percent of the money with one issuer that is not the government, from which it is said."""


class HeldBond(Given):
    name: str = Field(min_length=1, max_length=80, description="Its name, as: 7.18% GS 2033")
    face: Decimal = Field(gt=0, le=Decimal("1e12"), description="Face value you hold, in rupees")
    coupon: Decimal = Field(ge=0, le=30, description="Interest a year in percent of the face value")
    matures: date = Field(description="The day the money comes back")
    price: Decimal | None = Field(
        None, gt=0, le=500, description="Quoted price for 100 of face value, without the interest "
        "since the last coupon",
    )  # fmt: skip
    times: Literal[1, 2, 4, 12] = Field(2, description="Interest payments in a year")
    issuer: str = Field("", max_length=80, description="Who owes the money")
    government: bool = Field(False, description="yes: the central or a state government owes it")


BONDS = rows_of(HeldBond, "name", "face", "coupon", "matures", "price", "times")
BONDS_HELP = (
    "One bond on each line: name, face value, interest in percent, day it ends and, if you know "
    "it, today's price for 100, as: 7.18% GS 2033, 100000, 7.18, 2033-08-14, 101.50. More with "
    "its name, as: times: 1, issuer: REC, government: yes"
)


class LadderInput(Given):
    bonds: BONDS = lines(BONDS_HELP, 100, needed=True)


@capability(
    id="income.bond_ladder", service=SERVICE, title="Your bonds as a ladder",
    does="Yield of each bond, what one point more or less does to its price, and how much money "
    "comes back in which year", items=("X-AF-10",), private=True,
    example={"bonds": "7.18% GS 2033, 100000, 7.18, 2033-08-14, 101.50, government: yes\n"
                      "8.10% REC 2028, 50000, 8.10, 2028-03-20, 100.25, times: 1, issuer: REC"},
)  # fmt: skip
def ladder(ctx: Context, given: LadderInput) -> Answer:
    today = local_day("IN")
    ctx.own("the bonds you entered")
    over = [b.name for b in given.bonds if b.matures <= today]
    alive = [b for b in given.bonds if b.matures > today]
    if not alive:
        raise CannotDo("all of these bonds have ended")
    looked = [_look(b, today) for b in alive]
    rungs = fixed.ladder([(_bond(b), float(b.face)) for b in alive], today)
    known = [r for r in looked if r["yield"] is not None]
    worth = sum(r["worth"] for r in known)
    average = sum(r["worth"] * r["yield"] for r in known) / worth if worth else None
    fall = sum(r["worth"] * r["up"] for r in known) / worth if worth else None
    unpriced = [r["name"] for r in looked if r["yield"] is None]
    notes = _notes(given, alive, over, unpriced)
    return Answer(
        headline=(
            f"Your bonds yield {show(round(average, 2), '%')} a year on average if they are held "
            "to the end and everyone pays."
            + (f" {', '.join(unpriced)} {'have' if len(unpriced) > 1 else 'has'} no price and "
               "is not in it." if unpriced else "")
            if average is not None
            else "Without prices there is no yield. Here is when the money comes back."
        ) + (f" {', '.join(over)} ended before today and {'are' if len(over) > 1 else 'is'} left "
             "out." if over else ""),
        facts=[
            Fact(label="Face value", value=float(sum(b.face for b in alive)), unit="INR"),
            Fact(label="Worth now with interest", value=round(worth, 2) if worth else None,
                 unit="INR", how="(price + interest since the last coupon) x face value / 100"),
            Fact(label="Average yield", value=None if average is None else round(average, 2),
                 unit="%", how="weighted by what each bond is worth"),
            Fact(label="If rates rise by one point", value=None if fall is None else round(fall, 2),
                 unit="%", how="new price at a yield one point higher, against today's"),
        ],
        tables=[
            Table(title="By bond",
                  columns=["Bond", "Ends", "Yield", "Interest since the last coupon", "Worth now",
                           "Average wait", "One point more", "One point less"],
                  units=["", "", "%", "INR", "INR", "years", "%", "%"],
                  rows=[[r["name"], r["ends"], r["yield"], r["since"], r["worth"], r["wait"],
                         r["up"], r["down"]] for r in looked]),
            Table(title="Money back by year", columns=["Year", "Face value back", "Interest"],
                  units=["", "INR", "INR"], rows=[[r.year, r.money, r.interest] for r in rungs]),
        ],
        charts=[Chart(title="Money back by calendar year", kind="bar",
                      x=[str(r.year) for r in rungs], unit="INR",
                      series={"Face value": [r.money for r in rungs],
                              "Interest": [r.interest for r in rungs]})],
        notes=notes,
        data={"average_yield": average, "bonds": looked, "ended": over, "unpriced": unpriced},
        status="partial" if unpriced or over else "ok",
        reason_code="no_price" if unpriced else "ended" if over else "", as_of=today, market="IN",
    )  # fmt: skip


def _bond(b: HeldBond) -> Bond:
    return Bond(float(b.coupon) / 100, b.matures, b.times)


def _look(b: HeldBond, on: date) -> dict:
    bond, real = _bond(b), not b.government
    since = fixed.accrued(bond, on, actual=real)
    made = {"name": b.name, "ends": b.matures, "since": round(since * float(b.face) / 100, 2),
            "yield": None, "worth": None, "wait": None, "up": None, "down": None}  # fmt: skip
    if b.price is None:
        return made
    try:
        yearly = fixed.yield_to_maturity(bond, on, float(b.price), actual=real)
    except ValueError as error:
        raise CannotDo(f"{b.name}: {error}. Check its price and its interest") from error
    full = fixed.full_price(bond, on, yearly, actual=real)
    moved = {
        name: round((fixed.full_price(bond, on, yearly + step, actual=real) / full - 1) * 100, 2)
        for name, step in (("up", 0.01), ("down", -0.01))
    }
    return made | moved | {
        "yield": round(yearly * 100, 2), "worth": round(full * float(b.face) / 100, 2),
        "wait": round(fixed.moves(bond, on, yearly, actual=real).macaulay, 2),
    }  # fmt: skip


def _notes(
    given: LadderInput, alive: list[HeldBond], over: list[str], unpriced: list[str]
) -> list[str]:
    said = [
        "The yield is before tax, compounded at every coupon, and only true if you keep the bond "
        "to its end and the issuer pays.",
        "Bonds marked as government count 30 days in each month, the others real days.",
    ]
    if over:
        said.append(f"Already ended and left out: {', '.join(over)}.")
    if unpriced:
        said.append(f"No yield without a price: {', '.join(unpriced)}.")
    total = sum(b.face for b in alive)
    sums: dict[str, Decimal] = {}
    for b in (x for x in alive if not x.government):
        who = b.issuer or "an issuer you did not name"
        sums[who] = sums.get(who, Decimal(0)) + b.face
    said += [
        f"{who} owes you {show(float(round(owed / total * 100, 1)), '%')} of this money. If it "
        "cannot pay, that part is at risk." for who, owed in sums.items()
        if owed / total * 100 >= LARGE
    ]  # fmt: skip
    if len(alive) > 1:
        years = {b.matures.year for b in alive}
        if len(years) == 1:
            said.append("All of it comes back in one year, so all of it meets the rates of then.")
    return said

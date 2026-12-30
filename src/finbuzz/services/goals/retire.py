"""Until when the money lasts after work, and what is missing, with other goals on the way."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from pydantic import Field

from finbuzz.finance import goals
from finbuzz.services.goals.common import (
    ASSUMED,
    CLOSE,
    GROWS,
    GROWS_HELP,
    LIKE_HELP,
    PRICES,
    SERVICE,
    SWINGS_HELP,
    THE_SUM_YOU_PAY,
    money,
    of_hundred,
    swing,
)  # fmt: skip
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.words import show

LATER_GROWS, LATER_SWINGS = 7, 6
OLDEST = 105


class Need(Given):
    name: str = Field(min_length=1, max_length=60, description="Its name, as: House")
    cost: Money = Field(gt=0, description="What it costs today, in rupees")
    age: int = Field(ge=18, le=OLDEST, description="Your age when you need it")


NEEDS = rows_of(Need, "name", "cost", "age")


class RetireInput(Given):
    age: int = Field(ge=18, le=90, description="Your age now")
    stop_at: int = Field(ge=19, le=90, description="The age at which you stop working")
    live_to: int = Field(ge=40, le=OLDEST, description="The money should last until this age")
    spending: Money = Field(
        gt=0, description="What you will spend each month after work, in today's rupees"
    )
    other_income: Money = Field(
        Decimal(0), description="Pension or rent each month after work that rises with prices, in "
        "today's rupees"
    )  # fmt: skip
    fixed_income: Money = Field(
        Decimal(0), description="Pension each month after work that never rises, in rupees"
    )
    saved: Money = Field(
        description="What is already put aside for it, in rupees. Write 0 for none"
    )
    can_pay: Money | None = Field(None, description="What you put in each month until then")
    step_up: Percent = Field(
        Decimal(0), description="By how much you raise that each year, in percent"
    )
    needs: NEEDS = lines(
        "Large sums you need on the way or later, one on each line: name, cost today, your age "
        "then, as: House, 60,00,000, 42", 20
    )  # fmt: skip
    sure: Decimal = Field(
        Decimal(80), ge=50, le=99, description="In how many of 100 futures it should last"
    )
    prices_rise: Decimal = Field(
        Decimal(PRICES), ge=-5, le=30, description="Rise of prices a year you assume, in percent"
    )
    grows: Decimal = Field(Decimal(GROWS), ge=-20, le=30, description=f"Until then: {GROWS_HELP}")
    swings: Decimal | None = Field(None, ge=0, le=80, description=SWINGS_HELP)
    like: str = Field("", max_length=40, description=LIKE_HELP)
    grows_after: Decimal = Field(
        Decimal(LATER_GROWS), ge=-20, le=30, description="Growth a year after you stop working"
    )
    swings_after: Decimal = Field(
        Decimal(LATER_SWINGS), ge=0, le=80, description="Swing a year after you stop working"
    )


@dataclass(frozen=True)
class Life:
    paths: np.ndarray
    pays: np.ndarray
    takes: np.ndarray
    each: np.ndarray
    working: int


@capability(
    id="goals.retire", service=SERVICE, title="Retirement plan",
    does="In how many of 100 futures your money lasts, what you must put in each month, and the "
    "earliest age that works, with a house or education on the way", items=("X-AF-15", "N-46"),
    private=True, slow=True,
    example={"age": 34, "stop_at": 55, "live_to": 90, "spending": 60000, "saved": 1500000,
             "can_pay": 70000, "step_up": 6, "needs": "House, 4000000, 40"}, remade=THE_SUM_YOU_PAY,
)  # fmt: skip
def retire(ctx: Context, given: RetireInput) -> Answer:
    ctx.own("the plan you entered")
    if not given.age < given.stop_at < given.live_to:
        raise CannotDo("the ages must rise: now, the end of work, and until when it should last")
    if wrong := [n.name for n in given.needs if not given.age < n.age <= given.live_to]:
        raise CannotDo(f"{wrong[0]} must come after your age now and before {given.live_to}")
    wide, about = swing(ctx, given.swings, given.like)
    sure = float(given.sure) / 100
    life = _live(given, wide, given.stop_at)
    needs = goals.for_share(life.each, sure)
    pay = None if given.can_pay is None else float(given.can_pay)
    share = None if pay is None else goals.share_of(life.each, pay)
    ctx.progress("Trying other ages")
    # What is needed is shown in whole rupees. Who pays just that, pays enough.
    enough = pay is not None and pay + CLOSE >= needs
    ages = [] if pay is None else _ages(given, wide, pay, sure, enough)
    pot = _pot(life, given, needs)
    works = share is None or share >= sure or enough
    return Answer(
        headline=_headline(given, needs, pay, share, ages, works),
        facts=[
            Fact(label="Lasts in", value=None if share is None else of_hundred(share),
                 unit="of 100 futures", how="with what you put in now"),
            Fact(label="Needed each month until you stop", unit="INR",
                 value=money(needs) if np.isfinite(needs) else None,
                 how="so that it lasts in the part of the futures you asked for"),
            Fact(label="In hand on the first day without work", unit="INR",
                 value=None if pot is None else money(pot),
                 how="middle future, if you pay what is needed"),
            Fact(label="The same in today's money", unit="INR",
                 value=None if pot is None else money(pot / _prices(given, life.working))),
            Fact(label="Spending in the first month without work", unit="INR",
                 value=money(float(given.spending) * _prices(given, life.working))),
            Fact(label="Growth a year assumed until then", value=float(given.grows), unit="%"),
            Fact(label="Growth a year assumed after it", value=float(given.grows_after), unit="%"),
            Fact(label="Rise of prices assumed", value=float(given.prices_rise), unit="%"),
        ],
        tables=[
            Table(title="If you stopped at another age, paying the same",
                  columns=["Age", "Lasts in", "Is that enough?"], units=["", "of 100", ""],
                  rows=[[a, of_hundred(s),
                         "yes" if s >= sure or (enough and a == given.stop_at) else "no"]
                        for a, s in ages]),
            Table(title="Until what age it lasts", columns=["Futures", "Age"], units=["", ""],
                  rows=[] if pay is None else _until(life, given, pay)),
        ],
        charts=[] if pay is None else [_chart(life, given, pay)],
        notes=[
            "These are tried-out futures and no forecast. Nothing here is certain.", about, ASSUMED,
            f"After work Finbuzz starts with {LATER_GROWS}% growth and {LATER_SWINGS}% swing: less "
            "in shares.",
            "Costs of illness, a longer life and new taxes are not in it. EPF and PPF belong into "
            "what is saved; a pension from EPF or NPS into the income after work.",
        ],
        data={"needed": needs if np.isfinite(needs) else None, "share": share,
              "ages": {str(a): s for a, s in ages}},
        status="ok" if works else "partial", reason_code="" if works else "goal_not_reached",
        market="IN",
    )  # fmt: skip


def _prices(given: RetireInput, months: int) -> float:
    return (1 + float(given.prices_rise) / 100) ** (months / 12)


def _live(given: RetireInput, wide: float, stop_at: int) -> Life:
    working, after = (stop_at - given.age) * 12, (given.live_to - stop_at) * 12
    paths = goals.growth([
        (working, float(given.grows) / 100, wide),
        (after, float(given.grows_after) / 100, float(given.swings_after) / 100),
    ])  # fmt: skip
    pays = np.concatenate([goals.raised(working, float(given.step_up) / 100), np.zeros(after)])
    takes = _takes(given, working, after)
    return Life(paths, pays, takes, goals.enough(paths, pays, takes, float(given.saved)), working)


def _takes(given: RetireInput, working: int, after: int) -> np.ndarray:
    """At the end of each month. The first spending falls on the last day of work."""
    takes = np.zeros(working + after)
    for n in range(after):
        rise = _prices(given, working + n)
        gap = float(given.spending - given.other_income) * rise - float(given.fixed_income)
        takes[working - 1 + n] += max(gap, 0.0)
    for need in given.needs:
        at = (need.age - given.age) * 12
        takes[at - 1] += float(need.cost) * _prices(given, at)
    return takes


def _ages(
    given: RetireInput, wide: float, pay: float, sure: float, enough: bool
) -> list[tuple[int, float]]:
    """The wanted age, some around it, and the first one that works."""
    found = {}
    for age in range(given.age + 1, min(given.live_to, 76)):
        near = abs(age - given.stop_at) <= 2
        if near or (
            age > given.stop_at and not enough and not any(s >= sure for s in found.values())
        ):
            found[age] = goals.share_of(_live(given, wide, age).each, pay)
    works = next((a for a, s in found.items() if s >= sure and a > given.stop_at), None)
    return [(a, s) for a, s in found.items() if abs(a - given.stop_at) <= 2 or a == works]


def _headline(
    given: RetireInput, needs: float, pay: float | None, share: float | None,
    ages: list[tuple[int, float]], works: bool,
) -> str:  # fmt: skip
    sure = int(given.sure)
    if not np.isfinite(needs):
        asked = "No monthly payment is enough: a large sum is needed before you can save for it"
    else:
        asked = f"{show(money(needs), 'INR')} a month would last in {sure} of 100 futures"
    if share is None or pay is None:
        return asked + "."
    if works:
        return (f"Stopping at {given.stop_at} works in {of_hundred(share)} of 100 futures with "
                f"{show(pay, 'INR')} a month.")  # fmt: skip
    first = next((a for a, s in ages if s >= sure / 100 and a > given.stop_at), None)
    later = f" The first age that works is {first}." if first else (
        " No age up to 75 works with this payment.")  # fmt: skip
    said = "in none of the futures" if share == 0 else f"in only {of_hundred(share)} of 100 futures"
    return f"Stopping at {given.stop_at} works {said}. {asked}.{later}"


def _walk(life: Life, given: RetireInput, pay: float) -> np.ndarray:
    """The money at the end of each month in each future, never below zero."""
    pot = np.full(len(life.paths), float(given.saved))
    line = np.empty_like(life.paths)
    for month in range(life.paths.shape[1]):
        pot = (pot + pay * life.pays[month]) * life.paths[:, month] - life.takes[month]
        # A plan that ran out once has failed, also when money comes later.
        pot = np.maximum(pot, 0)
        line[:, month] = pot
    return line


def _pot(life: Life, given: RetireInput, pay: float) -> float | None:
    """Before the first spending is taken out."""
    if not np.isfinite(pay):
        return None
    at = life.working - 1
    first = float(np.median(_walk(life, given, pay)[:, at]))
    return first + float(life.takes[at])


def _until(life: Life, given: RetireInput, pay: float) -> list[list]:
    """The age at which the money is gone. A future that lasts counts with the last age."""
    pot = np.full(len(life.paths), float(given.saved))
    gone = np.full(len(life.paths), np.inf)
    for month in range(life.paths.shape[1]):
        pot = (pot + pay * life.pays[month]) * life.paths[:, month] - life.takes[month]
        gone = np.where((pot < -1e-6) & np.isinf(gone), given.age + (month + 1) / 12, gone)
    ordered = np.sort(gone)
    rows = []
    for said, part in (("In the worst ten of 100", 0.10), ("In half of them", 0.50)):
        at = float(ordered[int(part * len(ordered)) - 1])
        rows.append([said, f"{given.live_to} or longer" if np.isinf(at) else int(at)])
    return rows


def _chart(life: Life, given: RetireInput, pay: float) -> Chart:
    line = _walk(life, given, pay)[:, 11::12]
    prices = np.array([_prices(given, 12 * (n + 1)) for n in range(line.shape[1])])
    real = line / prices
    return Chart(
        title="Your money by age, in today's rupees",
        x=[given.age + n + 1 for n in range(line.shape[1])], unit="INR",
        series={said: [money(v) for v in np.percentile(real, at, axis=0)]
                for said, at in (("One of ten is below", 10), ("Half is below", 50),
                                 ("One of ten is above", 90))},
    )  # fmt: skip

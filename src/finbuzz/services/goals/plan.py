"""What to put in each month for a goal, with a range of outcomes and no promise."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

import numpy as np
from pydantic import Field

from finbuzz.finance import goals
from finbuzz.finance.goals import Taken, Want, Worth
from finbuzz.services.goals.common import (
    ASSUMED,
    CLOSE,
    GROWS,
    GROWS_HELP,
    LIKE_HELP,
    PRICES,
    SERVICE,
    SWINGS_HELP,
    THE_WHOLE_SUM,
    money,
    of_hundred,
    swing,
)  # fmt: skip
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.words import show

MOST_YEARS = 45
SOON = 3
FEW = 0.05
TOGETHER = "all goals in one and the same future, with your sum"


class Goal(Given):
    name: str = Field(min_length=1, max_length=60, description="Its name, as: House")
    cost: Money = Field(gt=0, description="What it costs today, in rupees")
    years: Decimal = Field(gt=0, le=MOST_YEARS, description="In how many years you need it")
    saved: Money = Field(Decimal(0), description="Already put aside for it, in rupees")
    prices: Decimal | None = Field(
        None, ge=-10, le=30, description="Its own rise of price a year in percent"
    )


GOALS = rows_of(Goal, "name", "cost", "years", "saved", "prices")


class PlanInput(Given):
    goals: GOALS = lines(
        "Your goals, the most important first, one on each line: name, cost today, years, already "
        "saved, as: House deposit, 25,00,000, 6, 4,00,000. A fifth value is its own rise of price "
        "a year, such as 10 for education", 12, needed=True,
    )  # fmt: skip
    can_pay: Money | None = Field(
        None, description="What you can put in each month for all of them, in rupees"
    )
    step_up: Percent = Field(
        Decimal(0), description="By how much you raise the payment each year, in percent"
    )
    sure: Decimal = Field(
        Decimal(80), ge=50, le=99, description="In how many of 100 futures it should be enough"
    )
    prices_rise: Decimal = Field(
        Decimal(PRICES), ge=-5, le=30, description="Rise of prices a year you assume, in percent"
    )
    grows: Decimal = Field(Decimal(GROWS), ge=-20, le=30, description=GROWS_HELP)
    swings: Decimal | None = Field(None, ge=0, le=80, description=SWINGS_HELP)
    like: str = Field("", max_length=40, description=LIKE_HELP)


@dataclass(frozen=True)
class Plan:
    """All goals in the same futures."""

    goals: list[Goal]
    wants: list[Want]
    worth: Worth
    shape: np.ndarray
    sure: float

    def alone(self, want: Want) -> float:
        return goals.for_share(goals.part_of(self.worth, want, self.shape), self.sure)

    def least(self, wants: list[Want]) -> float:
        return goals.least_for_all(self.worth, wants, self.shape, self.sure)


@capability(
    id="goals.plan", service=SERVICE, title="Goal planner",
    does="The monthly amount for a house, education or any other goal, in how many of 100 futures "
    "it is enough, and what else would do if it is not", items=("N-46",), private=True,
    example={"goals": "House deposit, 2500000, 6, 400000\nEducation, 2000000, 14, 0, 9",
             "can_pay": 40000, "step_up": 5}, remade=THE_WHOLE_SUM,
)  # fmt: skip
def plan(ctx: Context, given: PlanInput) -> Answer:
    ctx.own("the goals you entered")
    names = [g.name.lower() for g in given.goals]
    if len(set(names)) < len(names):
        raise CannotDo("two goals have the same name")
    wide, about = swing(ctx, given.swings, given.like)
    plan = _plan(given, wide)
    alone = [plan.alone(w) for w in plan.wants]
    whole = plan.least(plan.wants)
    pay = None if given.can_pay is None else float(given.can_pay)
    enough = pay is None or whole <= pay + CLOSE
    taken = None if pay is None else _taken(plan, pay)
    all_met = goals.together(_taken(plan, whole))
    return Answer(
        headline=_headline(plan, taken, whole, pay, all_met),
        facts=[
            Fact(label="Needed each month for all goals", value=money(whole), unit="INR",
                 how="enough in the part of the futures you asked for, first payment today"),
            *([Fact(label="All goals met in one and the same future", value=of_hundred(all_met),
                    unit="of 100 futures", how="with that sum")] if len(plan.goals) > 1 else []),
            Fact(label="You can put in", value=pay, unit="INR"),
            *([] if taken is None else [Fact(
                label="Reached with what you put in", value=of_hundred(goals.together(taken)),
                unit="of 100 futures", how=TOGETHER if len(taken) > 1 else "with your sum")]),
            Fact(label="Futures tried", value=goals.FUTURES),
            Fact(label="Growth a year assumed", value=float(given.grows), unit="%"),
            Fact(label="Swing a year assumed", value=round(wide * 100, 1), unit="%"),
            Fact(label="Rise of prices assumed", value=float(given.prices_rise), unit="%"),
        ],
        tables=[
            Table(title="Your goals",
                  columns=["Goal", "Years", "Cost then", "Needed each month for it alone",
                           "Without any swing", "Saved is enough alone"],
                  units=["", "", "INR", "INR", "INR", "of 100"],
                  rows=[[g.name, float(g.years), money(w.target), money(needs),
                         money(_steady(w, given)),
                         of_hundred(goals.share_of(goals.part_of(plan.worth, w, plan.shape), 0))]
                        for g, w, needs in zip(plan.goals, plan.wants, alone, strict=True)]),
            *([] if taken is None else _shared(plan, taken, given)),
            _range(plan, _ends(plan, plan.wants[0], plan.shape * alone[0]),
                   "The first goal, if you pay what it needs alone"),
            *([] if taken is None else [
                _range(plan, goals.one_pot(plan.worth, plan.wants, plan.shape * pay)[1][0],
                       "The first goal, with what it gets of your money")]),
        ],
        charts=[_need_by_year(plan, whole)],
        notes=[
            "These are tried-out futures and no forecast. Real falls can be deeper and last longer "
            "than in them.", about, ASSUMED,
            *([f"Money you need within {SOON} years is hurt most by a fall just before. Look at it "
               "with a small swing, as of a deposit."]
              if any(g.years <= SOON for g in plan.goals) and wide > FEW else []),
            *(["All you put in stays invested. What one goal does not use is there for the next, "
               "so all goals together need less than the sum of each alone.",
               "Each goal by itself is reached in the part of the futures you asked for. All of "
               "them in one and the same future can be rarer. Ask for more futures to be surer."]
              if len(plan.goals) > 1 else []),
        ],
        data={"needed": whole, "sure": round(plan.sure * 100), "goals": {g.name: {
            "needed": alone[n], "target": plan.wants[n].target,
            "enough_of_hundred": None if taken is None else of_hundred(taken[n].reached)}
            for n, g in enumerate(plan.goals)}},
        status="ok" if enough else "partial", reason_code="" if enough else "goal_not_reached",
        market="IN",
    )  # fmt: skip


def _want(g: Goal, given: PlanInput) -> Want:
    months = max(round(float(g.years) * 12), 1)
    rise = float(given.prices_rise if g.prices is None else g.prices) / 100
    return Want(months, float(g.cost) * (1 + rise) ** (months / 12), float(g.saved))


def _plan(given: PlanInput, wide: float) -> Plan:
    longest = MOST_YEARS * 12
    paths = goals.growth([(longest, float(given.grows) / 100, wide)])
    shape = goals.raised(longest, float(given.step_up) / 100)
    wants = [_want(g, given) for g in given.goals]
    return Plan(given.goals, wants, goals.worth_of(paths), shape, float(given.sure) / 100)


def _taken(plan: Plan, pay: float) -> list[Taken]:
    """What goes to each goal now, and in how many futures it is reached. As many of the most
    important goals as the money is enough for are set aside for first, the nearest of them first.
    Whether a goal is reached counts all that is put in: what one does not use stays invested."""
    count, slack, back = len(plan.wants), CLOSE / pay if pay else 0.0, {}
    for sure_of in range(count, 0, -1):
        first = sorted(range(sure_of), key=lambda n: plan.wants[n].months)
        order = [*first, *range(sure_of, count)]
        found = goals.one_after_another(plan.worth, [plan.wants[n] for n in order],
                                        plan.shape * pay, plan.sure, slack)  # fmt: skip
        back = dict(zip(order, found, strict=True))
        if all(back[n].fits for n in first):
            break
    met = goals.met_from_one_pot(plan.worth, plan.wants, plan.shape * (pay + CLOSE))
    return [replace(back[n], met=met[n], fits=bool(met[n].mean() >= plan.sure - 1e-9))
            for n in range(count)]  # fmt: skip


def _steady(want: Want, given: PlanInput) -> float:
    paths = goals.growth([(want.months, float(given.grows) / 100, 0.0)], count=2)
    pays = goals.raised(want.months, float(given.step_up) / 100)
    return float(goals.part_of(goals.worth_of(paths), want, pays)[0])


def _headline(
    plan: Plan, taken: list[Taken] | None, whole: float, pay: float | None, all_met: float
) -> str:  # fmt: skip
    several = len(plan.goals) > 1
    said = (f"{show(money(whole), 'INR')} a month would be enough{' for each goal' * several} in "
            f"{round(plan.sure * 100)} of 100 futures")  # fmt: skip
    if several:
        said += f", and for all of them at once in {of_hundred(all_met)}"
    if pay is None or taken is None:
        return said + "."
    if whole <= pay + CLOSE:
        return f"{said}. You can put in {show(pay, 'INR')}."
    if len(taken) > 1:
        return (f"{show(pay, 'INR')} a month reaches {sum(t.fits for t in taken)} of your "
                f"{len(taken)} goals. {said}.")  # fmt: skip
    name, share = plan.goals[0].name, taken[0].reached
    if share == 0:
        return (f"{name} cannot be reached with {show(pay, 'INR')} a month: it was "
                f"enough in none of {goals.FUTURES} futures. {said}.")  # fmt: skip
    return (f"With {show(pay, 'INR')} a month {name} is reached in {of_hundred(share)} of 100 "
            f"futures. {said}.")  # fmt: skip


def _shared(plan: Plan, taken: list[Taken], given: PlanInput) -> list[Table]:
    """Your money goes to the first goal, what is left to the second, and so on."""
    rows, others = [], []
    for n, (g, want, t) in enumerate(zip(plan.goals, plan.wants, taken, strict=True)):
        rows.append([g.name, money(t.got[0]), money(t.got[want.months - 1]),
                     of_hundred(t.reached), "enough" if t.fits else "not enough"])  # fmt: skip
        if not t.fits:
            pay, less = plan.least(plan.wants[: n + 1]), _smaller(plan, want, g, t)
            others.append([g.name, money(pay), _later(plan, g, t, given), money(less)])
    return [
        Table(title="Your money, in the order of your goals",
              columns=["Goal", "Gets each month now", "Gets each month at its end", "Reached in",
                       "Is that enough?"],
              units=["", "INR", "INR", "of 100", ""], rows=rows),
        *([Table(title="What would do instead",
                 columns=["Goal", "Pay this each month for it and all above it",
                          "Or wait so many years", "Or aim for this much in today's money"],
                 units=["", "INR", "", "INR"], rows=others)] if others else []),
    ]  # fmt: skip


def _later(plan: Plan, g: Goal, t: Taken, given: PlanInput) -> object:
    """The first whole year in which the money is enough. Its price goes on rising."""
    # Every year is tried: with a fast rise of its price a goal can move away again.
    for years in range(int(g.years) + 1, MOST_YEARS + 1):
        moved = _want(g.model_copy(update={"years": Decimal(years)}), given)
        if goals.for_share(goals.part_of(plan.worth, moved, t.had), plan.sure) <= 1 + 1e-9:
            return years
    return f"never within {MOST_YEARS} years"


def _ends(plan: Plan, want: Want, pays: np.ndarray) -> np.ndarray:
    n = want.months
    return (want.saved + plan.worth.paid[:, :n] @ pays[:n]) * plan.worth.grown[:, n - 1]


def _smaller(plan: Plan, want: Want, g: Goal, t: Taken) -> float:
    """In today's money, reached with the same certainty."""
    ends = np.sort(_ends(plan, want, t.had))
    reached = float(ends[len(ends) - int(np.ceil(plan.sure * len(ends) - 1e-9))])
    return reached / (want.target / float(g.cost))


def _range(plan: Plan, ends: np.ndarray, title: str) -> Table:
    """`ends`: the money there is for the first goal when it is due, one for each future."""
    parts = {"One of ten ended below": 10, "Half ended below": 50, "One of ten ended above": 90}
    rows = [[said, money(np.percentile(ends, at))] for said, at in parts.items()]
    return Table(title=title,
                 columns=["Futures", "Sum"], units=["", "INR"],
                 rows=[*rows, ["It costs then", money(plan.wants[0].target)]])  # fmt: skip


def _need_by_year(plan: Plan, whole: float) -> Chart:
    longest = max(w.months for w in plan.wants)
    years = range(0, (longest - 1) // 12 + 1)
    return Chart(
        title="Needed each month, by year", kind="area", x=[y + 1 for y in years], unit="INR",
        series={"Needed": [money(whole * plan.shape[y * 12]) for y in years]},
    )  # fmt: skip

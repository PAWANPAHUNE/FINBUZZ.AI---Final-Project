"""What you own less what you owe, and how much of it you could use tomorrow."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.services.goals.common import SERVICE, two
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

KINDS = {
    "cash": ("Cash and accounts", "now"), "deposit": ("Deposits", "days"),
    "shares": ("Shares", "days"), "fund": ("Funds and ETFs", "days"),
    "bond": ("Bonds", "days"), "gold": ("Gold", "days"),
    "retirement": ("PPF, EPF and NPS", "locked"), "insurance": ("Insurance with a value", "locked"),
    "property": ("Land and houses", "slow"), "business": ("Own business", "slow"),
    "vehicle": ("Vehicles", "slow"), "other": ("Other", "slow"),
}  # fmt: skip
Kind = Literal[
    "cash", "deposit", "shares", "fund", "bond", "gold", "retirement", "insurance", "property",
    "business", "vehicle", "other",
]  # fmt: skip
SPEED = {"now": "At once", "days": "Within days", "slow": "Only by a sale that takes months",
         "locked": "Locked until its end"}  # fmt: skip
BIG = 50


class Own(Given):
    name: str = Field(min_length=1, max_length=80, description="Its name, as: Savings account")
    kind: Kind = Field(description=", ".join(KINDS))
    worth: Money = Field(description="What you would get for it today, in rupees")


class Owe(Given):
    name: str = Field(min_length=1, max_length=80, description="Its name, as: Home loan")
    left: Money = Field(gt=0, description="What is still to be paid back, in rupees")
    rate: Decimal | None = Field(None, ge=0, le=60, description="Interest a year in percent")
    monthly: Money | None = Field(None, description="What you pay each month")


OWNED, OWED = rows_of(Own, "name", "kind", "worth"), rows_of(Owe, "name", "left", "rate", "monthly")


class WorthInput(Given):
    own: OWNED = lines(
        f"What you own, one on each line: name, kind, worth today, as: Savings, cash, 1,50,000. "
        f"Kinds: {', '.join(KINDS)}", 200, needed=True,
    )  # fmt: skip
    owe: OWED = lines(
        "What you owe, one on each line: name, still to pay, interest a year, monthly payment, as: "
        "Home loan, 32,00,000, 8.5, 41000", 50
    )  # fmt: skip
    spending: Money | None = Field(None, gt=0, description="What you spend each month")


@capability(
    id="goals.net_worth", service=SERVICE, title="Net worth",
    does="What you own less what you owe, how much of it is at hand, and what the loans cost",
    items=("N-47", "X-AF-15"), private=True,
    example={"own": "Savings, cash, 150000\nIndex fund, fund, 800000\nEPF, retirement, 900000\n"
             "Flat, property, 6500000", "owe": "Home loan, 3200000, 8.5, 41000", "spending": 60000},
)  # fmt: skip
def net_worth(ctx: Context, given: WorthInput) -> Answer:
    ctx.own("what you own and owe, as you entered it")
    own, owe = sum(o.worth for o in given.own), sum((o.left for o in given.owe), Decimal(0))
    if not own and not owe:
        raise CannotDo("nothing of it is worth anything")
    kinds: dict[str, Decimal] = {}
    speeds: dict[str, Decimal] = dict.fromkeys(SPEED, Decimal(0))
    for o in given.own:
        kinds[o.kind] = kinds.get(o.kind, Decimal(0)) + o.worth
        speeds[KINDS[o.kind][1]] += o.worth
    at_hand = speeds["now"] + speeds["days"]
    monthly = sum((o.monthly or Decimal(0) for o in given.owe), Decimal(0))
    known = [o for o in given.owe if o.rate is not None]
    interest = sum((o.left * o.rate / 100 for o in known), Decimal(0))
    net = own - owe
    return Answer(
        headline=f"You own {show(two(own), 'INR')} and owe {show(two(owe), 'INR')}: "
        f"{show(two(net), 'INR')} is yours."
        + ("" if net >= 0 else " You owe more than you own.")
        + (f" The interest of {', '.join(o.name for o in given.owe if o.rate is None)} is not "
           "known and not counted." if len(known) < len(given.owe) else ""),
        facts=[
            Fact(label="Net worth", value=two(net), unit="INR", how="all you own - all you owe"),
            Fact(label="Own", value=two(own), unit="INR"),
            Fact(label="Owe", value=two(owe), unit="INR"),
            Fact(label="At hand within days", value=two(at_hand), unit="INR",
                 how="cash, deposits, shares, funds, bonds and gold"),
            Fact(label="Owed for each 100 owned", value=two(owe / own * 100) if own else None,
                 unit="INR"),
            *([Fact(label="Months of spending in cash and deposits",
                    value=two((kinds.get("cash", Decimal(0)) + kinds.get("deposit", Decimal(0)))
                              / given.spending), unit="months")] if given.spending else []),
            *([Fact(label="Loan payments a month", value=two(monthly), unit="INR"),
               Fact(label="Interest on the loans a year", value=two(interest), unit="INR",
                    how="what is left x rate, for the loans whose rate you entered")]
              if given.owe else []),
        ],
        tables=[
            Table(title="What you own, by kind", columns=["Kind", "Worth", "Part", "At hand"],
                  units=["", "INR", "%", ""],
                  rows=[[KINDS[k][0], two(v), two(v / own * 100) if own else None,
                         SPEED[KINDS[k][1]]]
                        for k, v in sorted(kinds.items(), key=lambda x: -x[1])]),
            Table(title="What you owe, the dearest first",
                  columns=["Loan", "Still to pay", "Interest a year", "Each month"],
                  units=["", "INR", "%", "INR"],
                  rows=[[o.name, two(o.left), None if o.rate is None else float(o.rate),
                         None if o.monthly is None else two(o.monthly)]
                        for o in sorted(given.owe, key=lambda o: -(o.rate or 0))]),
        ],
        charts=[Chart(title="What you own", kind="bar", unit="INR",
                      x=[KINDS[k][0] for k in kinds],
                      series={"Worth": [two(v) for v in kinds.values()]})],
        notes=_notes(given, kinds, own),
        data={"net": two(net), "own": two(own), "owe": two(owe), "at_hand": two(at_hand)},
        status="ok" if len(known) == len(given.owe) else "partial",
        reason_code="" if len(known) == len(given.owe) else "rate_not_known",
        as_of=local_day("IN"), market="IN",
    )  # fmt: skip


def _notes(given: WorthInput, kinds: dict[str, Decimal], own: Decimal) -> list[str]:
    said = ["Counted with the values you entered, before tax and the cost of selling."]
    top = max(kinds, key=lambda k: kinds[k])
    if own and kinds[top] / own * 100 >= BIG:
        said.append(f"{KINDS[top][0]} are more than half of all you own.")
    if any(o.rate is None for o in given.owe):
        said.append("Enter the interest of every loan to see which one is worth paying off first.")
    for o in given.owe:
        if o.rate and o.monthly and o.monthly <= o.left * o.rate / 1200:
            said.append(f"The payment for {o.name} does not even cover its interest, so this loan "
                        "never ends.")  # fmt: skip
    return said

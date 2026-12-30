"""Four things to look at before investing: money for bad months, insurance, loans, saving."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from finbuzz.services.goals.common import SERVICE, two
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.rows import Money
from finbuzz.services.words import show

MONTHS, MONTHS_ALONE = 6, 9
LOANS, SAVES = 40, 20
DEAR = 15
TERM = (
    "The marks are usual rules of thumb and no law: six months of spending at hand (nine when one "
    "income feeds the family), at most 40% of the income for loans, at least 20% saved."
)


class HealthInput(Given):
    income: Money = Field(gt=0, description="What the household earns each month after tax")
    spending: Money = Field(
        gt=0, description="What it spends each month, without loan payments and without saving"
    )
    at_hand: Money = Field(
        description="Cash, savings accounts and deposits you can use within days. Write 0 for none"
    )
    loan_payments: Money = Field(description="All loan payments each month. Write 0 for none")
    loans_left: Money = Field(description="All that is still owed. Write 0 for none")
    dearest_rate: Decimal | None = Field(
        None, ge=0, le=60, description="The highest interest of your loans or cards, in percent"
    )
    relying: int = Field(ge=0, le=20, description="How many people live on your income. 0 for none")
    others_earn: Money = Field(
        Decimal(0), description="The part of the income that others earn, each month"
    )
    years_needed: int | None = Field(
        None, ge=1, le=60, description="For how many years they will need it, such as until the "
        "youngest child earns"
    )  # fmt: skip
    goals_left: Money = Field(
        Decimal(0), description="Large sums still ahead that must be there without you, such as "
        "studies, in today's rupees"
    )  # fmt: skip
    invested: Money = Field(
        Decimal(0), description="Shares, funds, PPF, EPF and others your family could use"
    )
    life_cover: Money = Field(description="Sum your life insurance would pay. Write 0 for none")
    health_cover: Money = Field(
        description="Sum of the health insurance of the household. Write 0 for none"
    )
    only_employer: bool = Field(
        False, description="Tick it if the health insurance comes only from the employer"
    )


@capability(
    id="goals.health", service=SERVICE, title="Financial health check",
    does="Checks money for bad months, the gap in insurance, the burden of loans and how much is "
    "saved, and says what to look at first", items=("N-48", "X-AF-15"), private=True,
    example={"income": 150000, "spending": 70000, "at_hand": 200000, "loan_payments": 45000,
             "loans_left": 3200000, "dearest_rate": 8.5, "relying": 3, "others_earn": 0,
             "years_needed": 18, "goals_left": 2500000, "invested": 1800000,
             "life_cover": 5000000, "health_cover": 1000000},
)  # fmt: skip
def health(ctx: Context, given: HealthInput) -> Answer:
    ctx.own("the figures of your household you entered")
    if given.others_earn > given.income:
        raise CannotDo("others cannot earn more than the whole income")
    out = given.spending + given.loan_payments
    months = given.at_hand / out
    wanted = MONTHS_ALONE if given.relying and not given.others_earn else MONTHS
    burden = given.loan_payments / given.income * 100
    left = given.income - out
    saves = left / given.income * 100
    need, gap, why = _cover(given)
    rows = [
        ["Money for bad months", f"{two(months)} months", f"{wanted} months or more",
         _word(months >= wanted)],
        ["Life insurance", "not needed" if need == 0 else "not known" if need is None else
         show(two(given.life_cover), "INR"), "-" if not need else show(two(need), "INR"),
         "not known" if gap is None else _word(gap == 0)],
        ["Health insurance", show(two(given.health_cover), "INR"), "any cover of your own",
         _word(given.health_cover > 0 and not given.only_employer)],
        ["Loan payments", f"{two(burden)}% of the income", f"{LOANS}% or less",
         _word(burden <= LOANS)],
        ["Left to save", f"{two(saves)}% of the income", f"{SAVES}% or more",
         _word(saves >= SAVES)],
    ]  # fmt: skip
    first = _first(given, months, wanted, burden, left, gap)
    weak = sum(r[3] == "look at it" for r in rows)
    open_ = _open(given, gap)
    return Answer(
        headline=(f"{weak} of {len(rows)} points {'need' if weak > 1 else 'needs'} a look. First: "
                  f"{first[0]}" if first else "No point stands out." if not open_ else
                  "What could be checked is fine.")
        + "".join(f" {x}." for x in open_)
        + ("" if first else f" {show(two(left), 'INR')} a month is left to invest."),
        facts=[
            Fact(label="Months the money at hand lasts", value=two(months), unit="months",
                 how="money at hand / (spending + loan payments)"),
            Fact(label="Missing for that", unit="INR",
                 value=two(max(out * wanted - given.at_hand, Decimal(0)))),
            Fact(label="Gap in life insurance", value=None if gap is None else two(gap),
                 unit="INR", how=why),
            Fact(label="Income that goes into loans", value=two(burden), unit="%"),
            Fact(label="Left each month", value=two(left), unit="INR",
                 how="income - spending - loan payments"),
            Fact(label="Part of the income left", value=two(saves), unit="%"),
        ],
        tables=[
            Table(title="The check", columns=["What", "You", "Mark", "Result"], rows=rows),
            Table(title="In this order", columns=["", "What to do"],
                  rows=[[str(n), text] for n, text in enumerate(first, 1)]),
        ],
        notes=[
            TERM,
            "The need for life insurance is spending and goals without you, less what is there. "
            "Prices rise and savings grow; here the two are taken as equal.",
            "Finbuzz does not know your policies. Read what they exclude.",
        ],
        data={"months": two(months), "burden": two(burden), "saves": two(saves),
              "gap": None if gap is None else two(gap)},
        status="partial" if open_ else "ok",
        reason_code="cover_not_known" if gap is None else "rate_not_known" if open_ else "",
        market="IN",
    )  # fmt: skip


def _open(given: HealthInput, gap: Decimal | None) -> list[str]:
    """What nobody can check without one more answer."""
    said = []
    if gap is None:
        said.append("Your life insurance was not checked: enter for how many years your family "
                    "will need your income")  # fmt: skip
    if given.loans_left and given.dearest_rate is None:
        said.append("Whether a loan should be paid off first was not checked: enter its interest")
    return said


def _word(good: bool) -> str:
    return "fine" if good else "look at it"


def _cover(given: HealthInput) -> tuple[Decimal | None, Decimal | None, str]:
    """What the family would need, the gap, and how it was worked out."""
    if not given.relying:
        return Decimal(0), Decimal(0), "nobody lives on your income"
    if given.years_needed is None:
        return None, None, "enter for how many years your family will need your income"
    yearly = max(given.spending - given.others_earn, Decimal(0)) * 12
    need = yearly * given.years_needed + given.loans_left + given.goals_left
    need = max(need - given.at_hand - given.invested, Decimal(0))
    return need, max(need - given.life_cover, Decimal(0)), (
        "(spending - what others earn) x years + loans + goals - savings - cover"
    )  # fmt: skip


def _first(
    given: HealthInput, months: Decimal, wanted: int, burden: Decimal, left: Decimal,
    gap: Decimal | None,
) -> list[str]:  # fmt: skip
    """What hurts soonest comes first."""
    said = []
    if left < 0:
        said.append(f"More goes out than comes in: {show(two(-left), 'INR')} each month.")
    if given.dearest_rate is not None and given.dearest_rate >= DEAR and given.loans_left:
        said.append(f"Pay off the loan at {given.dearest_rate:g}% before you invest. No investment "
                    "gives that for sure.")  # fmt: skip
    if months < wanted:
        out = given.spending + given.loan_payments
        said.append(f"Put aside {show(two(out * wanted - given.at_hand), 'INR')} more for bad "
                    "months.")  # fmt: skip
    if not given.health_cover:
        said.append("Get health insurance: one stay in hospital can use up everything above.")
    elif given.only_employer:
        said.append("Get health insurance of your own: that of the employer ends with the job.")
    if gap:
        said.append(f"Close the gap of {show(two(gap), 'INR')} in life insurance.")
    if burden > LOANS:
        said.append("Bring the loan payments down before you take a new loan.")
    if 0 <= left < given.income * SAVES / 100:
        said.append("Look for spending you can do without.")
    return said

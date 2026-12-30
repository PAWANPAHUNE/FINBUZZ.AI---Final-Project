"""How US dividends are likely taxed for someone taxed in the United States."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.services.income.paper import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.tax.law import FOR_REVIEW, Law
from finbuzz.services.theses.store import Symbol

QUALIFIED, ORDINARY = "qualified, likely", "ordinary income, likely"
OPEN, OUTSIDE = "days held are missing", "partnership, not covered"
UNTOLD = "its kind is missing"
SHELTERED, TAXABLE, EACH = "retirement account", "ordinary taxed account", "look at each case"


class UsHeld(Given):
    symbol: Symbol = Field(description="US symbol, such as JNJ")
    kind: Literal["stock", "reit", "bdc", "mlp"] | None = Field(
        None, description="stock, reit (property trust), bdc (lending company) or mlp "
        "(partnership). Without it the result stays open"
    )  # fmt: skip
    account: str = Field("not told", max_length=40, description="Where it lies, such as taxable")
    preferred: bool | None = Field(None, description="yes: preferred stock. no: common stock")
    long_period: bool | None = Field(
        None, description="Preferred only: yes if one dividend covers more than 366 days"
    )
    days: int | None = Field(None, ge=0, le=181, description="Days held in the window, if known")
    bought: date | None = Field(None, description="Day of the purchase")
    sold: date | None = Field(None, description="Day of the sale. Empty: still held")
    ex_day: date | None = Field(None, description="Ex-dividend day")


ROWS = rows_of(UsHeld, "symbol", "kind", "account")


class UsTaxInput(Given):
    holdings: ROWS = lines(
        "One holding on each line: symbol, kind (stock, reit, bdc or mlp) and account, then the "
        "days, as: JNJ, stock, taxable, bought: 2026-07-07, ex_day: 2026-07-14. Or write the "
        "count yourself: days: 75", 200, needed=True,
    )  # fmt: skip


@capability(
    id="income.us_tax", service=SERVICE, title="US dividends: qualified or ordinary",
    does="For each US holding: whether its dividend likely gets the lower US rate, and which kind "
    "of account suits it", items=("skill:kanchi-dividend-us-tax-accounting",), private=True,
    example={"holdings": "JNJ, stock, taxable, days: 75\nO, reit, taxable"},
)  # fmt: skip
def us_tax(ctx: Context, given: UsTaxInput) -> Answer:
    ctx.own("the US holdings you entered")
    today, law = local_day("US"), Law(ctx)
    rows = [_judge(h, today, law) for h in given.holdings]
    unsure = [r for r in rows if r["result"] in (OPEN, OUTSIDE, UNTOLD) or r["may_change"]]
    count = sum(r["result"] == QUALIFIED for r in rows)
    return Answer(
        headline=f"For someone taxed in the United States {count} of {len(rows)} dividends are "
        f"likely qualified; {len(unsure)} stay open.",
        facts=[Fact(label="Likely qualified", value=count),
               Fact(label="Likely ordinary income",
                    value=sum(r["result"] == ORDINARY for r in rows)),
               Fact(label="Open", value=len(unsure))],
        tables=[
            Table(title="By holding",
                  columns=["Symbol", "Kind", "Account now", "Days held", "Result",
                           "Account that suits", "Why"],
                  rows=[[r[k] for k in ("symbol", "kind", "account", "days", "result", "suits",
                                        "why")] for r in rows]),
            law.table(),
        ],
        notes=[
            "This is for people who are taxed in the United States. Someone who lives in India is "
            "taxed on US dividends by other rules, which are not worked out here.",
            "The form 1099-DIV of the broker decides, not this sheet. Days on which an option or a "
            "short sale protected you do not count, and nobody told us of any.",
            "Risk comes first, then money you need soon, and only then the best account for tax.",
            "Special dividends may be qualified too, but do not plan with them as yearly income.",
            FOR_REVIEW,
        ],
        data={"holdings": rows}, status="partial" if unsure else "ok",
        reason_code="days_missing" if unsure else "", as_of=today, market="US",
    )  # fmt: skip


def _judge(h: UsHeld, today: date, law: Law) -> dict:
    made = {"symbol": h.symbol, "kind": h.kind, "account": h.account, "days": h.days,
            "may_change": False}  # fmt: skip
    if h.kind in ("reit", "bdc"):
        return made | {"result": ORDINARY, "suits": SHELTERED,
                       "why": "what it pays is mostly ordinary income"}  # fmt: skip
    if h.kind is None:
        return made | {"result": UNTOLD, "suits": UNTOLD,
                       "why": "write what it is: stock, reit, bdc or mlp"}  # fmt: skip
    if h.kind == "mlp":
        return made | {"result": OUTSIDE, "suits": EACH,
                       "why": "read its form K-1 before you choose an account"}  # fmt: skip
    strict = bool(h.preferred) and h.long_period is not False
    least = _least(law, strict, today)
    days, may_grow = _days(h, today, least)
    if days is None:
        return made | {"result": OPEN, "suits": TAXABLE,
                       "why": "without the days held nobody can say"}  # fmt: skip
    enough = days > least
    if strict and h.long_period is None and not enough:
        usual = _least(law, False, today)
        if _days(h, today, usual)[0] > usual:  # type: ignore[operator]
            return made | {"days": days, "result": OPEN, "suits": TAXABLE,
                           "why": f"preferred stock needs more than {least} days only if one "
                           "dividend covers more than 366 days. Write long_period: yes or no"
                           }  # fmt: skip
        least = usual
        days, may_grow = _days(h, today, least)
    why = f"held {days} days of the window; more than {least} are needed"
    if may_grow and not enough:
        why += ". The window is still open, so it can still become qualified"
    if h.preferred is None and enough and days <= 90:
        why += ". Preferred stock can need more than 90; if it is, write preferred: yes"
    return made | {"days": days, "result": QUALIFIED if enough else ORDINARY, "suits": TAXABLE,
                   "why": why, "may_change": may_grow and not enough}  # fmt: skip


def _least(law: Law, strict: bool, today: date) -> int:
    name = "us.qualified_dividend." + ("preferred." if strict else "") + "more_than"
    return int(law(name, today))  # type: ignore[call-overload]


def _days(h: UsHeld, today: date, before: int) -> tuple[int | None, bool]:
    """Days held in the window: with the day of the sale, without the day of the purchase."""
    if h.days is not None:
        return h.days, False
    if h.bought is None or h.ex_day is None:
        return None, False
    if h.sold and h.sold < h.bought:
        raise CannotDo(f"{h.symbol}: the sale is before the purchase")
    if h.bought >= h.ex_day or (h.sold and h.sold < h.ex_day):
        raise CannotDo(f"{h.symbol}: you did not own it on the ex-day, so it paid you nothing")
    opens, closes = h.ex_day - timedelta(before), h.ex_day + timedelta(before)
    first = max(h.bought + timedelta(1), opens)
    last = min(h.sold or today, closes)
    return max((last - first).days + 1, 0), h.sold is None and today < closes

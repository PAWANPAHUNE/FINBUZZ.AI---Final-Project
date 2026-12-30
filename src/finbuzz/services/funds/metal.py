"""Gold and silver you hold in any form: grams, worth, and how far it is from your plan."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.services.funds.common import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import Percent
from finbuzz.services.rows import Money, lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

FORMS = {"etf": "ETF", "bond": "Gold bond", "fund": "Fund", "coin": "Coin or bar",
         "jewellery": "Jewellery"}  # fmt: skip
SINGLE = 80


class Metal(Given):
    name: str = Field(min_length=1, max_length=80, description="Its name, as: GOLDBEES")
    form: Literal["etf", "bond", "fund", "coin", "jewellery"] = Field(
        description="etf, bond, fund, coin (or bar) or jewellery"
    )
    grams: Decimal = Field(gt=0, le=Decimal("1e6"), description="Pure metal in all, in grams")
    metal: Literal["gold", "silver"] = Field("gold", description="gold or silver")
    worth: Money | None = Field(None, description="What it is worth. Empty: grams x price")
    issued_at: Decimal | None = Field(None, gt=0, description="Gold bond: issue price of a gram")
    ends: date | None = Field(None, description="Gold bond: the day it is paid back")


METALS = rows_of(Metal, "name", "form", "grams")


class MetalInput(Given):
    holdings: METALS = lines(
        "What you hold, one on each line: name, form and grams of pure metal in all, as: GOLDBEES, "
        "etf, 12.5. For a gold bond also: issued_at: 5611, ends: 2031-03-14. For silver: metal: "
        "silver. For an ETF: units x grams behind one unit", 60, needed=True,
    )  # fmt: skip
    gold_price: Decimal | None = Field(
        None, gt=0, le=Decimal("1e6"), description="One gram of fine gold today, in rupees"
    )
    silver_price: Decimal | None = Field(
        None, gt=0, le=Decimal("1e5"), description="One gram of fine silver today, in rupees"
    )
    everything: Money | None = Field(
        None, gt=0, description="All you own that you invest, these metals included, in rupees"
    )
    target: Percent | None = Field(
        None, description="The part of it you want in gold and silver, in percent"
    )
    band: Percent = Field(
        Decimal(5), description="How many points it may be off before it is said, in percent"
    )


@capability(
    id="funds.metals_held", service=SERVICE, title="Your gold and silver",
    does="Grams and worth of all your gold and silver, its part of what you own, and how far it "
    "is from the part you want", items=("X-AF-11",), private=True,
    example={"holdings": "GOLDBEES, etf, 12.5\nSGBMAR31IV, bond, 20, issued_at: 5611, ends: "
             "2031-03-14\nSilver coins, coin, 500, metal: silver", "gold_price": 12500,
             "silver_price": 150, "everything": 2500000, "target": 10},
)  # fmt: skip
def metals(ctx: Context, given: MetalInput) -> Answer:
    today = local_day("IN")
    ctx.own("the metals and prices you entered")
    prices = {"gold": given.gold_price, "silver": given.silver_price}
    rows, interest = [], Decimal(0)
    for h in given.holdings:
        if h.worth is None and prices[h.metal] is None:
            raise CannotDo(f"enter the price of a gram of {h.metal}, or what {h.name} is worth",
                           "no_price")  # fmt: skip
        if h.form == "bond" and h.ends and h.ends <= today:
            raise CannotDo(f"{h.name} ended on {h.ends:%d %b %Y}. Take it out of the list")
        worth = h.worth if h.worth is not None else h.grams * prices[h.metal]
        rows.append((h, worth))
        if h.form == "bond" and h.metal == "gold" and h.issued_at:
            rate = Decimal(str(ctx.data.rule("sgb.interest", today).value))
            interest += h.grams * h.issued_at * rate / 100
    total = sum(w for _, w in rows)
    if not total:
        raise CannotDo("nothing of it is worth anything")
    if given.everything is not None and given.everything < total:
        raise CannotDo("all you own cannot be less than the metals in it", "less_than_part")
    part = None if given.everything is None else total / given.everything * 100
    drift, move, says = _drift(given, total, part)
    kinds = {m: sum(w for h, w in rows if h.metal == m) for m in ("gold", "silver")}
    forms: dict[str, Decimal] = {}
    for h, w in rows:
        forms[FORMS[h.form]] = forms.get(FORMS[h.form], Decimal(0)) + w
    return Answer(
        headline=f"Your gold and silver are worth {show(_two(total), 'INR')}{says}.",
        facts=[
            Fact(label="Worth in all", value=_two(total), unit="INR", how="grams x price"),
            Fact(label="Gold", value=float(sum(h.grams for h, _ in rows if h.metal == "gold")),
                 unit="grams"),
            Fact(label="Silver", value=float(sum(h.grams for h, _ in rows if h.metal == "silver")),
                 unit="grams"),
            Fact(label="Part of what you own", value=None if part is None else _two(part),
                 unit="%"),
            *([Fact(label="Away from your target", value=_two(drift), unit="points"),
               Fact(label="To reach the target", value=_two(move), unit="INR",
                    how="target part x all you own - worth now; below zero is too much")]
              if drift is not None else []),
            *([Fact(label="Interest of your gold bonds a year", value=_two(interest), unit="INR",
                    how="on the issue price")] if interest else []),
        ],
        tables=[Table(
            title="One by one", columns=["Name", "Form", "Metal", "Grams", "Worth", "Part"],
            units=["", "", "", "grams", "INR", "%"],
            rows=[[h.name, FORMS[h.form], h.metal, float(h.grams), _two(w), _two(w / total * 100)]
                  for h, w in sorted(rows, key=lambda r: -r[1])],
        )],
        charts=[Chart(title="By form", kind="bar", x=list(forms), unit="INR",
                      series={"Worth": [_two(v) for v in forms.values()]})],
        notes=_notes(given, rows, part),
        data={"worth": _two(total), "gold": _two(kinds["gold"]), "silver": _two(kinds["silver"]),
              "part": None if part is None else _two(part),
              "drift": None if drift is None else _two(drift)},
        as_of=today, market="IN",
    )  # fmt: skip


def _two(value: Decimal | None) -> float | None:
    return None if value is None else float(round(value, 2))


def _drift(
    given: MetalInput, total: Decimal, part: Decimal | None
) -> tuple[Decimal | None, Decimal | None, str]:
    if part is None:
        return None, None, ""
    says = f", {show(_two(part), '%')} of what you own"
    if given.target is None:
        return None, None, says
    off = part - given.target
    if abs(off) <= given.band:
        says += ", within the band around your target"
    else:
        says += f", {'above' if off > 0 else 'below'} the band around your target"
    # What must be bought or sold inside the same total.
    return off, given.target / 100 * given.everything - total, says


def _notes(given: MetalInput, rows: list[tuple[Metal, Decimal]], part: Decimal | None) -> list[str]:
    said = ["Counted with the prices you entered. A bond or ETF can trade above or below them."]
    if any(h.form == "jewellery" for h, _ in rows):
        said.append("Jewellery loses its making charge and often more when it is sold. Only its "
                    "pure metal is counted.")  # fmt: skip
    if any(h.form == "bond" and not h.issued_at for h, _ in rows):
        said.append("Enter the issue price of your gold bonds to see their interest.")
    if part is None:
        said.append("Enter all you own to see what part of it this is.")
    total = sum(w for _, w in rows)
    name, most = max(((h.name, w) for h, w in rows), key=lambda r: r[1])
    if len(rows) > 1 and most / total * 100 >= SINGLE:
        said.append(f"{name} is {show(_two(most / total * 100), '%')} of it.")
    return said

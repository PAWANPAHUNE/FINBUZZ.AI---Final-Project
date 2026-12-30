"""Property and infrastructure trusts (REIT and InvIT): what they paid, and what kind of money."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from pydantic import Field

from finbuzz.finance import dividends as dv
from finbuzz.finance.money import exact
from finbuzz.services import held
from finbuzz.services.held import HOLDINGS
from finbuzz.services.income.paper import MOST, SERVICE, read_many
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

LARGE = 40
KINDS = {
    "interest": "Interest", "dividend": "Dividend", "capital": "Your own capital back",
    "other": "Other",
}  # fmt: skip
CENT = Fraction(1, 100)


class Parts(Given):
    symbol: Symbol = Field(description="The trust")
    day: date = Field(description="Ex-day of the payment")
    interest: Decimal = Field(Decimal(0), ge=0, description="Interest in rupees for one unit")
    dividend: Decimal = Field(Decimal(0), ge=0, description="Dividend for one unit")
    capital: Decimal = Field(Decimal(0), ge=0, description="Capital paid back for one unit")
    other: Decimal = Field(Decimal(0), ge=0, description="Anything else for one unit")

    @property
    def total(self) -> Fraction:
        return sum((Fraction(getattr(self, k)) for k in KINDS), Fraction(0))


PARTS = rows_of(Parts, "symbol", "day")


def parts_field(of: str = "What each payment was made of") -> object:
    return lines(
        f"{of}, for one unit, from the notice of the trust. One payment on each line, as: "
        "EMBASSY, 2026-11-05, interest: 0.6, dividend: 2.1, capital: 3.2"
    )


class TrustsInput(Given):
    holdings: HOLDINGS = held.typed()
    file: UUID | None = held.statement()
    parts: PARTS = parts_field()


@capability(
    id="income.trusts", service=SERVICE, title="Property and infrastructure trusts",
    does="What your REITs and InvITs paid in a year, how much was income and how much your own "
    "money back, and how much depends on one trust", items=("X-AF-13",), private=True, slow=True,
    example={"holdings": "EMBASSY, 200, 360\nPGINVIT, 500, 100"},
)  # fmt: skip
def trusts(ctx: Context, given: TrustsInput) -> Answer:
    mine, notes = held.read(ctx, given.holdings, given.file)
    if len(mine) > MOST:
        raise CannotDo(f"{len(mine)} holdings are too many at once. Take at most {MOST}")
    today = local_day("IN")
    papers, missing = read_many(
        ctx, [h.symbol for h in mine], "IN", today, [], history=2, figures=False
    )
    others = sorted(s for s, p in papers.items() if p.group in ("company", "finance"))
    if given.file:
        papers = {s: p for s, p in papers.items() if s not in others}
        mine = [h for h in mine if h.symbol not in others]
    elif others:
        notes.append(f"{', '.join(others)}: the data calls it a company and not a trust.")
    if not papers:
        raise CannotDo("no trust of yours has a price here. " + "; ".join(
            f"{s}: {w}" for s, w in sorted(missing.items())), "no_price")  # fmt: skip
    told = {(p.symbol, p.day): p for p in given.parts}
    sums = dict.fromkeys([*KINDS.values(), "Not known"], Fraction(0))
    rows, unpaid, typed, used = [], [], [], set()
    for h in (x for x in mine if x.symbol in papers):
        paper, units = papers[h.symbol], Fraction(h.quantity)
        got = dv.last_round(paper.paid or [], today)
        if not got:
            got = _typed(given.parts, h.symbol, today)
            (typed if got else unpaid).append(h.symbol)
        elif paper.lately() == "late":
            notes.append(f"A payment of {h.symbol} that came the year before did not come again, "
                         "or the data misses it.")  # fmt: skip
        for paid in got:
            used.add((h.symbol, paid.day))
            _sort(sums, told.get((h.symbol, paid.day)), paid.amount, units, h.symbol)
        each, price = sum((p.amount for p in got), Fraction(0)), Fraction(exact(paper.price))
        cost = Fraction(h.average_cost) if h.average_cost else None
        rows.append([h.symbol, _two(units * price), None, _two(units * each) if got else None,
                     _two(each / price * 100) if got else None,
                     _two(each / cost * 100) if got and cost else None, len(got)])  # fmt: skip
    if stray := sorted({f"{s} on {d:%d %b %Y}" for s, d in told if (s, d) not in used}):
        notes.append(f"No payment of the last year fits these lines: {', '.join(stray)}.")
    worth = sum(r[1] for r in rows)
    for row in rows:
        row[2] = round(row[1] / worth * 100, 2)
    total = sum(sums.values(), Fraction(0)) if len(unpaid) < len(rows) else None
    if typed:
        notes.append(f"The data knows no payment of {', '.join(typed)}. Those you typed count; if "
                     "one is missing, the sum is too low.")  # fmt: skip
    if unpaid:
        notes.append(f"No payment of a year is known for {', '.join(unpaid)}. That may be a gap "
                     "in the data and is no proof that nothing was paid.")  # fmt: skip
    notes += [f"{r[0]} is {show(r[2], '%')} of your trusts. One building, road or tenant can "
              "decide it." for r in rows if len(rows) > 1 and r[2] >= LARGE]  # fmt: skip
    open_ = bool(unpaid or missing or sums["Not known"])
    return Answer(
        headline=_headline(total, sums["Not known"], unpaid)
        + (f" Not counted, because no price is known: {', '.join(sorted(missing))}." if missing
           else ""),
        facts=[
            Fact(label="Paid in a year", value=None if total is None else _two(total), unit="INR",
                 how="units now x what one paid"),
            Fact(label="Worth now", value=round(worth, 2), unit="INR"),
            Fact(label="Yield", unit="%", how="paid in a year / worth now",
                 value=None if total is None else _two(total / Fraction(exact(worth)) * 100)),
            Fact(label="Income without your capital back",
                 value=None if sums["Not known"] or total is None
                 else _two(total - sums[KINDS["capital"]]),
                 unit="INR"),
        ],
        tables=[
            Table(title="By trust", columns=["Trust", "Worth", "Part of all", "Paid in a year",
                                             "Yield", "Yield on cost", "Payments"],
                  units=["", "INR", "%", "INR", "%", "%", ""],
                  rows=sorted(rows, key=lambda r: -r[1])),
            Table(title="What the money was", columns=["Kind", "In a year"], units=["", "INR"],
                  rows=[] if total is None else [[k, _two(v)] for k, v in sums.items()]),
            Table(title="Not counted", columns=["Trust", "Why"], rows=[
                [s, w] for s, w in sorted(missing.items())]),
        ],
        charts=[Chart(title="What the money was", kind="bar", x=list(sums), unit="INR",
                      series={"In a year": [_two(v) for v in sums.values()]})],
        notes=[
            "Capital paid back is your own money and not income. It lowers what the units count "
            "as having cost. How each kind is taxed is not in the rule book, so no tax is shown.",
            "The kinds stand in the notice the trust sends with each payment. Type them above.",
            *notes, *dict.fromkeys(n for p in papers.values() for n in p.notes),
        ],
        data={"paid": None if total is None else _two(total), "missing": missing,
              "kinds": {k: _two(v) for k, v in sums.items()}, "unpaid": unpaid},
        status="partial" if open_ else "ok", reason_code="not_all_known" if open_ else "",
        as_of=min(p.price_day for p in papers.values()), market="IN",
    )  # fmt: skip


def _headline(total: Fraction | None, unknown: Fraction, unpaid: list[str]) -> str:
    if total is None:
        return "No payment of the last year is known for your trusts. Type them from the notices."
    said = f"Your trusts paid {show(_two(total), 'INR')} in the last year"
    if unknown:
        said += f", of which {show(_two(unknown), 'INR')} is of a kind nobody has told"
    return said + (f". Nothing is known of {', '.join(unpaid)}." if unpaid else ".")


def _typed(parts: list[Parts], symbol: str, today: date) -> list[dv.Paid]:
    """Where the data knows no payment, the ones from the notices count."""
    mine = sorted((p for p in parts if p.symbol == symbol), key=lambda p: p.day)
    return dv.last_round([dv.Paid(p.day, p.total) for p in mine], today)


def _two(value: Fraction) -> float:
    return float(round(value, 2))


def _sort(
    sums: dict[str, Fraction], told: Parts | None, paid: Fraction, units: Fraction, symbol: str
) -> None:
    if told is None:
        sums["Not known"] += paid * units
        return
    check(told, paid, symbol)
    for name, kind in KINDS.items():
        sums[kind] += Fraction(getattr(told, name)) * units


def check(told: Parts, paid: Fraction, symbol: str) -> None:
    if abs(told.total - paid) > CENT:
        raise CannotDo(
            f"the parts of {symbol} on {told.day:%d %b %Y} add up to {float(told.total):g} for a "
            f"unit, but {float(paid):g} was paid. Check the notice", "parts_do_not_add_up",
        )  # fmt: skip


def income_in(
    parts: list[Parts], symbol: str, got: list[dv.Paid]
) -> tuple[list[dv.Paid], Fraction, Fraction]:  # fmt: skip
    """These payments for one unit without your own money, that money, and what nobody explained."""
    told = {p.day: p for p in parts if p.symbol == symbol}
    income, back, unknown = [], Fraction(0), Fraction(0)
    for paid in got:
        capital = Fraction(0)
        if paid.day in told:
            check(told[paid.day], paid.amount, symbol)
            capital = Fraction(told[paid.day].capital)
        else:
            unknown += paid.amount
        income.append(dv.Paid(paid.day, paid.amount - capital))
        back += capital
    return income, back, unknown

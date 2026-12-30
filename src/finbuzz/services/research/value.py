"""A range of what a share may be worth, with every assumption beside it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import valuation
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.research import reports, value_ways
from finbuzz.services.research.common import SERVICE
from finbuzz.services.research.value_ways import Company, Way
from finbuzz.services.theses.store import Symbol

Rate = Annotated[Decimal, Field(ge=-30, le=60)]


class ValueInput(reports.WithOwn):
    peers: list[Symbol] = Field(
        [], max_length=10, description="Similar companies to compare with, three or more"
    )
    growth: list[Rate] = Field(
        [], max_length=3,
        description="Yearly growth of cash or profit in percent for five years, low to high. "
        "Empty: zero, half and all of the past growth of sales, at most 20",
    )  # fmt: skip
    discount: list[Annotated[Decimal, Field(ge=3, le=40)]] = Field(
        [], max_length=3, description="Yearly return you ask for in percent. Empty: our choice"
    )
    forever: Annotated[Decimal, Field(ge=-5, le=8)] | None = Field(
        None, description="Growth after ten years in percent. Empty: our choice"
    )


@capability(
    id="research.fair_value", service=SERVICE, title="Fair value range",
    does="The growth that today's price assumes, and what a share may be worth from its cash, its "
    "profit, its own past and similar companies. A range with its assumptions, never a target",
    items=("N-04",), private=True, example={"symbol": "INFY"},
)  # fmt: skip
def fair_value(ctx: Context, given: ValueInput) -> Answer:
    own = company(ctx, given)
    notes, tables, facts, lost = [*own.held.notes, *own.held.taken], [], [], []
    finance = own.held.finance
    if finance is None:
        notes.append("The data does not say what this company does. For a bank or lender the value "
                     "from cash means nothing.")  # fmt: skip
    first: Way | None = None
    if finance:
        known = reports.is_finance(own.held.company)
        lost.append(
            f"value from cash or profit: {own.held.why_finance}, and there it means nothing"
            + ("" if known else f". If it is none, tick “{reports.NOT_FINANCE}”")
        )
    else:
        first, more, said = _from_accounts(ctx, own, given, lost)
        tables += more
        notes += said
    spans = [(first.low, first.high)] if first else []
    facts += first.facts if first else []
    if given.peers:
        found, table, said = _from_peers(ctx, own, given, bool(finance))
        spans += found
        tables += table
        lost += said
    else:
        lost.append("comparison: you named no similar companies")
    if not spans:
        raise DataGap("no_value", f"no range could be worked out ({'; '.join(lost)})")
    low, high = min(a for a, _ in spans), max(b for _, b in spans)
    notes.append(
        "A small change of growth or discount rate moves the result a lot. This is what follows "
        "from the assumptions, not a target and no advice to buy or sell."
    )
    return Answer(
        headline=(_assumes(own, first) if first else
                  f"The price was {own.price:,.2f} {own.currency} on {own.day:%d %b %Y}.")
        + f" Under the assumptions below one share is worth between {low:,.0f} and {high:,.0f} "
        f"{own.currency}."
        + (f" At its own past price on profit it would be {first.past}." if first and first.past
           else "")
        + (" The accounts behind it are old." if own.held.old else "")
        + (f" Not done: {'; '.join(lost)}." if lost else ""),
        facts=[
            Fact(label="Price", value=own.price, unit=own.currency),
            *_behind(first),
            Fact(label="Lowest case", value=round(low, 2), unit=own.currency),
            Fact(label="Highest case", value=round(high, 2), unit=own.currency), *facts,
        ],
        tables=[*tables, *own.held.beside], notes=notes, output_class="security_opinion",
        as_of=own.day,
        market=given.market,
        status="stale" if own.held.old else "partial" if lost else "ok",
        reason_code="old_report" if own.held.old else "not_all_methods" if lost else "",
        data={"low": low, "high": high, "price": own.price, "spans": spans,
              "way": first.what if first else "", "assumed": first.assumed if first else []},
    )  # fmt: skip


def _from_accounts(
    ctx: Context, own: Company, given: ValueInput, lost: list[str]
) -> tuple[Way | None, list[Table], list[str]]:
    """The way that fits this company first, then what else its own accounts and past say."""
    try:
        of = value_ways.rates(own, given.growth, given.discount, given.forever)
    except CannotDo as reason:
        lost.append(f"value from cash or profit: {reason}")
        return None, [], []
    made: dict[str, Way] = {}
    for what, way in (("cash", value_ways.from_cash), ("profit", value_ways.from_profit)):
        try:
            made[what] = way(own, of)
        except CannotDo as reason:
            lost.append(f"value from {what}: {reason}")
    went = value_ways.where_it_went(own)
    first = made.get("cash") if went.fits or "profit" not in made else made["profit"]
    first = first or made.get("profit")
    if first is None:
        return None, [went.table] if went.table else [], [went.why] if went.why else []
    second = next((w for w in made.values() if w is not first), None)
    tables = [first.table, *([went.table] if went.table else [])]
    if second:
        title = second.table.title + ("" if went.fits else ", which does not fit here")
        tables.append(second.table.model_copy(update={"title": title}))
    notes = [*([went.why] if went.why else []), *first.notes]
    try:
        past = value_ways.own_past(ctx, own)
        tables.append(past)
        *_, low, high, months, since = past.rows[0]
        first.past = f"{low:,.0f} to {high:,.0f} {own.currency}"
        first_day = date.fromisoformat(str(since))
        notes.append(
            f"Its own past reaches back {months} months, to {first_day:%b %Y}, because the data "
            "has the profits of no earlier year."
        )
    except CannotDo as reason:
        lost.append(f"price on profit against its own past: {reason}")
    if of.ours:
        notes.append("Where you gave no rate, the rate is our choice and not a fact.")
    first.facts += [
        Fact(label="Growth of sales so far", value=round(of.past, 1), unit="%",
             how="yearly, two years"),
        Fact(label="Growth for ever", value=of.forever, unit="%"),
    ]  # fmt: skip
    return first, tables, notes


def _assumes(own: Company, first: Way) -> str:
    """What the price takes for granted, before any value of ours."""
    given = [g for g in first.assumed if g is not None]
    said = f"At {own.price:,.2f} {own.currency} the price assumes "
    past = next((f.value for f in first.facts if f.label == "Growth of sales so far"), None)
    so_far = f"; sales grew by {past:.0f}% a year" if past is not None else ""
    if not given:
        return f"{said}a growth of {first.what} that no rate from -50 to 100% a year explains."
    low, high = round(min(given)), round(max(given))
    span = f"{low}%" if low == high else f"{low} to {high}%"
    return f"{said}that {first.what} grows by {span} a year for five years{so_far}."


def _behind(first: Way | None) -> list[Fact]:
    given = [g for g in first.assumed if g is not None] if first else []
    return [
        Fact(label=f"Growth the price assumes, {name}", value=round(g, 1), unit="%",
             how=f"yearly growth of {first.what} for five years")
        for name, g in (("least", min(given)), ("most", max(given)))
    ] if first and given else []  # fmt: skip


def company(ctx: Context, given: reports.CompanyInput) -> Company:
    held = reports.load(ctx, given)
    price, day, currency = reports.price_on(ctx, held)
    held = reports.in_money(ctx, held, currency)
    if held.back(0).get("shares", 0) <= 0:
        raise DataGap("no_shares", f"the number of shares of {given.symbol} is not known")
    return Company(held, price, day, currency)


# Similar companies

_LABELS = {"pe": "Price on profit", "pb": "Price on book value", "ev": "Firm on EBITDA"}


def ratios(c: Company) -> dict[str, float]:
    """Only those that mean something: a loss gives no price on profit."""
    now, found = c.now, {}
    if now.get("net_profit", 0) > 0:
        found["pe"] = c.market_value / now["net_profit"]
    if now.get("equity", 0) > 0:
        found["pb"] = c.market_value / now["equity"]
    if now.get("ebitda", 0) > 0 and {"total_debt", "cash"} <= now.keys():
        firm = c.market_value + now["total_debt"] - now["cash"]
        if firm > 0:
            found["ev"] = firm / now["ebitda"]
    return found


def _back(c: Company) -> dict[str, Callable[[float], float]]:
    """From a ratio to the money for one share of this company."""
    now = c.now
    return {
        "pe": lambda x: x * now["net_profit"] / now["shares"],
        "pb": lambda x: x * now["equity"] / now["shares"],
        "ev": lambda x: valuation.for_one_share(
            x * now["ebitda"], now["total_debt"], now["cash"], now["shares"]
        ),
    }


def _from_peers(ctx: Context, own: Company, given: ValueInput, finance: bool) -> tuple:
    held, lost = {}, []
    for symbol in dict.fromkeys(given.peers):
        if symbol == given.symbol:
            continue
        asked = reports.CompanyInput(symbol=symbol, market=given.market, known_on=given.known_on)
        try:
            peer = company(ctx, asked)
        except (DataGap, CannotDo) as reason:
            lost.append(f"{symbol}: {reason}")
            continue
        if peer.held.old:
            lost.append(f"{symbol}: its newest report is old")
            continue
        held[symbol] = ratios(peer)
    mine, spans, rows = ratios(own), [], []
    for name in ("pe", "pb") if finance else ("pe", "pb", "ev"):
        theirs = [r[name] for r in held.values() if name in r]
        if name not in mine or len(theirs) < 3:
            lost.append(f"{_LABELS[name].lower()}: fewer than three similar companies or no figure")
            continue
        low, middle, high = valuation.middle_half(theirs)
        back = _back(own)[name]
        spans.append((back(low), back(high)))
        quarters = [round(x, 1) for x in (low, middle, high)]
        shares = [round(back(low), 2), round(back(high), 2)]
        rows.append([_LABELS[name], round(mine[name], 1), len(theirs), *quarters, *shares])
    tables = [Table(
        title="Similar companies, each",
        columns=["Company", *_LABELS.values()],
        rows=[[s, *(round(r[n], 1) if n in r else None for n in _LABELS)] for s, r in
              {given.symbol: mine, **held}.items()],
    )]  # fmt: skip
    if rows:
        tables.insert(0, Table(
            title="Against similar companies",
            columns=["Measure", "This company", "Compared", "Lower quarter", "Middle",
                     "Upper quarter", "Share value low", "Share value high"], rows=rows,
        ))  # fmt: skip
    return spans, tables, lost

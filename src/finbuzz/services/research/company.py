"""Everything Finbuzz can say about one company, part by part, with what is missing by name."""

from __future__ import annotations

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Table, capability
from finbuzz.services.research import reports
from finbuzz.services.research.business import by_index
from finbuzz.services.research.common import SERVICE
from finbuzz.services.research.reports import Reports
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol

CRORE = 10**7
SHOWN_YEARS = 5
LINES = {
    "revenue": "Sales", "ebitda": "Profit before interest, tax and write-offs (EBITDA)",
    "net_profit": "Net profit", "operating_cash_flow": "Cash from the business",
    "free_cash_flow": "Free cash flow", "total_debt": "Debt", "cash": "Cash held",
    "equity": "Owners' money",
}  # fmt: skip


class ReportInput(reports.WithOwn):
    peers: list[Symbol] = Field(
        [], max_length=5, description="Similar companies to put beside it, at most five"
    )


@capability(
    id="research.company", service=SERVICE, title="Company report",
    does="Price, five years of figures, accounts check, value range, promises and your saved "
    "filings of one company on one page. Each part names its source, and what is missing is said. "
    "It gives no rating and no target price",
    items=("skill:us-stock-analysis", "X-DIV-04", "X-WF-04"), private=True, slow=True,
    example={"symbol": "INFY"},
)  # fmt: skip
def company(ctx: Context, given: ReportInput) -> Answer:
    held = reports.load(ctx, given)
    same = {"symbol": given.symbol, "market": given.market, "known_on": held.day}
    own = {"figures": given.figures, "year_ends": given.year_ends, "not_finance": given.not_finance}
    done: list[tuple[str, str]] = []
    left: list[tuple[str, str]] = []

    def part(name: str, use: str, **asked: object) -> Answer | None:
        ctx.progress(name)
        try:
            found = ctx.call(use, **asked)
        except (DataGap, CannotDo) as gap:
            left.append((name, str(getattr(gap, "reason", gap))))
            return None
        if found.reason_code == "not_saved":
            left.append((name, found.headline))
            return None
        if found.reason_code == "source_missing":
            lacking = [n for n in found.notes if " missing: " in n] or [found.headline]
            left.append((name, " ".join(lacking)))
        else:
            done.append((name, found.headline))
        return found

    look = part("Price and trend", "charts.look", symbol=given.symbol, market=given.market,
                on=held.day if held.day < local_day(given.market) else None)  # fmt: skip
    part("Accounts check", "research.forensic", **same, **own)
    worth = part("Fair value range", "research.fair_value", **same, **own, peers=given.peers)
    part("Promises of the management", "research.promises", symbol=given.symbol,
         known_on=held.day)  # fmt: skip
    part("Your saved filings", "research.filings", symbols=[given.symbol], known_on=held.day)
    news = None
    if given.market == "IN":
        news = part("News and events", "news.catalysts", symbols=[given.symbol],
                    on=held.day if held.day < local_day("IN") else None)  # fmt: skip
    else:
        left.append(("News and events", "only news on Indian shares is read"))
    name = held.company.name if held.company else given.symbol
    turned: list[str] = []
    price = _price(ctx, held, left, turned)
    beside = _beside(ctx, given, held, left) if given.peers else []
    return Answer(
        headline=f"{name}: {len(done)} of {len(done) + len(left)} parts could be done with what "
        f"was known on {held.day:%d %b %Y}."
        + (" The newest accounts are old." if held.old else ""),
        facts=[*_about(ctx, held), *price, *_ratios(held)],
        charts=[*([look.charts[0]] if look else []), *_drawn(held)],
        tables=[
            Table(title="The parts of this report", columns=["Part", "Result"], rows=done),
            _years(held), *held.beside, *beside,
            *(t for t in (worth.tables if worth else [])[:1]),
            *(t for t in (news.tables if news else [])[:2] if t.rows),
            *([Table(title="Not done and why", columns=["Part", "Why"], rows=left)] if left
              else []),
        ],
        notes=[
            *held.notes, *turned, *(news.notes if news else []),
            f"The table and the chart of the years are in {_scale(held)[1]} {held.currency}.",
            "There is no rating to buy or sell and no target price: no part of this page can "
            "carry one. Each part has its own service with all its figures and limits.",
        ],
        output_class="security_opinion", market=given.market, as_of=held.day,
        status="stale" if held.old else "partial" if left else "ok",
        reason_code="old_report" if held.old else "parts_not_done" if left else "",
        data={"symbol": given.symbol, "day": held.day, "done": [d[0] for d in done],
              "left_out": dict(left), "trend": look.data["trend"] if look else None,
              "range": [worth.data["low"], worth.data["high"]] if worth else None},
    )  # fmt: skip


def _about(ctx: Context, held: Reports) -> list[Fact]:
    c = held.company
    if c and (c.industry or c.sector):
        return [Fact(label="Business", value=c.industry or c.sector)]
    found = by_index(ctx, held.day).get(held.symbol) if held.market == "IN" else None
    return [Fact(label="Business", value=found and found[0],
                 how="the Nifty sector index that holds it" if found else "")]  # fmt: skip


def _price(ctx: Context, held: Reports, left: list, notes: list) -> list[Fact]:
    try:
        price, day, currency = reports.price_on(ctx, held)
    except DataGap as gap:
        left.append(("Price", gap.reason))
        return []
    try:
        own, held = held, reports.in_money(ctx, held, currency)
        notes += held.notes[len(own.notes) :]
    except (DataGap, CannotDo) as gap:
        left.append(("Price on profit", str(getattr(gap, "reason", gap))))
    facts = [Fact(label="Price", value=price, unit=currency),
             Fact(label="Day of the price", value=day)]  # fmt: skip
    now = held.back(0)
    if held.currency in ("", currency) and now.get("shares"):
        worth = price * now["shares"]
        facts.append(Fact(label="Value of the whole company", value=round(worth, 0),
                          unit=currency))  # fmt: skip
        if now.get("net_profit", 0) > 0:
            facts.append(Fact(label="Price on profit", value=round(worth / now["net_profit"], 1),
                              unit="times", how="last full year"))  # fmt: skip
    return facts


def _ratios(held: Reports) -> list[Fact]:
    now, before = held.back(0), held.back(1)

    def part(top: str, bottom: str, times: float = 100) -> float | None:
        if top not in now or now.get(bottom, 0) <= 0:
            return None
        return round(times * now[top] / now[bottom], 1)

    grown = None
    if "revenue" in now and before.get("revenue", 0) > 0:
        grown = round(100 * (now["revenue"] / before["revenue"] - 1), 1)
    return [
        Fact(label="Growth of sales", value=grown, unit="%", how="last full year"),
        Fact(label="Net profit kept from sales", value=part("net_profit", "revenue"), unit="%"),
        Fact(label="Return on owners' money", value=part("net_profit", "equity"), unit="%",
             how="on the money at the end of the year"),
        Fact(label="Debt on owners' money", value=part("total_debt", "equity", 1), unit="times"),
    ]  # fmt: skip


def _scale(held: Reports) -> tuple[float, str]:
    return (CRORE, "crore") if held.currency == "INR" else (10**6, "million")


def _years(held: Reports) -> Table:
    size, unit = _scale(held)
    ends = held.ends[-SHOWN_YEARS:]
    rows = [[title, *(None if name not in held.years[e] else round(held.years[e][name] / size, 1)
                      for e in ends)]
            for name, title in LINES.items()
            if any(name in held.years[e] for e in ends)]  # fmt: skip
    return Table(title="Year by year", columns=["", *(f"to {e:%b %Y}" for e in ends)], rows=rows,
                 units=["", *([unit] * len(ends))])  # fmt: skip


def _drawn(held: Reports) -> list[Chart]:
    size, unit = _scale(held)
    ends = held.ends[-SHOWN_YEARS:]
    if len(ends) < 2:
        return []
    series = {
        LINES[n]: [None if n not in held.years[e] else round(held.years[e][n] / size, 1)
                   for e in ends]
        for n in ("revenue", "net_profit") if any(n in held.years[e] for e in ends)
    }  # fmt: skip
    return [Chart(title="Sales and net profit", kind="bar", unit=unit, series=series,
                  x=[f"to {e:%b %Y}" for e in ends])] if series else []  # fmt: skip


def _beside(ctx: Context, given: ReportInput, own: Reports, left: list) -> list[Table]:
    """The same figures of similar companies, each from its own last full year."""
    rows = []
    for symbol in [given.symbol, *(p for p in given.peers if p != given.symbol)]:
        try:
            held = own if symbol == given.symbol else reports.load(
                ctx, reports.CompanyInput(symbol=symbol, market=given.market, known_on=own.day)
            )  # fmt: skip
        except (DataGap, CannotDo) as gap:
            left.append((f"Comparison with {symbol}", str(getattr(gap, "reason", gap))))
            continue
        ignored: list = []
        price = {f.label: f.value for f in _price(ctx, held, ignored, ignored)}
        rows.append([symbol, f"{held.ends[-1]:%b %Y}", *(f.value for f in _ratios(held)),
                     price.get("Price on profit")])  # fmt: skip
    if len(rows) < 2:
        return []
    return [Table(
        title="Beside similar companies", rows=rows,
        columns=["Company", "Year to", "Growth of sales", "Net profit kept", "Return",
                 "Debt on own money", "Price on profit"],
        units=["", "", "%", "%", "%", "times", "times"],
    )]  # fmt: skip

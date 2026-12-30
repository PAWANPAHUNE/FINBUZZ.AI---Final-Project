"""Five steps before you buy a dividend share, with the price at which its yield is high."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.services.income import steps
from finbuzz.services.income.paper import (
    MOST,
    SERVICE,
    SPECIALS,
    SPECIALS_HELP,
    read_many,
    universe,
)  # fmt: skip
from finbuzz.services.income.steps import FLOORS, ORDER, PARTS, SAME_SECTOR, Result
from finbuzz.services.kit import Answer, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, MONEY, Market
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol


class Read(Given):
    symbol: Symbol = Field(description="The share")
    one_time: Literal["not checked", "none", "some"] = Field(
        "not checked", description="One-time gains in the last profit"
    )
    events: Literal["not checked", "none", "large"] = Field(
        "not checked", description="A merger, split-off, many new shares or a new owner"
    )


READ = rows_of(Read, "symbol", "one_time", "events")


class StepsInput(Given):
    symbols: list[str] = Field(
        min_length=1, max_length=MOST, description="Shares, one on each line"
    )
    market: Market = MARKET
    aim: Literal["income now", "balanced", "growth first"] = Field(
        "balanced", description="Least yield: 4% for income now, 3% balanced, 1.5% growth first"
    )
    above_usual: Decimal = Field(
        Decimal("0.5"), ge=0, le=5, description="Buy when the yield is this many percentage points "
        "above its usual one"
    )  # fmt: skip
    looked_up: READ = lines(
        "What you read yourself, one on each line: symbol, one-time gains (none or some), large "
        "events (none or large), as: INFY, none, none. Without it no share passes"
    )  # fmt: skip
    specials: SPECIALS = lines(SPECIALS_HELP)


@capability(
    id="income.five_steps", service=SERVICE, title="Five steps for a dividend share",
    does="Checks yield, safety, price, one-time gains and large events, and works out the price "
    "at which the yield is above its usual one", items=("skill:kanchi-dividend-sop",),
    example={"symbols": ["INFY", "TCS"]}, slow=True,
)  # fmt: skip
def five_steps(ctx: Context, given: StepsInput) -> Answer:
    day, floor = local_day(given.market), FLOORS[given.aim]
    names = universe(ctx, given.symbols, "", day)
    papers, missing = read_many(ctx, names, given.market, day, given.specials, history=7)
    told = {r.symbol: r for r in given.looked_up}
    if told:
        ctx.own("what you looked up yourself")
    nothing = Read(symbol="X")
    results = [
        steps.judge(p, floor, float(given.above_usual), (r := told.get(s, nothing)).one_time,
                    r.events)
        for s, p in papers.items()
    ]  # fmt: skip
    results.sort(key=lambda r: (ORDER.index(r.verdict), r.paper.symbol))
    good = [r for r in results if r.verdict in (steps.CLEAN, steps.CAUTION)]
    blind = [r for r in results if r.verdict in (steps.CLOSER, steps.AGAIN)]
    return Answer(
        headline=f"{len(good)} of {len(names)} shares pass the five steps; {len(blind)} need "
        "something that you have to look up."
        + (f" {len(missing)} could not be read." if missing else ""),
        facts=[Fact(label="Pass", value=len(good)), Fact(label="Need a closer look",
               value=len(blind)), Fact(label="Fail", value=len(results) - len(good) - len(blind)),
               Fact(label="Least yield", value=floor, unit="%", how="from your aim")],
        tables=_tables(results, missing, MONEY[given.market]),
        notes=_notes(given, results),
        data={"results": [_data(r) for r in results], "missing": missing,
              "passed": len(good), "ideas": [_idea(r, given, day) for r in good]},
        status="partial" if missing or blind else "ok",
        reason_code="not_all_known" if missing else "must_be_looked_up" if blind else "",
        output_class="security_opinion",
        as_of=min([p.price_day for p in papers.values()], default=day), market=given.market,
    )  # fmt: skip


def _data(r: Result) -> dict:
    kept = {k: v for k, v in vars(r).items() if k != "paper"}
    return {"symbol": r.paper.symbol, "price": r.paper.price, **kept}


def _idea(r: Result, given: StepsInput, day: date) -> dict:
    """What the journal needs to keep it as an idea. It is never more than an idea."""
    why = f"Five steps for a dividend share, {given.aim}: {r.verdict}. " + "; ".join(r.why)
    price = {"planned_entry": round(r.target, 2)} if r.target else {}
    return {"symbol": r.paper.symbol, "market": given.market, "kind": "dividend",
            "statement": why[:4000], "source": "five steps for a dividend share",
            "source_day": str(day), "sector": r.paper.known.sector or "", **price}  # fmt: skip


def _tables(results: list[Result], missing: dict[str, str], money: str) -> list[Table]:
    def two(value: float | None) -> float | None:
        return None if value is None else round(value, 2)

    buys = [r for r in results if r.target and r.verdict != steps.FAILS]
    return [
        Table(title="Result", columns=["Symbol", "Result", "Why", "Look this up first"],
              rows=[[r.paper.symbol, r.verdict, "; ".join(r.why), "; ".join(r.open)]
                    for r in results]),
        Table(title="Figures behind it",
              columns=["Symbol", "Price", "Yield now", "Usual yield", "Paid out of profit",
                       "Paid out of free cash", "Price to earnings", "Price to book"],
              units=["", money, "%", "%", "%", "%", "x", "x"],
              rows=[[r.paper.symbol, two(r.paper.price), two(r.current), two(r.usual),
                     two(r.of_profit), two(r.of_cash), two(r.earnings), two(r.book)]
                    for r in results]),
        Table(title="Price at which the yield is high enough",
              columns=["Symbol", "Buy below", "Price now", "Has to fall", "State"],
              units=["", money, money, "%", ""],
              rows=[[r.paper.symbol, two(r.target), two(r.paper.price), two(_gap(r)), _state(r)]
                    for r in buys]),
        Table(title="No result for these", columns=["Symbol", "Why"],
              rows=[[s, w] for s, w in sorted(missing.items())]),
    ]  # fmt: skip


def _gap(r: Result) -> float:
    return max(0.0, (1 - r.target / r.paper.price) * 100) if r.target else 0.0


def _state(r: Result) -> str:
    if r.verdict not in (steps.CLEAN, steps.CAUTION):
        return "do not buy before the open points are clear"
    return "reached" if _gap(r) == 0 else "not reached"


def _notes(given: StepsInput, results: list[Result]) -> list[str]:
    good = [r for r in results if r.verdict in (steps.CLEAN, steps.CAUTION)]
    same = Counter(r.paper.known.sector for r in good)
    many = [s for s, n in same.items() if s and n >= SAME_SECTOR]
    shown = " / ".join(f"{p}%" for p in PARTS)
    return [
        "The usual yield is the average of 60 month-ends, each the dividends of one year over the "
        "price of that day. It needs 54 of them.",
        f"Buy below is the price at which the yield is {float(given.above_usual):g} points above "
        "its usual one.",
        f"The method buys in three parts, {shown}, and reads the news before each of them.",
        "Profit is the reported one. Whether one-time gains are in it only the annual report "
        "says, so without your word a share gets no further than a closer look.",
        "Price to earnings and price to book are shown. The method has no fixed limit for them "
        "outside Japan.",
        *(["Banks and other finance companies need their capital and bad loans checked, which "
           "this page does not do."] if any(r.paper.group == "finance" for r in results) else []),
        *([f"At least {SAME_SECTOR} of them are in one sector ({', '.join(many)}), so they can "
           "fall together."] if many else []),
        *dict.fromkeys(n for r in results for n in r.paper.notes),
    ]  # fmt: skip

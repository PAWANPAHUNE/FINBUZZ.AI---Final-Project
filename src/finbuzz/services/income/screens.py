"""Three lists of dividend shares: growers, cheap payers, and growers that have fallen."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Annotated

from pydantic import Field

from finbuzz.services.income import judge
from finbuzz.services.income.judge import Judged
from finbuzz.services.income.paper import (
    MOST,
    SERVICE,
    SPECIALS,
    SPECIALS_HELP,
    Paper,
    read_many,
    universe,
)  # fmt: skip
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, MONEY, Market
from finbuzz.services.rows import lines
from finbuzz.services.saving import local_day

Pct = Annotated[float, Field(ge=0, le=100)]
SHARES = Field([], max_length=MOST, description="Symbols, one on each line. Or name an index below")
INDEX = Field("", max_length=40, description="All members of an index, such as NIFTY50")
AGE = {"IN": 400, "US": 180}
TITLES = {
    "dividend_growth": ("Dividend growth a year", "%"), "dividend_yield": ("Yield", "%"),
    "days_since_dividend": ("Days since the last one", "days"), "rsi": ("RSI", ""),
    "price_to_earnings": ("Price to earnings", "x"), "price_to_book": ("Price to book", "x"),
    "payout": ("Paid out of profit", "%"), "payout_of_free_cash": ("Paid out of free cash", "%"),
    "debt_to_equity": ("Debt to equity", "x"), "return_on_equity": ("Return on equity", "%"),
}  # fmt: skip


class ScreenInput(Given):
    symbols: list[str] = SHARES
    index: str = INDEX
    market: Market = MARKET
    on: date | None = Field(None, description="A past day, as 2026-06-30. Left out, today")
    specials: SPECIALS = lines(SPECIALS_HELP)


class RankInput(ScreenInput):
    least_growth: Pct = Field(5, description="Least growth of the dividend a year, in percent")
    least_yield: Pct = Field(0.5, description="Least yield of the last whole year, in percent")
    most_days: int | None = Field(
        None, ge=30, le=1000, description="Most days since the last dividend. Left out: 180 for "
        "the United States, 400 for India, where many companies pay once a year"
    )  # fmt: skip
    most_shares: int = Field(10, ge=1, le=30, description="Most shares in the list, equal in size")


class ValueInput(ScreenInput):
    least_yield: Pct = Field(3, description="Least dividend yield, in percent")
    least_growth: Pct = Field(4, description="Least growth of the dividend a year, in percent")
    most_pe: float = Field(20, gt=0, le=500, description="Highest price to earnings")
    most_pb: float = Field(2, gt=0, le=100, description="Highest price to book")


class PullbackInput(ScreenInput):
    least_yield: Pct = Field(1.5, description="Least dividend yield, in percent")
    least_growth: Pct = Field(12, description="Least growth of the dividend a year, in percent")
    most_rsi: Pct = Field(40, description="Highest RSI over 14 days that counts as a pullback")


EXAMPLE = {"symbols": ["INFY", "TCS", "HCLTECH"]}


@capability(
    id="income.growth_rank", service=SERVICE, title="Dividend growers in order",
    does="Up to ten shares whose dividend grew every year, by growth, with the reason for each "
    "one left out and the money that stays in cash", items=("skill:dividend-growth-ranker",),
    example=EXAMPLE, slow=True,
)  # fmt: skip
def growth_rank(ctx: Context, given: RankInput) -> Answer:
    days = given.most_days or AGE[given.market]
    judged, missing, day = _all(ctx, given, lambda p: judge.rank(
        p, given.least_growth, given.least_yield, days), figures=False)  # fmt: skip
    judged.sort(key=lambda j: (-j.score, j.paper.symbol))
    passed = [j for j in judged if j.state == "passed"]
    chosen = passed[: given.most_shares]
    cash = 100 * (1 - len(chosen) / given.most_shares)
    each = 100 / given.most_shares
    columns = ["dividend_growth", "dividend_yield", "days_since_dividend"]
    made = _answer(
        given, judged, missing, day, columns, chosen,
        f"{len(chosen)} of {len(judged) + len(missing)} shares are in the list; "
        f"{len(passed)} pass every rule.",
        [Fact(label="Stays in cash", value=round(cash, 2), unit="%",
              how="places that no share fills")],
        ["Every share in the list gets the same size. The rule asks for four whole years of "
         "dividends without a fall and a payment before them.",
         "It looks at dividends only, not at profit, debt or price. A bank is left out by the "
         "rule, not because it is bad."],
    )  # fmt: skip
    made.tables[0].columns.append("Share of the list")
    made.tables[0].units.append("%")
    for row in made.tables[0].rows:
        row.append(round(each, 2))
    made.data["cash"] = round(cash, 2)
    return made


@capability(
    id="income.value_screen", service=SERVICE, title="Cheap dividend shares",
    does="Shares with a high yield, a growing dividend and a low price for their profit, in order "
    "of a score up to 100", items=("skill:value-dividend-screener",), example=EXAMPLE, slow=True,
)  # fmt: skip
def value_screen(ctx: Context, given: ValueInput) -> Answer:
    judged, missing, day = _all(ctx, given, lambda p: judge.value(
        p, given.least_yield, given.least_growth, given.most_pe, given.most_pb))  # fmt: skip
    passed = [j for j in judged if j.state == "passed"]
    low = [j for j in passed if j.values["rsi"] is not None and j.values["rsi"] <= 40]
    order = sorted(low, key=lambda j: -j.score) if low else sorted(
        passed, key=lambda j: (j.values["rsi"] or 100, -j.score)
    )  # fmt: skip
    rest = sorted((j for j in passed if j not in order), key=lambda j: -j.score)
    say = (
        "The list holds those whose price fell lately (RSI up to 40), best score first."
        if low
        else "None of them fell lately (RSI up to 40), so the one with the lowest RSI stands first."
    )
    made = _answer(
        given, judged, missing, day,
        ["dividend_yield", "dividend_growth", "price_to_earnings", "price_to_book", "payout",
         "payout_of_free_cash", "rsi"], order,
        f"{len(passed)} of {len(judged) + len(missing)} shares pass every rule."
        + (f" {len(low)} of them fell lately and stand in the list; the others stand below it."
           if rest else ""), [],
        [*([say] if passed else []), "The score counts growth, steadiness, cover by profit and "
         "free cash, debt and quality. It is a rule of thumb and says nothing about the future."],
    )  # fmt: skip
    made.tables.insert(1, Table(
        title="Pass every rule, but did not fall lately",
        columns=["Symbol", "Name", "Score", "RSI"],
        rows=[[j.paper.symbol, j.paper.known.name, round(j.score, 1), j.values["rsi"]]
              for j in rest],
    ))  # fmt: skip
    made.data["not_fallen"] = [_row(j) for j in rest]
    return made


@capability(
    id="income.pullback_screen", service=SERVICE, title="Dividend growers that have fallen",
    does="Shares whose dividend grows fast and whose price fell lately, in order of a score up "
    "to 100", items=("skill:dividend-growth-pullback-screener",), example=EXAMPLE, slow=True,
)  # fmt: skip
def pullback_screen(ctx: Context, given: PullbackInput) -> Answer:
    judged, missing, day = _all(ctx, given, lambda p: judge.pullback(
        p, given.least_yield, given.least_growth, given.most_rsi))  # fmt: skip
    passed = sorted((j for j in judged if j.state == "passed"), key=lambda j: -j.score)
    return _answer(
        given, judged, missing, day,
        ["dividend_yield", "dividend_growth", "rsi", "return_on_equity", "debt_to_equity",
         "price_to_earnings"], passed,
        f"{len(passed)} of {len(judged) + len(missing)} shares pass every rule.", [],
        ["A price that fell can fall further. The rule does not know why it fell."],
    )  # fmt: skip


def _all(
    ctx: Context, given: ScreenInput, rule: Callable[[Paper], Judged], *, figures: bool = True
) -> tuple[list[Judged], dict[str, str], date]:
    today = local_day(given.market)
    day = given.on or today
    if day > today:
        raise CannotDo("that day has not come yet")
    names = universe(ctx, given.symbols, given.index, day)
    papers, missing = read_many(ctx, names, given.market, day, given.specials, figures=figures)
    return [rule(p) for p in papers.values()], missing, day


def _row(j: Judged) -> dict:
    return {"symbol": j.paper.symbol, "score": round(j.score, 1), **j.values}


def _answer(
    given: ScreenInput, judged: list[Judged], missing: dict[str, str], day: date,
    columns: list[str], shown: list[Judged], headline: str, facts: list[Fact], notes: list[str],
) -> Answer:  # fmt: skip
    failed = [j for j in judged if j.state == "failed"]
    unknown = [j for j in judged if j.state == "unknown"]
    odd = [(j.paper, p) for j in judged for p in j.paper.odd]
    if unknown or missing:
        headline += f" {len(unknown) + len(missing)} could not be judged."
    if odd:
        some = sorted({p.symbol for p, _ in odd})
        headline += f" A dividend of {', '.join(some[:3])}{' and others' * (len(some) > 3)} looks "\
            "special and counts as a usual one here."  # fmt: skip
    money = MONEY[given.market]
    names = [TITLES[c][0] for c in columns]
    units = [TITLES[c][1] for c in columns]
    year = "April to March" if given.market == "IN" else "January to December"
    papers = [j.paper for j in judged]
    return Answer(
        headline=headline,
        facts=[Fact(label="Passed every rule", value=sum(j.state == "passed" for j in judged)),
               Fact(label="Failed a rule", value=len(failed)),
               Fact(label="Could not be judged", value=len(unknown) + len(missing)), *facts],
        tables=[
            Table(title="In the list", columns=["Symbol", "Name", "Score", *names],
                  units=["", "", "", *units],
                  rows=[[j.paper.symbol, j.paper.known.name, round(j.score, 1), *_cells(j, columns)]
                        for j in shown]),
            Table(title="Failed", columns=["Symbol", "Why"],
                  rows=[[j.paper.symbol, "; ".join(j.failed)] for j in failed]),
            Table(title="Could not be judged", columns=["Symbol", "Why"],
                  rows=[*([j.paper.symbol, "; ".join(j.unknown)] for j in unknown),
                        *([s, w] for s, w in sorted(missing.items()))]),
            Table(title="Dividends that may be special",
                  columns=["Symbol", "Ex-day", "For one share"], units=["", "", money],
                  rows=[[p.symbol, d.day, round(float(d.amount), 4)] for p, d in odd]),
        ],
        notes=[
            f"A year runs from {year}. A dividend counts on its ex-day, in today's shares.",
            *notes, *_about_specials(odd), *dict.fromkeys(n for p in papers for n in p.notes),
        ],
        data={"passed": [_row(j) for j in shown],
              "failed": {j.paper.symbol: j.failed for j in failed},
              "unknown": {**{j.paper.symbol: j.unknown for j in unknown}, **missing}},
        status="partial" if unknown or missing or odd else "ok",
        reason_code="not_all_judged" if unknown or missing else "special_unclear" if odd else "",
        output_class="security_opinion", as_of=min([p.price_day for p in papers], default=day),
        market=given.market,
    )  # fmt: skip


def _cells(j: Judged, columns: list[str]) -> list:
    return [None if (v := j.values.get(c)) is None else round(v, 2) for c in columns]


def _about_specials(odd: list) -> list[str]:
    said = ["The data does not mark special dividends. All count as ordinary unless you name them."]
    if odd:
        said.append("Some payments look special, see the table. If one is, name it under specials "
                    "and run this again: yield and growth change.")  # fmt: skip
    return said

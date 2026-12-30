"""The rules of the three dividend screens. Each gives a verdict on one share, with every reason.

The limits come from `dividend-growth-ranker`, `value-dividend-screener` and
`dividend-growth-pullback-screener` in tradermonty/claude-trading-skills. What cannot be checked is
"unknown" and never counts as passed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction

import pandas as pd

from finbuzz.finance import dividends as dv
from finbuzz.finance.indicators import rsi
from finbuzz.services.income.paper import Paper

RSI_CLOSES = 30
"""The originals work out the index from the last 30 closes only."""
HOLDS = Fraction(5, 100)
NO_BALANCE = {
    "finance": "a bank, insurer or finance company: debt and cash limits mean nothing for it",
    "trust": "a REIT or InvIT: it is judged by what it pays out, not by profit and debt limits",
    "": "nobody says what the company does, so it may be a bank",
}


@dataclass
class Judged:
    paper: Paper
    failed: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    values: dict[str, float | str | bool | None] = field(default_factory=dict)
    score: float = 0

    @property
    def state(self) -> str:
        return "failed" if self.failed else "unknown" if self.unknown else "passed"

    def need(self, name: str, fits: Callable[[float], bool], says: str) -> None:
        """A rule on a value: the value may be missing, wrong or right."""
        value = self.values.get(name)
        if value is None:
            self.unknown.append(f"{name.replace('_', ' ')} is not known")
        elif not fits(value):
            self.failed.append(says)


LATELY = {
    "cut": "its last dividends are more than 5% lower than those of the year before",
    "late": "a dividend that came the year before is overdue: it was not paid, or the data misses "
    "it",
    "less": "it paid less in the last 12 months than in the 12 before: it was cut, one was "
    "special, or more is still to come",
}
"""Whole years do not show what happened since the last one ended."""


def full_years(paper: Paper, count: int) -> list[Fraction] | None:
    """Dividends of the last `count` whole years, oldest first. None when one had no payment."""
    wanted = list(paper.by_year().values())[-count:]
    return wanted if len(wanted) == count and all(wanted) else None


def _since_then(made: Judged) -> None:
    state = made.paper.lately()
    if state == "cut":
        made.failed.append(LATELY[state])
    elif state != "fine":
        made.unknown.append(LATELY[state])


def rank(paper: Paper, least_growth: float, least_yield: float, most_days: int) -> Judged:
    """dividend-growth-ranker, rules G1."""
    made = Judged(paper)
    if paper.group == "finance":
        made.failed.append("a finance or insurance company, which this rule leaves out")
    elif not paper.group:
        made.unknown.append(NO_BALANCE[""])
    if paper.paid is None:
        made.unknown.append("its dividends are not known")
        return made
    if not paper.paid:
        made.failed.append("it paid no dividend in these years")
        return made
    first = dv.year_of(paper.day, paper.first_month) - 4
    if not any(dv.year_of(p.day, paper.first_month) < first for p in paper.paid):
        made.unknown.append("no payment before the first year, so that year may not be whole")
    since = (paper.day - paper.paid[-1].day).days
    if since > most_days:
        made.failed.append(f"the last dividend is more than {most_days} days old")
    made.values["days_since_dividend"] = since
    _since_then(made)
    years = full_years(paper, 4)
    if years is None:
        made.unknown.append("the data does not have a dividend in each of the last four whole "
                            "years")  # fmt: skip
        return made
    made.values["dividend_growth"] = dv.growth(years[0], years[-1], 3)
    made.values["dividend_yield"] = float(years[-1]) / paper.price * 100
    made.need("dividend_growth", lambda v: v >= least_growth - 1e-8,
              f"the dividend grew less than {least_growth:g}% a year")  # fmt: skip
    made.need("dividend_yield", lambda v: v >= least_yield - 1e-8,
              f"the yield is below {least_yield:g}%")  # fmt: skip
    if any(dv.fell(a, b) for a, b in zip(years, years[1:], strict=False)):
        made.failed.append("the dividend of one year was lower than the year before")
    made.score = made.values["dividend_growth"]
    return made


# What both screens with a score need


def _common(made: Judged, years: list[Fraction] | None) -> None:
    paper, values = made.paper, made.values
    if paper.paid:
        _since_then(made)
    values["dividend_growth"] = values["dividend_yield"] = None
    if years:
        values["dividend_growth"] = dv.growth(years[0], years[-1], 3)
        values["dividend_yield"] = float(years[-1]) / paper.price * 100
        values["dividend_held"] = not any(
            dv.fell(a, b, HOLDS) for a, b in zip(years, years[1:], strict=False)
        )
    closes = pd.Series([c for _, c in paper.closes[-RSI_CLOSES:]])
    last = rsi(closes).iloc[-1] if len(closes) >= 20 else None
    values["rsi"] = None if last is None or pd.isna(last) else round(float(last), 2)
    values["revenue_growth"] = _growth(paper, lambda back: paper.figure("revenue", back))
    values["profit_growth"] = _growth(paper, lambda back: per_share(paper, back))
    values |= _money(paper)


def per_share(paper: Paper, back: int = 0) -> float | None:
    profit, shares = paper.figure("net_profit", back), paper.figure("shares", back)
    return None if profit is None or not shares else profit / shares


def _growth(paper: Paper, value: Callable[[int], float | None]) -> float | None:
    first, last = value(3), value(0)
    if first is None or last is None or first <= 0 or last <= 0:
        return None
    return dv.growth(first, last, 3)


def _ratio(above: float | None, below: float | None) -> float | None:
    return None if above is None or below is None or below <= 0 else above / below


def _money(paper: Paper) -> dict[str, float | None]:
    get = paper.figure
    profit, equity, worth = get("net_profit"), get("equity"), paper.worth()
    share = {
        "return_on_equity": _ratio(profit, equity), "profit_margin": _ratio(profit, get("revenue"))
    }  # fmt: skip
    return {
        "price_to_earnings": _ratio(worth, profit), "price_to_book": _ratio(worth, equity),
        "debt_to_equity": _ratio(get("total_debt"), equity),
        "current_ratio": _ratio(get("current_assets"), get("current_liabilities")),
        **{n: None if v is None else v * 100 for n, v in share.items()}, **payout(paper),
    }  # fmt: skip


def payout(paper: Paper, back: int = 0) -> dict[str, float | None]:
    """Dividends of the year against profit and against free cash, in percent."""
    paid, spent = paper.figure("dividends_paid", back), paper.figure("capex", back)
    cash, profit = paper.figure("operating_cash_flow", back), paper.figure("net_profit", back)
    free = None if cash is None or spent is None else cash - abs(spent)
    of_profit, of_cash = (
        None if paid is None or base is None or base <= 0 else abs(paid) / base * 100
        for base in (profit, free)
    )
    return {"payout": of_profit, "payout_of_free_cash": of_cash, "free_cash": free}


def _covered(values: dict) -> bool:
    of_profit, of_cash = values["payout"], values["payout_of_free_cash"]
    return bool(of_profit and of_cash and of_profit < 80 and of_cash < 100)


def _healthy(made: Judged) -> bool:
    """Debt below twice the equity, and more current assets than liabilities."""
    debt, current = made.values["debt_to_equity"], made.values["current_ratio"]
    return debt is not None and current is not None and debt < 2 and current > 1


# value-dividend-screener


def rounds(paper: Paper, count: int = 4) -> list[Fraction] | None:
    """Dividends of the last `count` rounds of payments, or of whole years without a rhythm."""
    paid = paper.paid or []
    n = dv.rhythm(paid, count)
    if not n or len(paid) < n * count or paper.lately() == "late":
        return full_years(paper, count)
    recent = paid[-n * count :]
    return [sum((p.amount for p in recent[i : i + n]), Fraction(0))
            for i in range(0, n * count, n)]  # fmt: skip


def value(paper: Paper, least_yield: float, least_growth: float, most_pe: float, most_pb: float
          ) -> Judged:  # fmt: skip
    made = Judged(paper)
    _common(made, rounds(paper))
    values = made.values
    if paper.no_worth:
        made.unknown.append(paper.no_worth)
    made.need("dividend_yield", lambda v: v >= least_yield, f"the yield is below {least_yield:g}%")
    made.need("dividend_growth", lambda v: v >= least_growth,
              f"the dividend grew less than {least_growth:g}% a year")  # fmt: skip
    made.need("price_to_earnings", lambda v: v <= most_pe,
              f"price to earnings is above {most_pe:g}")  # fmt: skip
    made.need("price_to_book", lambda v: v <= most_pb, f"price to book is above {most_pb:g}")
    for name, says in (("revenue", "revenue"), ("profit", "profit for one share")):
        get = per_share if name == "profit" else lambda p, back: p.figure("revenue", back)
        rises = _rises([get(paper, back) for back in (3, 2, 1, 0)])
        if rises is None:
            made.unknown.append(f"{says} of four years is not known")
        elif not rises:
            made.failed.append(f"{says} did not rise over three years")
    steady = _steadiness(list(paper.by_year().values()))
    values["steadiness"], swing, grown = steady
    if swing is not None and swing > 100 and grown < 3:
        made.failed.append("the dividend moves too much from year to year")
    if paper.group != "company":
        made.unknown.append(NO_BALANCE[paper.group])
    made.score = _value_score(made)
    return made


def _rises(values: list[float | None]) -> bool | None:
    """Higher at the end than at the start, with at most one fall between."""
    if any(v is None for v in values):
        return None
    falls = sum(b < a for a, b in zip(values, values[1:], strict=False))  # type: ignore[operator]
    return values[0] < values[-1] and falls <= 1  # type: ignore[operator]


def _steadiness(sums: list[Fraction]) -> tuple[float, float | None, int]:
    """Points up to 100, the spread of the yearly dividends in percent, and years without a cut."""
    if len(sums) < 3:
        return 0, None, 0
    spread = round(float((max(sums) - min(sums)) / (sum(sums) / len(sums))) * 100, 1)
    grown = 0
    for a, b in zip(sums, sums[1:], strict=False):
        grown = 0 if dv.fell(a, b, HOLDS) else grown + 1
    points = 40 if spread < 50 else max(0, 40 - spread * 0.4) if spread < 100 else 0
    points += 30 if grown >= 2 and sums[-1] > sums[0] else 0
    return round(points + min(grown * 10, 30), 1), spread, grown


def _value_score(made: Judged) -> float:
    v = made.values
    quality = sum(
        min((v[name] or 0) / full * 50, 50)  # type: ignore[operator]
        for name, full in (("return_on_equity", 20), ("profit_margin", 15))
    )
    points = min((v["dividend_growth"] or 0) / 10 * 15, 15) + v["steadiness"] * 0.2
    points += min((v["revenue_growth"] or 0) / 10 * 10, 10)
    points += min((v["profit_growth"] or 0) / 15 * 10, 10)
    points += (10 if _covered(v) else 0) + (10 if _healthy(made) else 0) + round(quality, 1) * 0.25
    return round(points, 1)


# dividend-growth-pullback-screener


def pullback(paper: Paper, least_yield: float, least_growth: float, most_rsi: float) -> Judged:
    made = Judged(paper)
    _common(made, full_years(paper, 4))
    made.need("dividend_yield", lambda v: v >= least_yield, f"the yield is below {least_yield:g}%")
    made.need("dividend_growth", lambda v: v >= least_growth,
              f"the dividend grew less than {least_growth:g}% a year")  # fmt: skip
    made.need("rsi", lambda v: v <= most_rsi, f"no pullback: its RSI is above {most_rsi:g}")
    for name in ("revenue_growth", "profit_growth"):
        made.need(name, lambda v: v >= 0, f"{name.replace('_', ' ')} is negative")
    if paper.group == "company":
        made.need("debt_to_equity", lambda v: v < 2, "debt is twice its equity or more")
        made.need("current_ratio", lambda v: v > 1, "current debts are higher than current assets")
    else:
        made.unknown.append(NO_BALANCE[paper.group])
    made.score = _pullback_score(made.values)
    return made


def _pullback_score(v: dict) -> float:
    points = _step(v["dividend_growth"], ((20, 40), (15, 35), (12, 30)), 20)
    points += 5 if v.get("dividend_held") else 0
    points += _step(v["return_on_equity"], ((20, 12), (15, 10), (10, 7)), 3)
    points += _step(v["profit_margin"], ((20, 10), (15, 8), (10, 6)), 3)
    points += _under(v["debt_to_equity"], ((0.5, 8), (1, 6), (2, 3)), 0)
    points += _under(v["rsi"], ((25, 20), (30, 18), (35, 15), (40, 12)), 5, or_equal=True)
    points += _under(v["price_to_earnings"], ((15, 5), (25, 3)), 0)
    points += _under(v["price_to_book"], ((3, 5), (5, 3)), 0)
    return min(points, 100)


def _step(value: float | None, steps: tuple, otherwise: int) -> int:
    return next((p for least, p in steps if value is not None and value >= least), otherwise)


def _under(value: float | None, steps: tuple, otherwise: int, *, or_equal: bool = False) -> int:
    if value is None:
        return otherwise
    return next((p for most, p in steps if value < most or (or_equal and value == most)), otherwise)

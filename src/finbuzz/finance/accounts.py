"""Known scores of the accounts of a company. A test whose figure is missing has no result.

Sources: Piotroski, "Value Investing" (2000); Altman, the Z''-score for companies that are not
manufacturers and for emerging markets (1995); Beneish, "The Detection of Earnings Manipulation"
(1999), the model with eight variables. None of them was made for banks or insurers.

A year is a dict of figures by the names of Finbuzz, such as {"revenue": 5e9}. Shares must already
be corrected for splits and bonuses.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

Year = Mapping[str, float]
ALTMAN_SAFE, ALTMAN_DISTRESS = 2.6, 1.1
BENEISH_LINE = -1.78
"""Above it, the model of 1999 sees a likeness to companies that dressed up their profit."""


@dataclass(frozen=True)
class Test:
    name: str
    passed: bool | None
    """None: it could not be done."""
    now: float | None = None
    last: float | None = None
    missing: tuple[str, ...] = ()
    unit: str = "%"
    """Of the two figures: "%" for a fraction, "x" for a multiple, or "shares"."""


@dataclass(frozen=True)
class Score:
    value: float | None
    parts: tuple[tuple[str, float], ...] = ()
    missing: tuple[str, ...] = ()


class _Lacks(Exception):
    pass


class _Year:
    """Notes which figures were missing instead of taking them as zero."""

    def __init__(self, held: Year, when: str) -> None:
        self.held, self.when = held, when

    def __getitem__(self, name: str) -> float:
        if (value := self.held.get(name)) is None:
            raise _Lacks(f"{name} {self.when}".replace("_", " ").strip())
        return value


def _over(top: float, bottom: float, name: str) -> float:
    if bottom <= 0:
        raise _Lacks(f"a {name} above zero")
    return top / bottom


def piotroski(now: Year, last: Year, before: Year) -> list[Test]:
    """Nine tests of this year against the last one. `before` gives the assets a year earlier."""
    a, b, c = _Year(now, "this year"), _Year(last, "last year"), _Year(before, "two years ago")

    def assets(y: _Year) -> float:
        return y["total_assets"]

    def roa(y: _Year, start: _Year) -> float:
        return _over(y["net_profit"], assets(start), "total of assets")

    def debt(y: _Year, start: _Year) -> float:
        return _over(y["long_term_debt"], (assets(y) + assets(start)) / 2, "total of assets")

    def current(y: _Year) -> float:
        return _over(y["current_assets"], y["current_liabilities"], "sum of current liabilities")

    def margin(y: _Year) -> float:
        return _over(y["gross_profit"], y["revenue"], "revenue")

    def turnover(y: _Year, start: _Year) -> float:
        return _over(y["revenue"], assets(start), "total of assets")

    def cash(y: _Year, start: _Year) -> float:
        return _over(y["operating_cash_flow"], assets(start), "total of assets")

    return [
        _test("Profit on assets is above zero", lambda: (roa(a, b), None), lambda x, _: x > 0),
        _test("Cash from the business is above zero", lambda: (cash(a, b), None),
              lambda x, _: x > 0),
        _test("Profit on assets rose", lambda: (roa(a, b), roa(b, c)), lambda x, y: x > y),
        _test("More cash than profit", lambda: (cash(a, b), roa(a, b)), lambda x, y: x > y),
        _test("Long-term debt fell against assets", lambda: (debt(a, b), debt(b, c)),
              lambda x, y: x < y or x == y == 0),
        _test("Current ratio rose", lambda: (current(a), current(b)), lambda x, y: x > y,
              "x"),
        # A few shares for employees are left out of account: half a percent.
        _test("No new shares", lambda: (a["shares"], b["shares"]), lambda x, y: x <= y * 1.005,
              "shares"),
        _test("Gross margin rose", lambda: (margin(a), margin(b)), lambda x, y: x > y),
        _test("Sales on assets rose", lambda: (turnover(a, b), turnover(b, c)),
              lambda x, y: x > y),
    ]  # fmt: skip


def _test(
    name: str, values: Callable, rule: Callable[[float, float], bool], unit: str = "%"
) -> Test:  # fmt: skip
    try:
        now, last = values()
    except _Lacks as lost:
        return Test(name, None, missing=(str(lost),), unit=unit)
    return Test(name, rule(now, last), now, last, unit=unit)


def altman(now: Year) -> Score:
    """Z'' = 6.56 working capital + 3.26 kept profit + 6.72 EBIT, each on assets, + 1.05 equity on
    liabilities. Above 2.6 is the safe zone, below 1.1 the zone of distress."""
    y = _Year(now, "")
    try:
        assets = y["total_assets"]
        parts = (
            ("Working capital on assets", 6.56 * _over(
                y["current_assets"] - y["current_liabilities"], assets, "total of assets")),
            ("Kept profit on assets", 3.26 * _over(y["retained_earnings"], assets, "assets")),
            ("EBIT on assets", 6.72 * _over(y["ebit"], assets, "assets")),
            ("Equity on liabilities", 1.05 * _over(y["equity"], y["total_liabilities"],
                                                  "total of liabilities")),
        )  # fmt: skip
    except _Lacks:
        return Score(None, missing=_missing(now, (
            "total_assets", "current_assets", "current_liabilities", "retained_earnings", "ebit",
            "equity", "total_liabilities",
        )))  # fmt: skip
    return Score(sum(v for _, v in parts), parts)


def zone(value: float) -> str:
    if value > ALTMAN_SAFE:
        return "safe"
    return "distress" if value < ALTMAN_DISTRESS else "grey"


_BENEISH = (
    "receivables", "revenue", "gross_profit", "current_assets", "net_ppe", "total_assets",
    "depreciation", "sga", "long_term_debt", "current_liabilities",
)  # fmt: skip


def beneish(now: Year, last: Year) -> Score:
    """The eight variables of 1999, each this year against the last."""
    a, b = _Year(now, "this year"), _Year(last, "last year")

    def against(of: Callable[[_Year], float], name: str) -> float:
        return _over(of(a), of(b), name)

    def margin(y: _Year) -> float:
        return _over(y["gross_profit"], y["revenue"], "revenue")

    def soft(y: _Year) -> float:
        return 1 - _over(y["current_assets"] + y["net_ppe"], y["total_assets"], "total of assets")

    def wear(y: _Year) -> float:
        return _over(y["depreciation"], y["depreciation"] + y["net_ppe"], "sum of plant")

    def debt(y: _Year) -> float:
        return _over(y["long_term_debt"] + y["current_liabilities"], y["total_assets"], "assets")

    try:
        parts = (
            ("Receivables on sales", 0.920 * against(
                lambda y: _over(y["receivables"], y["revenue"], "revenue"), "receivables")),
            # The old margin over the new one: above 1 when the margin got worse.
            ("Gross margin", 0.528 * _over(margin(b), margin(a), "gross margin")),
            ("Soft assets", 0.404 * against(soft, "share of soft assets")),
            ("Sales growth", 0.892 * against(lambda y: y["revenue"], "revenue")),
            ("Depreciation", 0.115 * _over(wear(b), wear(a), "depreciation")),
            ("Selling and office costs", -0.172 * against(
                lambda y: _over(y["sga"], y["revenue"], "revenue"), "selling cost")),
            ("Profit without cash", 4.679 * _over(
                a["net_profit"] - a["operating_cash_flow"], a["total_assets"], "assets")),
            ("Debt on assets", -0.327 * against(debt, "debt")),
        )  # fmt: skip
    except _Lacks as lost:
        gone = _missing(now, (*_BENEISH, "net_profit", "operating_cash_flow"), "this year")
        gone += _missing(last, _BENEISH, "last year")
        return Score(None, missing=gone or (str(lost),))
    return Score(-4.84 + sum(v for _, v in parts), parts)


def _missing(held: Year, names: Sequence[str], when: str = "") -> tuple[str, ...]:
    return tuple(f"{n} {when}".replace("_", " ").strip() for n in names if held.get(n) is None)


def signs(years: Sequence[Year]) -> list[Test]:
    """Simple signs to look closer at, oldest year first. `passed` False means the sign is there."""
    now = _Year(years[-1] if years else {}, "this year")
    last = _Year(years[-2] if len(years) > 1 else {}, "last year")
    run = [_Year(y, "in one of the last three years") for y in years[-3:]]

    def grew(name: str) -> float:
        return _over(now[name], last[name], name.replace("_", " ")) - 1

    def cash_of_profit() -> tuple[float, None]:
        if len(run) < 3:
            raise _Lacks("three years")
        profit = sum(y["net_profit"] for y in run)
        cash = sum(y["operating_cash_flow"] for y in run)
        return _over(cash, profit, "profit in three years"), None

    def margins() -> tuple[float, float]:
        return tuple(_over(y["ebit"], y["revenue"], "revenue") for y in (now, last))

    return [
        _test("Profit of three years came in as cash", cash_of_profit, lambda x, _: x >= 0.8),
        _test("Receivables did not grow much faster than sales",
              lambda: (grew("receivables"), grew("revenue")), lambda x, y: x <= y + 0.10),
        _test("Inventory did not grow much faster than sales",
              lambda: (grew("inventory"), grew("revenue")), lambda x, y: x <= y + 0.10),
        _test("The margin did not jump", margins, lambda x, y: abs(x - y) <= 0.05),
        _test("Debt did not grow much faster than sales",
              lambda: (grew("total_debt"), grew("revenue")), lambda x, y: x <= y + 0.25),
        _test("Profit pays the interest three times",
              lambda: (_over(now["ebit"], abs(now["interest_expense"]), "interest"), None),
              lambda x, _: x >= 3, "x"),
    ]  # fmt: skip

"""Rates on RBI's front page: policy rates, reserve ratios, bond yields, bills, reference rates."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.adapters.tables import read_tables
from finbuzz.data.found import Ask, FigureRow, Found, broken
from finbuzz.data.outside import Outside

RATES = {
    "Policy Repo Rate": "in.rbi_repo", "Standing Deposit Facility Rate": "in.rbi_deposit",
    "Marginal Standing Facility Rate": "in.rbi_lending", "Bank Rate": "in.rbi_bank_rate",
    "CRR": "in.crr", "SLR": "in.slr",
}  # fmt: skip
BILLS = {"91 day T-bills": "in.bill_91d", "182 day T-bills": "in.bill_182d",
         "364 day T-bills": "in.bill_364d"}  # fmt: skip
MONEY = {"INR / 1 USD": "in.reference_usd", "INR / 1 EUR": "in.reference_eur",
         "INR / 1 GBP": "in.reference_gbp", "INR / 100 JPY": "in.reference_jpy100"}  # fmt: skip
CALL = ("in.call_low", "in.call_high")
TEN = ("in.10y", "in.10y_coupon", "in.10y_year")
"""The yield, and which bond it is of."""
SERIES = (*RATES.values(), *BILLS.values(), *MONEY.values(), *CALL, *TEN)
MOST_YEARS_OFF = 1.6
"""A bond that ends in nine or eleven years still says what ten years cost."""
_BOND = re.compile(r"^(\d{1,2}\.\d{2})% GS (\d{4})$")
_VALUE = re.compile(r"^:\s*(\d+(?:\.\d+)?)\s*%?\s*([#*]?)$")
_RANGE = re.compile(r"^:\s*(\d+\.\d+)%\s*-\s*(\d+\.\d+)%\s*\*?$")
_DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"
_BONDS_DAY = re.compile(rf"#\s*as on\s+{_DATE}")
_CALL_DAY = re.compile(rf"\*\s*as on\s+{_DATE}")
_MONEY_DAY = re.compile(rf"\(As at [\d.]+ ?[ap]m of {_DATE}\)")


@adapter("rbi_rates", "rates")
def rates(ask: Ask, web: Outside) -> Found:
    return Found(figures=read_rates(web.get("https://www.rbi.org.in/").text(), date.today()))


def read_rates(page: str, today: date) -> list[FigureRow]:
    """`today`: the day the page was read. A rate that names its day counts as known from the next
    one on, a rate without a day from the day it was read."""
    rows, text = read_tables(page)
    held = {r[0]: r[1] for r in reversed(rows) if len(r) == 2}
    found = _all(held, RATES, today, "%")
    if "in.rbi_repo" not in {name for name, *_ in found}:
        raise broken("the front page names no repo rate")
    # The page says of bills only "cut-off at the last auction", and names no day.
    found += _all(held, BILLS, today, "%")
    if at := _day(_BONDS_DAY, text):
        found += _ten(held, at)
    if (at := _day(_CALL_DAY, text)) and (match := _RANGE.match(held.get("Call Rates", ""))):
        found += [(n, at, float(v), "%") for n, v in zip(CALL, match.groups(), strict=True)]
    if at := _day(_MONEY_DAY, text):
        found += _all(held, MONEY, at, "INR")
    if any(at > today for _, at, *_ in found):
        raise broken("a rate is dated in the future")
    return [
        FigureRow(market="", subject=name, name=name, period="point", period_end=at, value=value,
                  unit=unit, known_on=min(at + timedelta(1), today), guessed=True)
        for name, at, value, unit in found
    ]  # fmt: skip


def _all(held: dict, names: dict[str, str], day: date, unit: str) -> list[tuple]:
    """A bill without an auction shows "-%": a gap, not zero."""
    return [
        (ours, day, float(match[1]), unit) for title, ours in names.items()
        if (match := _VALUE.match(held.get(title, "")))
    ]  # fmt: skip


def _ten(held: dict, day: date) -> list[tuple]:
    """The government bond that ends nearest to ten years from that day. The page names the year."""
    bonds = [
        (abs(int(name[2]) - day.year - 10), int(name[2]), float(name[1]), float(value[1]))
        for title, said in held.items()
        if (name := _BOND.match(title)) and (value := _VALUE.match(said))
    ]
    if not bonds or (best := min(bonds))[0] > MOST_YEARS_OFF:
        return []
    _, year, coupon, value = best
    return [("in.10y", day, value, "%"), ("in.10y_coupon", day, coupon, "%"),
            ("in.10y_year", day, float(year), "year")]  # fmt: skip


def _day(rule: re.Pattern[str], text: str) -> date | None:
    match = rule.search(text)
    return datetime.strptime(match[1], "%B %d, %Y").date() if match else None

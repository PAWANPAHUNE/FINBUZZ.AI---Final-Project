"""US company figures and filings from the SEC, with the exact day each was filed.

The SEC asks every program to say who it is. Without that setting this source stays off.
"""

from __future__ import annotations

import time
from datetime import date
from functools import lru_cache
from typing import NamedTuple

from finbuzz.data.adapters import adapter
from finbuzz.data.found import (
    Ask,
    EventRow,
    FigureRow,
    Found,
    InstrumentRow,
    broken,
    not_there,
)  # fmt: skip
from finbuzz.data.outside import Outside

# Our name -> the SEC's names. The first that has a period counts for it.
CONCEPTS: dict[str, tuple[str, ...]] = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"),
    "gross_profit": ("GrossProfit",),
    "ebit": ("OperatingIncomeLoss",),
    "depreciation": ("DepreciationDepletionAndAmortization",
                     "DepreciationAmortizationAndAccretionNet"),
    "interest_expense": ("InterestExpense",),
    "net_profit": ("NetIncomeLoss", "ProfitLoss"),
    "eps": ("EarningsPerShareBasic",),
    "eps_diluted": ("EarningsPerShareDiluted",),
    "total_assets": ("Assets",),
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "inventory": ("InventoryNet",),
    "receivables": ("AccountsReceivableNetCurrent",),
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "equity": ("StockholdersEquity",),
    "shares": ("CommonStockSharesOutstanding",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "dividends_per_share": ("CommonStockDividendsPerShareDeclared",),
    "long_term_debt": ("LongTermDebt", "LongTermDebtNoncurrent"),
}  # fmt: skip
# Days between start and end -> what the figure covers. Nine months fit none and are left out.
LENGTHS = ((80, 100, "quarter"), (170, 190, "half"), (350, 380, "year"))
YEARLY, QUARTERLY = ("10-K", "10-K/A", "20-F", "20-F/A", "40-F"), ("10-Q", "10-Q/A")
MOST_FILINGS = 300
LIST_SECONDS = 24 * 3600


class _Point(NamedTuple):
    filed: date
    value: float
    unit: str


@adapter("sec", "figures")
def figures(ask: Ask, web: Outside) -> Found:
    number, name = _company(web, ask.key)
    raw = _get(web, f"https://data.sec.gov/api/xbrl/companyfacts/CIK{number:010d}.json").json()
    company = InstrumentRow(symbol=ask.key, market="US", kind="share", name=name, currency="USD")
    return Found(figures=read_facts(raw, ask.key), instruments=[company])


@adapter("sec", "filings")
def filings(ask: Ask, web: Outside) -> Found:
    number, _ = _company(web, ask.key)
    raw = _get(web, f"https://data.sec.gov/submissions/CIK{number:010d}.json").json()
    return Found(events=read_filings(raw, ask.key, number))


def _get(web: Outside, address: str):
    return web.get(address, headers={"User-Agent": web.secret("sec_user_agent")})


def _company(web: Outside, symbol: str) -> tuple[int, str]:
    held = _companies(web, int(time.time() // LIST_SECONDS))
    if symbol.replace(".", "-") not in held:
        raise not_there(f"it has no company with the symbol {symbol}")
    return held[symbol.replace(".", "-")]


@lru_cache(maxsize=1)
def _companies(web: Outside, _: int) -> dict[str, tuple[int, str]]:
    raw = _get(web, "https://www.sec.gov/files/company_tickers.json").json()
    try:
        return {c["ticker"]: (int(c["cik_str"]), c["title"]) for c in raw.values()}
    except (KeyError, TypeError, AttributeError, ValueError):
        raise broken("the list of companies has another shape") from None


def read_facts(raw: dict, symbol: str) -> list[FigureRow]:
    try:
        facts = raw["facts"]["us-gaap"]
    except (KeyError, TypeError):
        raise not_there(f"{symbol} files no figures in the usual US form") from None
    found: list[FigureRow] = []
    for name, concepts in CONCEPTS.items():
        held: dict[tuple[str, date], list[_Point]] = {}
        for concept in concepts:
            if concept in facts:
                for key, points in _points(facts[concept]).items():
                    held.setdefault(key, points)
        for (period, end), points in held.items():
            found += [
                FigureRow(market="US", subject=symbol, name=name, period=period, period_end=end,
                          value=p.value, unit=p.unit, known_on=p.filed)
                for p in _versions(points)
            ]  # fmt: skip
    if not found:
        raise not_there(f"it has no company figures of {symbol}")
    return found + _ebitda(found)


def _points(concept: dict) -> dict[tuple[str, date], list[_Point]]:
    held: dict[tuple[str, date], list[_Point]] = {}
    try:
        for unit, points in concept["units"].items():
            if unit not in ("USD", "shares", "USD/shares"):
                continue
            for p in points:
                end = date.fromisoformat(p["end"])
                made = _Point(date.fromisoformat(p["filed"]), float(p["val"]),
                              "shares" if unit == "shares" else "USD")  # fmt: skip
                for period in _periods(p, end):
                    held.setdefault((period, end), []).append(made)
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise broken(f"a filed figure has lost a part ({type(error).__name__})") from None
    return held


def _periods(p: dict, end: date) -> tuple[str, ...]:
    """A balance has no start: in a yearly report it stands for the year and its last quarter."""
    if "start" in p:
        days = (end - date.fromisoformat(p["start"])).days
        return tuple(name for low, high, name in LENGTHS if low <= days <= high)
    if p["form"] in YEARLY:
        return ("year", "quarter")
    return ("quarter",) if p["form"] in QUARTERLY else ()


def _versions(points: list[_Point]) -> list[_Point]:
    """The first filing, and each later one that changed the value."""
    kept: list[_Point] = []
    for point in sorted(points, key=lambda p: p.filed):
        if not kept or point.value != kept[-1].value:
            kept.append(point)
    return kept


def _ebitda(rows: list[FigureRow]) -> list[FigureRow]:
    first: dict[tuple, FigureRow] = {}
    for row in rows:
        first.setdefault((row.name, row.period, row.period_end), row)
    made = []
    for (name, period, end), ebit in first.items():
        spread = first.get(("depreciation", period, end))
        if name == "ebit" and spread:
            made.append(
                ebit.model_copy(
                    update={
                        "name": "ebitda", "value": ebit.value + spread.value,
                        "known_on": max(ebit.known_on, spread.known_on),
                    }
                )
            )  # fmt: skip
    return made


def read_filings(raw: dict, symbol: str, number: int) -> list[EventRow]:
    try:
        recent = raw["filings"]["recent"]
        rows = zip(recent["form"], recent["filingDate"], recent["accessionNumber"],
                   recent["primaryDocument"], strict=True)  # fmt: skip
        return [
            EventRow(
                market="US", kind="filing", day=date.fromisoformat(filed), symbol=symbol,
                title=f"{form} filed", known_on=date.fromisoformat(filed),
                detail=f"https://www.sec.gov/Archives/edgar/data/{number}/"
                       f"{accession.replace('-', '')}/{document}",
            )
            for form, filed, accession, document in list(rows)[:MOST_FILINGS]
        ]  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"the list of filings has lost a part ({type(error).__name__})") from None

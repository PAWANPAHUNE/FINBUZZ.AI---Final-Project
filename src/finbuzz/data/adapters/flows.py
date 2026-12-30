"""What foreign investors bought and sold in India, as the depository NSDL counts it.

These are the confirmed trades custodians reported on a day, mostly those of the trading day
before. The exchange's own evening figure is provisional and is a different series.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.adapters.tables import inputs, read_tables
from finbuzz.data.found import Ask, FigureRow, Found, broken
from finbuzz.data.outside import Outside

PAGES = "https://www.fpi.nsdl.co.in/web/Reports"
EXCHANGE, PRIMARY, WHOLE = "stock exchange", "primary market & others", "sub-total"
DEBT = ("debt-general limit", "debt-vrr", "debt-far")
FUNDS = ("mutual funds", "aifs")
KINDS = frozenset({"equity", "hybrid", *DEBT, *FUNDS})
SERIES = (
    "in.fpi_equity_buy", "in.fpi_equity_sell", "in.fpi_equity_net", "in.fpi_equity_primary_net",
    "in.fpi_debt_net", "in.fpi_hybrid_net", "in.fpi_funds_net", "in.fpi_total_net",
)  # fmt: skip
_DAY = re.compile(r"^\d{1,2}-[A-Z][a-z]{2}-\d{4}$")
_AMOUNT = re.compile(r"^\(?-?(?:[\d,]*\d(?:\.\d+)?|\.\d+)\)?$")
ROUNDING = 0.06
Amounts = tuple[float, float, float]
"""Bought, sold, and the difference, in crore rupees."""


@adapter("nsdl", "flows")
def flows(ask: Ask, web: Outside) -> Found:
    """The key is a month such as 2026-12. Without one: the newest report alone."""
    if not ask.key:
        held = read_flows(web.get(f"{PAGES}/Latest.aspx").text())
    else:
        held = _month(web, datetime.strptime(ask.key, "%Y-%m").date())
    return Found(figures=[row for day, parts in sorted(held.items()) for row in _rows(day, parts)])


def _month(web: Outside, first: date) -> dict[date, dict[tuple[str, str], Amounts]]:
    """The archive answers one day with all days of its month so far. It is slow at times, so each
    month is a question of its own."""
    form = inputs(web.get(f"{PAGES}/Archive.aspx").text())
    if "__VIEWSTATE" not in form:
        raise broken("the page of older days has no form")
    today = date.today()
    last = min(_next_month(first) - timedelta(1), today)
    said = f"{last:%d-%b-%Y}"
    sent = {**form, "__EVENTTARGET": "btnSubmit1", "__EVENTARGUMENT": "", "txtDate": said,
            "hdnDate": said, "HdnValexceldata": "", "hdnFlag": ""}  # fmt: skip
    held = read_flows(web.form(f"{PAGES}/Archive.aspx", sent).text(), empty=last == today)
    if any((d.year, d.month) != (first.year, first.month) for d in held):
        raise broken("the page of older days answered with another month")
    return held


def _next_month(day: date) -> date:
    return (day.replace(day=1) + timedelta(32)).replace(day=1)


def read_flows(page: str, empty: bool = False) -> dict[date, dict[tuple[str, str], Amounts]]:
    """By reporting day: (kind of paper, way of buying) -> amounts."""
    found: dict[date, dict[tuple[str, str], Amounts]] = {}
    day, kind = None, ""
    for cells in read_tables(page)[0]:
        if _DAY.match(cells[0]):
            # A second table, of futures and options, has the same days with other kinds.
            known = len(cells) > 1 and cells[1].lower() in KINDS
            day = datetime.strptime(cells[0], "%d-%b-%Y").date() if known else None
            cells = cells[1:]
        elif cells[0].startswith("Total for"):
            day = None
        words = [c for c in cells if not _AMOUNT.match(c) and "Rs." not in c]
        amounts = [_amount(c) for c in cells if _AMOUNT.match(c)]
        if day is None or len(amounts) < 3 or not words:
            continue
        if len(words) == 2:
            kind = words[0].lower()
        if words[0] == "Total":
            kind = "total"
        way = WHOLE if kind == "total" else words[-1].lower()
        bought, sold, net = amounts[:3]
        if abs(bought - sold - net) > ROUNDING:
            raise broken("bought less sold is not the difference it names")
        found.setdefault(day, {})[kind, way] = bought, sold, net
    if not found and not empty:
        raise broken("the page has no table of daily investments")
    return found


def _amount(text: str) -> float:
    """(498.52) is minus 498.52."""
    value = float(text.strip("()").replace(",", ""))
    return -value if text.startswith("(") else value


def _rows(day: date, parts: dict[tuple[str, str], Amounts]) -> list[FigureRow]:
    """A line that is not on the page is a gap and no zero."""
    made: dict[str, float] = {}
    if on_exchange := parts.get(("equity", EXCHANGE)):
        made |= dict(zip(SERIES[:3], on_exchange, strict=True))
    for name, kinds, way in (
        ("in.fpi_equity_primary_net", ("equity",), PRIMARY), ("in.fpi_debt_net", DEBT, WHOLE),
        ("in.fpi_hybrid_net", ("hybrid",), WHOLE), ("in.fpi_funds_net", FUNDS, WHOLE),
        ("in.fpi_total_net", ("total",), WHOLE),
    ):  # fmt: skip
        if all((k, way) in parts for k in kinds):
            made[name] = round(sum(parts[k, way][2] for k in kinds), 2)
    return [
        FigureRow(market="", subject=name, name=name, period="day", period_end=day, value=value,
                  unit="INR crore", known_on=min(day + timedelta(1), date.today()), guessed=True)
        for name, value in made.items()
    ]  # fmt: skip

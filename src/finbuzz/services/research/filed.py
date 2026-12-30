"""The figures of a results page of the exchange: kept as that page gives them, and used in the
accounts, each with its source."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID

from finbuzz.core.contracts import SourceRef
from finbuzz.files.document import Filed
from finbuzz.services.kit import Context, Table
from finbuzz.services.research.common import cite

SAME = 0.01
"""Up to this part of the figure, two sources say the same: one of them only rounds."""
_PROFIT, _BALANCE, _CASH = "Financial results", "Balance sheet", "Cash flow statement"
_LABELS: dict[str, tuple[str, ...]] = {
    "revenue": (_PROFIT, r"revenue from operations|total revenue from operations"),
    "interest_expense": (_PROFIT, r"finance costs"),
    "depreciation": (_PROFIT, r"depreciation, depletion and amorti[sz]ation expense"),
    "net_profit": (_PROFIT, r"(?:total )?profit or loss, attributable to owners of parent",
                   r"total profit \(loss\) for period"),
    "total_assets": (_BALANCE, r"total assets"),
    "current_assets": (_BALANCE, r"total current assets"),
    "current_liabilities": (_BALANCE, r"total current liabilities"),
    "inventory": (_BALANCE, r"inventories"),
    "receivables": (_BALANCE, r"trade receivables, current"),
    "cash": (_BALANCE, r"cash and cash equivalents"),
    "equity": (_BALANCE, r"total equity attributable to owners of parent", r"total equity"),
    "total_liabilities": (_BALANCE, r"total liabilities"),
    "operating_cash_flow": (_CASH, r"net cash flows from \(used in\) operating activities"),
    "capex": (_CASH, r"purchase of property, plant and equipment"),
}  # fmt: skip
"""The statement and the names of the row, the closest first. Only rows that mean the same as the
figure of the data. Debt is left out: the page gives loans without what is owed for rented shops,
and the data counts both."""


@dataclass
class FromPages:
    """What saved results pages say about the yearly accounts."""

    years: dict[date, dict[str, float]] = field(default_factory=dict)
    basis: str = ""
    title: str = ""
    audited: bool | None = None


def keep(ctx: Context, document_id: UUID, filed: Filed) -> int:
    """Saved once, also when a run starts again in the middle."""
    rows = [
        (ctx.tenant_id, document_id, n, f.statement[:200], f.label[:600], f.value, f.money,
         f.start, f.end, f.period, filed.basis, filed.audited)
        for n, f in enumerate(filed.figures) if f.label
    ]  # fmt: skip
    with ctx.space() as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO filed_figures (tenant_id, document_id, number, statement, label, value, "
            "money, starts, ends, period, basis, audited) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING", rows,
        )  # fmt: skip
    return len(rows)


def of_years(ctx: Context, symbol: str, market: str, day: date) -> list[FromPages]:
    """The yearly figures known on that day, of the whole group first, then of the company alone.
    Where two pages give the same figure, the newer page counts."""
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT f.statement, f.label, f.value, f.starts, f.ends, f.basis, f.audited, "
            "f.document_id, d.title, d.source, d.ai_process FROM filed_figures f "
            "JOIN documents d ON d.tenant_id = f.tenant_id AND d.id = f.document_id "
            "WHERE d.symbol = %s AND d.market = %s AND d.known_from <= %s AND f.money "
            "ORDER BY d.known_from DESC, d.received_at DESC, f.document_id, f.number",
            (symbol, market, day),
        ).fetchall()
    return as_years(ctx, rows)


def as_years(ctx: Context, rows: list[dict]) -> list[FromPages]:
    made: dict[str, FromPages] = {}
    taken: dict[tuple, tuple] = {}
    ends = {r["ends"] for r in rows if r["starts"] and 360 < (r["ends"] - r["starts"]).days < 372}
    for r in rows:
        whole = r["starts"] is None or 360 < (r["ends"] - r["starts"]).days < 372
        name, place = _name(r["statement"], r["label"])
        if not name or not whole or r["ends"] not in ends:
            continue
        held = made.setdefault(
            r["basis"], FromPages(basis=r["basis"], title=r["title"], audited=r["audited"])
        )
        key = (r["basis"], r["ends"], name)
        if key not in taken or (taken[key][0] == r["document_id"] and place < taken[key][1]):
            taken[key] = (r["document_id"], place)
            value = -abs(r["value"]) if name == "capex" else r["value"]
            held.years.setdefault(r["ends"], {})[name] = float(value)
            cite(ctx, SourceRef.model_validate(r["source"]), r["ai_process"])
    return sorted(made.values(), key=lambda p: p.basis != "consolidated")


def _name(statement: str, label: str) -> tuple[str, int]:
    text = " ".join(label.lower().split())
    for name, (of, *rows) in _LABELS.items():
        for place, words in enumerate(rows):
            if of == statement and re.fullmatch(words, text):
                return name, place
    return "", 0


def beside(
    pages: FromPages, years: dict[date, dict[str, float]], titles: dict[str, str]
) -> tuple[Table | None, int, int]:
    """Every figure that differs from the data, how many were compared and how many differ."""
    rows, compared = [], 0
    for end, year in sorted(pages.years.items(), reverse=True):
        for name, value in year.items():
            other = years.get(end, {}).get(name)
            if other is None:
                continue
            compared += 1
            if abs(value - other) > SAME * max(abs(value), abs(other)):
                part = 100 * (value - other) / abs(other) if other else None
                rows.append([
                    titles.get(name, name.replace("_", " ")).capitalize(), end,
                    _crore(value), _crore(other), None if part is None else round(part, 1),
                ])  # fmt: skip
    if not rows:
        return None, compared, 0
    return Table(
        title="Where your results page and the data differ",
        columns=["Figure", "Year to", "Results page, crore", "Data, crore", "Difference %"],
        rows=rows,
    ), compared, len(rows)  # fmt: skip


def _crore(value: float) -> float:
    return float(round(Decimal(value) / 10**7, 2))

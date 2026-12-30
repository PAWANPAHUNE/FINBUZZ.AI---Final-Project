"""The page of the exchange on which a company files its results.

It is a form with fixed names, so nothing is guessed: the page itself says the company, the
quarter, the basis, whether the figures are audited and in what they are counted.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from finbuzz.files import finance_words, issuer, units
from finbuzz.files.document import Document, Filed, Paragraph, Stated, Table

_START = "date of start of reporting period"
_END = "date of end of reporting period"
_NO_MONEY = re.compile(
    r"per (?:equity )?share|\bratio\b|margin|turnover|percent|%|face value|\bnumber\b", re.I
)
_NAMES = {
    "financial results": "Financial results",
    "statement of asset": "Balance sheet",
    "segment": "Segments: revenue, results, assets and liabilities",
    "other comprehensive": "Other comprehensive income",
    "cash flow": "Cash flow statement",
    "default on loans": "Loans and debt, and any default on them",
    "related part": "Transactions with related parties",
    "audit qualification": "Effect of the auditor's remarks",
    "general information": "About this filing",
}
_QUARTERS = {"first": "Q1", "second": "Q2", "third": "Q3", "fourth": "Q4"}


def read(document: Document) -> Document | None:
    """The same page with the name, period and unit over each table. None for any other page."""
    said = _said(document.tables[0]) if document.tables else {}
    if "name of company" not in said and "name of the company" not in said:
        return None
    if not any("nature of report" in k for k in said) or not any("symbol" in k for k in said):
        return None
    about = _about(said)
    tables, texts, figures = [], [], []
    for n, table in enumerate(document.tables):
        name = _name(table, n)
        columns = _columns(table, about)
        unit = _unit(table.above) or about.unit
        heading = ", ".join(x for x in (name, about.basis, _audited(about)) if x)
        texts.append(Paragraph(page=1, text=heading, heading=True))
        if columns:
            table, found = _told(table, name, columns, unit)
            figures += found
        tables.append(table.model_copy(update={
            "above": "\n".join(x for x in (heading, f"(Rs in {unit})" if columns and unit else "")
                               if x)}))  # fmt: skip
    kept = [p for p in document.paragraphs if _is_text(p)]
    about = about.model_copy(update={"figures": figures})
    return document.model_copy(update={
        "tables": tables, "paragraphs": [*texts, *kept], "filed": about,
    })  # fmt: skip


def _said(table: Table) -> dict[str, str]:
    """Label and answer of a form."""
    return {
        " ".join(row[0].lower().split()): row[1].strip()
        for _, row in table.rows if len(row) > 1 and row[0].strip()
    }  # fmt: skip


def _get(said: dict[str, str], *parts: str) -> str:
    return next((v for k, v in said.items() if all(p in k for p in parts)), "")


def _about(said: dict[str, str]) -> Filed:
    end = _day(_get(said, "end of financial year"))
    start = _day(_get(said, "start of financial year"))
    symbol = _get(said, "nse symbol") or _get(said, "symbol")
    audited = _get(said, "audited or unaudited").lower()
    basis = _get(said, "nature of report").lower()
    word = _get(said, "reporting quarter").lower().split()
    period = ""
    if end:
        whole = f"FY{end.year}"
        part = _QUARTERS.get(word[0], "") if word else ""
        kind = _get(said, "reporting type").lower()
        period = f"{part} {whole}" if part and "quarter" in kind else whole
        if "half" in kind:
            period = f"{'H1' if word[:1] in (['first'], ['second']) else 'H2'} {whole}"
    return Filed(
        company=issuer.cased(_get(said, "name of", "company")),
        symbol="" if "LISTED" in symbol.upper() else symbol.upper(), isin=_get(said, "isin"),
        start=start, end=end, period=period,
        basis=next((b for b in ("consolidated", "standalone") if b in basis), ""),
        audited=None if not audited else "unaudited" not in audited,
        unit=_unit(f"in {_get(said, 'level of rounding')}"),
        approved_on=_day(_get(said, "board meeting when")),
    )  # fmt: skip


def _audited(about: Filed) -> str:
    return "" if about.audited is None else "audited" if about.audited else "not audited"


def _unit(text: str) -> str:
    m = re.search(r"\b(crore|lakh|lac|million|thousand|billion)s?\b", text, re.I)
    return {"lac": "lakh"}.get(m[1].lower(), m[1].lower()) if m else ""


def _day(text: str) -> date | None:
    found = finance_words.period(text) if text else None
    return found.day if found and found.kind == "day" else None


def _name(table: Table, at: int) -> str:
    lines = [x for x in table.above.splitlines() if x.strip() and not _unit(x)]
    title = lines[-1].strip() if lines else ""
    known = next((v for k, v in _NAMES.items() if k in title.lower()), "")
    return known or title or ("About this filing" if at == 0 else "Further information")


def _is_text(p: Paragraph) -> bool:
    return len(p.text) > 60 and not p.heading and " " in p.text


# The figures


def _columns(table: Table, about: Filed) -> dict[int, tuple[date | None, date, str]]:
    """For each column of amounts: its first day, its last day and the name of the period."""
    dates: dict[str, list[str]] = {}
    for _, row in table.rows[:8]:
        label = " ".join(" ".join(row[:2]).lower().split())
        for wanted in (_START, _END):
            if wanted in label:
                dates[wanted] = row
    ends = dates.get(_END, [])
    year_ends = about.end.month if about.end else 3
    found = {}
    for i, text in enumerate(ends):
        if (end := _day(text)) is None:
            continue
        starts = dates.get(_START, [])
        start = _day(starts[i]) if i < len(starts) else None
        found[i] = (start, end, _period(start, end, year_ends))
    return found


def _period(start: date | None, end: date, year_ends: int) -> str:
    year = end.year + (end.month > year_ends)
    over = (end.month - year_ends - 1) % 12 + 1
    months = (end.year - start.year) * 12 + end.month - start.month + 1 if start else 0
    if months == 12 and over == 12:
        return f"FY{year}"
    if months == 3 and over % 3 == 0:
        return f"Q{over // 3} FY{year}"
    if months == 6 and over % 6 == 0:
        return f"H{over // 6} FY{year}"
    if months == 9 and over == 9:
        return f"9M FY{year}"
    return f"{months} months to {end:%d %b %Y}" if months else f"{end:%d %b %Y}"


def _told(
    table: Table, name: str, columns: dict[int, tuple[date | None, date, str]], unit: str
) -> tuple[Table, list[Stated]]:
    """Each row as its name and its amounts, under the names of the periods."""
    balance = name == "Balance sheet"
    head = [f"{end:%d %b %Y}" if balance else period for _, end, period in columns.values()]
    first = min(columns)
    rows: list[tuple[int, list[str]]] = [(table.rows[0][0], ["Particulars", *head])]
    found, group, fresh = [], "", True
    times = Decimal(units.TIMES.get(unit, 1))
    for n, row in table.rows[1:]:
        label = " ".join(c for c in row[:first] if re.search("[A-Za-z]{2}", c)).strip()
        amounts = [row[i] if i < len(row) else "" for i in columns]
        low = label.lower()
        if not label or low in (_START, _END) or "audited or unaudited" in low or (
            "nature of report" in low
        ):  # fmt: skip
            continue
        if not any(a.strip() for a in amounts):
            if fresh or group.startswith("("):
                group, fresh = label, False
            rows.append((n, [label, *[""] * len(columns)]))
            continue
        fresh = True
        rows.append((n, [label, *amounts]))
        for text, (start, end, period) in zip(amounts, columns.values(), strict=True):
            if (amount := units.amount(text)) is None:
                continue
            money = not _NO_MONEY.search(label)
            found.append(Stated(
                statement=name, label=f"{group}: {label}" if name.startswith("Segments") and group
                else label, value=amount.value * times if money else amount.value, money=money,
                start=None if balance else start, end=end, period=period,
            ))  # fmt: skip
    return table.model_copy(update={"rows": rows}), found

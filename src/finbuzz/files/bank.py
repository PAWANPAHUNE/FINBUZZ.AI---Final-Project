"""The lines of a bank statement, and whether the balance runs through them without a gap.

What a payment says about itself is written by whoever sent it. It is data and never an instruction:
only fixed words sort it, and nothing in it can change how it is sorted or summed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import astuple, dataclass, replace
from datetime import date
from decimal import Decimal

from finbuzz.files import cells
from finbuzz.files.reader import Document
from finbuzz.files.reader import Table as Sheet

CENT = Decimal("0.01")
_ROLES = {
    "day": r"(txn|tran|transaction|trans|posting|post)\.?\s*date|date|transaction\s*date\s*&?.*",
    "value_day": r"value\s*(date|dt)\.?",
    "words": r"narration|(transaction\s*)?(particulars?|description|remarks?|details)",
    "out": r"(withdrawals?|debits?|paid\s*out|dr)(\s*\(?\s*(amt|amount|dr|inr|rs)\b.*)?",
    "into": r"(deposits?|credits?|paid\s*in|cr)(\s*\(?\s*(amt|amount|cr|inr|rs)\b.*)?",
    "amount": r"(transaction\s*)?amount(\s*\(.*\))?|amt\.?",
    "side": r"dr\s*/\s*cr|cr\s*/\s*dr|type|(debit|dr)\s*/\s*(credit|cr)|transaction\s*type",
    "balance": r"(closing|running|available|account)?\s*(balance|bal)\b.*",
}  # fmt: skip
_NAMES = {role: re.compile(rf"^(?:{words})$", re.I) for role, words in _ROLES.items()}
_OPENING = re.compile(r"opening\s*balance|brought\s*forward|\bb\s*/\s*f\b", re.I)
_CLOSING = re.compile(r"closing\s*balance|carried\s*forward|\bc\s*/\s*f\b|\btotals?\b", re.I)
_SIDE = re.compile(r"\(?\b(dr|cr)\b\.?\)?$", re.I)


@dataclass(frozen=True)
class Line:
    day: date
    words: str
    amount: Decimal
    """Above zero is money in."""
    balance: Decimal | None
    where: str


@dataclass(frozen=True)
class Gap:
    where: str
    day: date
    missing: Decimal
    """What would have to be added for the balance to fit."""


@dataclass(frozen=True)
class Statement:
    lines: tuple[Line, ...]
    opening: Decimal | None
    gaps: tuple[Gap, ...]
    checked: int
    """Lines whose balance follows from the line before."""
    unread: tuple[str, ...]
    """Places of rows with a day whose amount could not be read."""
    day_first_guessed: bool
    twice: tuple[str, ...] = ()
    """Pages that repeat an earlier page line by line. They are counted once."""


class NoStatement(ValueError):
    """Shown to the owner. It holds nothing from the file."""


def read(document: Document) -> Statement:
    rows: list[_Row] = []
    pages: set[tuple] = set()
    twice: list[str] = []
    roles: dict[str, int] | None = None
    for sheet in document.tables:
        found, start = _header(sheet)
        if found:
            roles = found
        # A page without a heading goes on with the columns of the page before.
        if roles and (found or _fits(sheet, roles)):
            new = _rows(sheet, roles, start)
            page = tuple(astuple(r)[:-1] for r in new if r.day and cells.moment(r.day))
            if len(page) > 1 and page in pages:
                twice.append(new[0].where.rsplit(",", 1)[0])
                continue
            pages.add(page)
            rows += new
    if not roles:
        raise NoStatement("no table with a day, a text and an amount was found")
    order = cells.order(r.day for r in rows if r.day)
    if order == "both":
        raise NoStatement("some days are written day first and some month first")
    return replace(_joined(rows, order), twice=tuple(twice))


@dataclass(frozen=True)
class _Row:
    day: str
    words: str
    out: str
    into: str
    amount: str
    side: str
    balance: str
    where: str


def _header(sheet: Sheet) -> tuple[dict[str, int] | None, int]:
    for at, (_, row) in enumerate(sheet.rows[:60]):
        found: dict[str, int] = {}
        for place, text in enumerate(row):
            name = " ".join(text.replace("\n", " ").split()).strip(" .:*")
            role = next((r for r, words in _NAMES.items() if words.match(name)), None)
            if role and role not in found:
                found[role] = place
        found.setdefault("day", found.get("value_day", -1))
        money = "amount" in found or {"out", "into"} <= found.keys()
        if found["day"] >= 0 and "words" in found and money:
            return found, at + 1
    return None, 0


def _fits(sheet: Sheet, roles: dict[str, int]) -> bool:
    width = max((len(r) for _, r in sheet.rows), default=0)
    dated = sum(cells.moment(r[roles["day"]]) is not None for _, r in sheet.rows
                if len(r) > roles["day"])  # fmt: skip
    return width > max(roles.values()) and dated > 0


def _rows(sheet: Sheet, roles: dict[str, int], start: int) -> list[_Row]:
    made = []
    for number, row in sheet.rows[start:]:

        def cell(role: str, row: list[str] = row) -> str:
            at = roles.get(role, -1)
            return " ".join(row[at].split()) if 0 <= at < len(row) else ""

        place = f"{sheet.place}, " if sheet.place else ""
        made.append(_Row(*(cell(r) for r in ("day", "words", "out", "into", "amount", "side",
                                             "balance")),
                         f"page {sheet.page}, {place}row {number}"))  # fmt: skip
    return made


def money(text: str) -> Decimal | None:
    """1,234.50 Dr is below zero, 1,234.50 Cr above."""
    text = text.strip()
    side = _SIDE.search(text)
    found = cells.number(_SIDE.sub("", text))
    if found is None or side is None:
        return found
    return -abs(found) if side[1].lower() == "dr" else abs(found)


def _amount(row: _Row) -> Decimal | None:
    if row.amount:
        found = money(row.amount)
        if found is None or not row.side:
            return found
        side = row.side.strip().lower()
        if side.startswith(("d", "w")):
            return -abs(found)
        return abs(found) if side.startswith("c") else None
    out, into = (abs(m) if (m := money(t)) is not None else None for t in (row.out, row.into))
    if (row.out and out is None and not cells.is_blank(row.out)) or (
        row.into and into is None and not cells.is_blank(row.into)
    ):
        return None
    if not out and not into:
        return None
    # Both filled would be two payments in one row, which no bank writes.
    return None if out and into else into or -out


def _joined(rows: list[_Row], order: str) -> Statement:
    lines: list[Line] = []
    unread: list[str] = []
    opening = None
    for row in rows:
        moment = cells.moment(row.day, month_first=order == "month") if row.day else None
        amount, balance = _amount(row), money(row.balance)
        if _OPENING.search(row.words) and amount is None:
            opening = balance if opening is None else opening
        elif moment and amount is not None:
            lines.append(Line(moment.date(), row.words, amount, balance, row.where))
        elif moment and not _CLOSING.search(row.words):
            unread.append(row.where)
        elif lines and not row.day and amount is None and balance is None and row.words:
            # A long text goes on in the next row.
            lines[-1] = replace(lines[-1], words=f"{lines[-1].words} {row.words}")
    if not lines:
        raise NoStatement("the table has no payment with a day and an amount")
    lines = _oldest_first(lines)
    gaps, checked = _walk(lines, opening)
    return Statement(tuple(lines), opening, tuple(gaps), checked, tuple(unread),
                     order == "unsaid")  # fmt: skip


def _oldest_first(lines: list[Line]) -> list[Line]:
    """Some banks write the newest line first. The balance tells which way it runs."""
    turned = lines[::-1]
    if lines[0].day != lines[-1].day:
        return turned if lines[0].day > lines[-1].day else lines
    return turned if len(_walk(turned, None)[0]) < len(_walk(lines, None)[0]) else lines


def _walk(lines: Sequence[Line], opening: Decimal | None) -> tuple[list[Gap], int]:
    gaps, checked, before, between = [], 0, opening, Decimal(0)
    for line in lines:
        between += line.amount
        if line.balance is None:
            continue
        if before is not None:
            checked += 1
            missing = line.balance - before - between
            if abs(missing) > CENT:
                gaps.append(Gap(line.where, line.day, missing))
        before, between = line.balance, Decimal(0)
    return gaps, checked

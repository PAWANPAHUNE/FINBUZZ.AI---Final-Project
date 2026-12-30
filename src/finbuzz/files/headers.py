"""What stands above each column of a table, when its header has more than one row."""

from __future__ import annotations

import re

from finbuzz.files import finance_words, units

_YEAR = re.compile(r"\A\W*(?:19|20)\d\d\W*")
_GROUPED = re.compile(r"\A\(?-?\d+(?:,\d\d){2,}\)?")
"""721,00,00: how a bank prints thousands."""
MOST = 5
"""Rows. A header with more is not understood."""


def is_figure(cell: str) -> bool:
    """An amount, and not the year over a column."""
    plain = cell.strip(" *#^@$†‡")
    if _GROUPED.fullmatch(plain):
        return True
    return bool(units.amount(plain)) and not _YEAR.fullmatch(plain)


def count(rows: list[list[str]]) -> int:
    """How many rows stand above the first figure. At least one, and one when there is none."""
    for at, row in enumerate(rows[: MOST + 1]):
        if any(map(is_figure, row[1:])):
            return max(1, at)
        if at and row[0].strip() and not any(c.strip() for c in row[1:]) and any(rows[at - 1][1:]):
            return at  # "Income" alone opens the first group of rows.
    return 1


def is_title(row: list[str]) -> bool:
    """A name alone behind an empty cell, such as that of the person the next rows are about."""
    return len(row) > 1 and not row[0].strip() and sum(bool(c.strip()) for c in row) == 1


def join(rows: list[list[str]], year_ends: int = finance_words.MARCH) -> list[str] | None:
    """The text of each column from top to bottom. None when nobody can say which column a
    heading covers: a heading over several columns must stand in the first of them."""
    width = max(map(len, rows))
    rows = [[*row, *[""] * (width - len(row))] for row in rows]
    filled = []
    for at, row in enumerate(rows):
        later = rows[at + 1 :]
        last, done = "", [row[0]]
        for i in range(1, width):
            if row[i]:
                last = row[i]
            elif (
                not last
                and any(row[1:])
                and any(finance_words.period(r[i], year_ends) for r in later)
            ):
                return None
            done.append(last if row[i] or any(r[i] for r in later) else "")
        filled.append(done)
    return [" ".join(row[i] for row in filled if row[i]) for i in range(width)]

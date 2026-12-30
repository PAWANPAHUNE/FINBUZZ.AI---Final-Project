"""Promoters in the tables of a filing: what each one holds, and the note on related parties."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from finbuzz.files import headers
from finbuzz.services.research.owner_names import clean, is_name

Role = Literal["promoter", "promoter group", "promoter or promoter group"]

_ABOUT = re.compile(
    r"held\sby\s(?:the\s)?promoters?|(?:share)?holdings?\s(?:pattern\s)?of\s(?:the\s)?promoters?",
    re.I,
)
_OTHERS = re.compile(r"\b(?:additional|top\s\d+|other)\b.{0,30}\bshareholders?\b", re.I)
_NAME_HEAD = re.compile(r"\bnames?\b|\bpromoters?\b(?!.*\bshares\b)", re.I)
_PERCENT = re.compile(r"%|\bper\s?cent", re.I)
_CHANGE = re.compile(r"\bchange", re.I)
_COUNT = re.compile(r"\b(?:no|nos|number)\b\.?.*\bshares\b|\bshares\sheld\b", re.I)
_NUMBER_OF = re.compile(r"\b(?:no|nos|number)\b\.?\s?of\b", re.I)
_LARGE = re.compile(r"\bmore\sthan\s(?:5|five)\b", re.I)
_KIND = re.compile(r"\b(?:entity\s?type|promoter\sor\spromoter\sgroup)\b", re.I)
_LETTER = re.compile(r"^(?:\(?(?:[A-Za-z]\d?|\d{1,3}|[ivx]{1,4})\)[.)]?|\d{1,3}\.)\s+")
_RELATION = re.compile(r"(?:co-?\s?)?promoters?(?:\sof\sthe\scompany)?", re.I)
_TWO = re.compile(r"\b(?:limited|ltd|llp)\b\.?\s\w", re.I)
# In a scan the figures of a row can stick to its name.
_STUCK = re.compile(r"\s(?:\[figure not sure\]|\d).*", re.S)
_GIVEN = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?%")


@dataclass(frozen=True)
class Owner:
    name: str
    """As it is written, without "Mr." in front."""
    role: Role
    percent: str
    """Part of all shares, as printed. Empty: not given."""
    holds_none: bool
    """Named as a promoter, with no share left."""
    page: int | None
    quote: str


def rows_of(text: str) -> list[list[str]]:
    """The rows of a saved table, without the line with its unit. Empty: this is no table."""
    lines = text.split("\n")
    at = next((n for n, line in enumerate(lines[:3]) if " | " in line), None)
    if at is None or not all(" | " in line for line in lines[at : at + 2]):
        return []
    return [[c.strip() for c in line.split(" | ")] for line in lines[at:]]


def of_others(piece: dict) -> bool:
    """The table names large owners who are no promoters beside those who are."""
    return bool(_OTHERS.search(piece["section"]))


def about_promoters(pieces: Sequence[dict], n: int, rows: list[list[str]]) -> bool | None:
    """True, False, or None when the words before it are about promoters and it stands beside
    other tables, so that it could be any of them."""
    table, head = pieces[n], _head(rows)[0]
    if not any(_COUNT.search(c) or _PERCENT.search(c) for c in head):
        return False
    last = table["section"].rsplit(" › ", 1)[-1]
    if any(re.search(r"\bpromoters?\b", c, re.I) for c in head) or _ABOUT.search(last):
        return not re.search(r"\bpublic\b", table["section"], re.I)
    where = (table["page"], table["section"])
    beside = [(i, p) for i, p in enumerate(pieces) if (p["page"], p["section"]) == where]
    before = [p["text"] for i, p in beside if i < n and not rows_of(p["text"])]
    if _LARGE.search(last) or not any(_ABOUT.search(text) for text in before):
        return False
    return True if sum(bool(rows_of(p["text"])) for _, p in beside) == 1 else None


def _head(rows: list[list[str]]) -> tuple[list[str], int]:
    """The words over each column, and how many rows they fill."""
    size = headers.count(rows)
    width = max(map(len, rows))
    over = [[*row, *[""] * (width - len(row))] for row in rows[:size]]
    return [" ".join(row[i] for row in over if row[i]) for i in range(width)], size


def holders(piece: dict, rows: list[list[str]]) -> Iterator[Owner]:
    head, size = _head(rows)
    where, share = _column(head, _NAME_HEAD) or 0, _share(head)
    count, kind = _column(head, _COUNT), _column(head, _KIND)
    for row in rows[size:]:
        cells = row + [""] * (len(head) - len(row))
        name = clean(_STUCK.sub("", _LETTER.sub("", cells[where])))
        if not is_name(name):
            continue
        percent = _figure(cells[share]) if share is not None else _printed(cells)
        shares = _figure(cells[count]) if count not in (None, where) else None
        given = [x for x in (percent, shares) if x is not None]
        role = _role(cells[kind] if kind is not None else "", piece["section"])
        # Shares in crore are printed as 0 for a small holder, so the percent goes first.
        yield Owner(
            name, role, f"{percent}" if percent is not None else "",
            bool(given) and not any(given), piece["page"], " | ".join(c for c in row if c),
        )  # fmt: skip


def _share(head: Sequence[str]) -> int | None:
    """The column with the part of all shares. The newest year stands first."""
    for n, words in enumerate(head):
        if not _PERCENT.search(words) or _CHANGE.search(words):
            continue
        # "No. of | % of total" printed close together became one heading over two columns.
        both = _NUMBER_OF.search(words)
        return n + 1 if both and n + 1 < len(head) else n
    return None


def _column(head: Sequence[str], pattern: re.Pattern) -> int | None:
    return next((n for n, c in enumerate(head) if pattern.search(c)), None)


def _figure(cell: str) -> Decimal | None:
    text = cell.replace(",", "").replace("%", "").strip()
    if text.lower() in ("-", "–", "nil"):
        return Decimal(0)
    return Decimal(text) if re.fullmatch(r"\d+(?:\.\d+)?", text) else None


def _printed(cells: Sequence[str]) -> Decimal | None:
    """Without a heading to go by: a figure with its own sign, not the last, which is the change."""
    found = [Decimal(x) for c in cells[:-1] for x in _GIVEN.findall(c)]
    return found[0] if found and found[0] <= 100 else None


def _role(said: str, section: str) -> Role:
    if re.search(r"promoter\s?group", said, re.I):
        return "promoter group"
    if re.search(r"promoter", said, re.I) or not re.search(r"promoter\s?group", section, re.I):
        return "promoter"
    return "promoter or promoter group"


def in_group(piece: dict, rows: list[list[str]]) -> Iterator[Owner]:
    """ "a) | Promoters | Rao Limited" with more names in the rows below."""
    under = None
    for row in rows:
        at = next((n for n, c in enumerate(row) if _RELATION.fullmatch(c)), None)
        if at is not None:
            under = at
        elif under is None or any(row[: under + 1]):
            under = None
            continue
        yield from _owner(row[under + 1] if under + 1 < len(row) else "", piece, row)


def in_deals(piece: dict, rows: list[list[str]]) -> Iterator[Owner]:
    """ "Rao Limited | Promoter | 80" in the list of deals with related parties."""
    for row in rows:
        for name, relation in pairwise(row):
            if _RELATION.fullmatch(relation):
                yield from _owner(re.sub(r"\s?[({].*", "", name), piece, row)


def _owner(name: str, piece: dict, row: Sequence[str]) -> Iterator[Owner]:
    if is_name(name := clean(name)) and not _TWO.search(name):
        yield Owner(name, "promoter", "", False, piece["page"], " | ".join(c for c in row if c))

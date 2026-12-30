"""The lines of a scanned page as rows and paragraphs.

The program that reads pictures gives lines of text. A line of an account ends with its amounts, so
the amounts at the end are cells and what stands before them is their label.
"""

from __future__ import annotations

import re

from finbuzz.files import finance_words, scans, tidy

_AMOUNT = re.compile(
    r"^[₹$]?[-–(\[]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)[)\]]?%?$|^[-–—=]{1,2}$|^nil$", re.I
)  # fmt: skip
_WORD = re.compile(r"[A-Za-z]{2}")
LEAST = 3
"""Rows with amounts that make a table."""
_HEAD = 6


def read(text: str, page: int) -> dict:
    """The tables and the paragraphs of one page, as `Document` takes them."""
    lines = [" ".join(x.split()) for x in text.splitlines()]
    tables, paragraphs, at = [], [], 0
    for first, last in _runs(lines):
        paragraphs += _paragraphs(lines[at:first], page)
        above = [x for x in lines[max(at, first - _HEAD) : first] if x]
        periods = _periods(above)
        rows = [(n + 1, _placed(_cells(x), len(periods)))
                for n, x in enumerate(lines[first:last], first) if x]  # fmt: skip
        wide = max(len(periods) + 1, *(len(r) for _, r in rows))
        head = [above[-1] if above and not periods else "", *[""] * (wide - 1 - len(periods))]
        tables.append({
            "page": page, "place": f"table {len(tables) + 1}", "above": "\n".join(above),
            "rows": [(first, [*head, *periods]),
                     *((n, [r[0], *[""] * (wide - len(r)), *r[1:]]) for n, r in rows)],
        })  # fmt: skip
        at = last
    paragraphs += _paragraphs(lines[at:], page)
    return {"tables": tables, "paragraphs": paragraphs}


def _cells(line: str) -> list[str]:
    """The label and the amounts at the end of the line."""
    words = line.replace(scans.GAP, "\0").split()
    at = len(words)
    while at and (words[at - 1].strip("|") in ("\0", "") or _AMOUNT.match(words[at - 1])):
        at -= 1
    amounts = [w.replace("\0", scans.GAP) for w in words[at:] if w.strip("|")]
    return [" ".join(words[:at]).replace("\0", scans.GAP), *amounts]


def _periods(above: list[str]) -> list[str]:
    """The periods over the columns, when one line names at least two of them."""
    for line in reversed(above):
        found = [str(p) if p.kind != "day" else f"{p.day:%d %b %Y}"
                 for _, _, p in finance_words.periods(line)]  # fmt: skip
        if len(found) > 1 and len(set(found)) == len(found):
            return found
    return []


def _placed(cells: list[str], columns: int) -> list[str]:
    """A row with fewer amounts than periods does not say to which of them they belong."""
    return cells if len(cells) > columns or len(cells) == 1 else [" ".join(cells)]


def _amounts(line: str) -> bool:
    cells = _cells(line)
    return (
        len(cells) > 1
        and bool(_WORD.search(cells[0]))
        and any("," in c or "." in c or c[0] in "(-–—=" for c in cells[1:])
    )


def _runs(lines: list[str]) -> list[tuple[int, int]]:
    """First and last line of each table. A few lines between amounts are its headings."""
    made: list[list[int]] = []
    for n, line in enumerate(lines):
        if not _amounts(line):
            continue
        between = [x for x in lines[made[-1][1] : n] if x] if made else []
        if made and len(between) <= 3 and all(len(x) < 110 for x in between):
            made[-1][1] = n + 1
            made[-1][2] += 1
        else:
            made.append([n, n + 1, 1])
    return [(a, b) for a, b, count in made if count >= LEAST]


def _capitals(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    return sum(c.isupper() for c in letters) > 0.85 * len(letters) > 0


def _paragraphs(lines: list[str], page: int) -> list[dict]:
    made: list[dict] = []
    block: list[str] = []
    for line in [*lines, ""]:
        heading = bool(line) and _capitals(line) and tidy.is_heading(line)
        if (heading or not line) and block:
            made.append({"page": page, "text": " ".join(block)})
            block = []
        if heading:
            made.append({"page": page, "text": line, "heading": True})
        elif line:
            block.append(line)
    return made

"""What a person types in a box, as values: numbers with commas, and one row a line. How a number
and a line are read stands in services/written.py, which the longer line boxes use too."""

from __future__ import annotations

import re

from finbuzz.services import written

BETWEEN = "one row a line; put | between the columns"
_TWO_NUMBERS = re.compile(r"\d\s+\d")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


class Unclear(ValueError):
    """The text can be read in more than one way, so nothing is guessed."""

    def __init__(self, reason: str, row: int | None = None) -> None:
        super().__init__(reason)
        self.reason, self.row = reason, row


def number(text: str) -> str:
    """5,00,000 is 500000 and 25L is 2500000. What is no number stays as it is and is refused
    later."""
    found = written.number(text)
    return text.strip().lstrip("₹$ ") if found is None else written.plain(found)


def rows(text: str, columns: list[dict]) -> list[dict]:
    """One record a line. The first line may name the columns; without it their order counts."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    order = _heading(_cut(lines[0])[0], columns)
    names, lines = (order, lines[1:]) if order else (columns, lines)
    return [_row(_cells(line, at, names), names, at) for at, line in enumerate(lines, 1)]


def _cut(line: str) -> list[list[str]]:
    """The ways to cut a line: at bars, tabs or commas, or else at spaces."""
    for mark in ("|", "\t"):
        if mark in line:
            line = line.strip(" ")
            framed = mark == "|" and len(line) > 1 and line[0] == line[-1] == "|"
            return [[cell.strip() for cell in (line[1:-1] if framed else line).split(mark)]]
    return written.readings(line.strip()) if "," in line else [line.split()]


def _cells(line: str, at: int, columns: list[dict]) -> list[str]:
    ways = _cut(line)
    if not re.search(r"[|\t,]", line) and any(c["widget"] == "long" for c in columns):
        raise Unclear(f"the words of one column cannot be told from the next: {BETWEEN}", at)
    if "," in line and any(_TWO_NUMBERS.search(cell) for cell in ways[0]):
        raise Unclear(f"a comma can stand inside a number or between two: {BETWEEN}", at)
    able = ways if len(ways) == 1 else [way for way in ways if _makes_sense(way, columns)]
    if len(able) > 1 or len(ways) > written.MOST_WAYS:
        raise Unclear(f"it can be read in two ways, {written.shown(able or ways)}: {BETWEEN}", at)
    return (able or ways)[0]


def _makes_sense(cells: list[str], columns: list[dict]) -> bool:
    needed = max((n for n, c in enumerate(columns, 1) if c.get("required")), default=0)
    if not needed <= len(cells) <= len(columns):
        return False
    return all(_could_be(cell, column) for cell, column in zip(cells, columns, strict=False))


def _could_be(cell: str, column: dict) -> bool:
    if not cell:
        return True
    if column["widget"] == "number":
        return written.number(cell) is not None
    if column["widget"] == "choice":
        return cell in map(str, column["options"])
    return column["widget"] != "date" or bool(_DAY.fullmatch(cell))


def _heading(cells: list[str], columns: list[dict]) -> list[dict] | None:
    known = {name: c for c in columns for name in (_plain(c["name"]), _plain(c["label"]))}
    found = [known.get(_plain(cell)) for cell in cells]
    if None in found:
        return None
    if len({c["name"] for c in found}) < len(found):
        raise Unclear("the first line names a column twice")
    return found


def _plain(name: str) -> str:
    return name.strip().lower().replace("_", " ")


def _row(cells: list[str], columns: list[dict], at: int) -> dict:
    if len(cells) > len(columns):
        names = " | ".join(c["label"] for c in columns)
        raise Unclear(f"{len(cells)} values for {len(columns)} columns ({names}): {BETWEEN}", at)
    pairs = zip(columns, cells, strict=False)
    return {column["name"]: value(column, cell) for column, cell in pairs if cell}


def value(column: dict, cell: str) -> object:
    if column["widget"] == "number":
        return number(cell)
    if column["widget"] == "choice":
        # "one holding" is as good as one_holding.
        return next((o for o in column["options"] if _plain(str(o)) == _plain(cell)), cell)
    if column["widget"] == "list":
        return [part.strip() for part in cell.split(";") if part.strip()]
    return cell


def as_rows(records: list[dict], columns: list[dict]) -> str:
    """Records as the text that `rows` reads, with a first line that names the columns."""
    used = [c for c in columns if any(r.get(c["name"]) is not None for r in records)]
    lines = [[c["label"] for c in used]]
    lines += [[_cell(r.get(c["name"])) for c in used] for r in records]
    return "\n".join(" | ".join(line) for line in lines)


def _cell(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(map(str, value))
    return "" if value is None else str(value)

"""What a report says, in no language yet: labels, lines and figures with their origin.

The page, the PDF and the proof file are all made from this one form, for every language.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from finbuzz.files import store
from finbuzz.services.kit import CannotDo
from finbuzz.services.portfolio import groups
from finbuzz.services.reports import chart
from finbuzz.services.reports.found import Found, Part
from finbuzz.services.reports.hindi import words
from finbuzz.services.reports.place import Figure, Line, Name, cut

SAID = "said in a sentence of the result"
AS_IS = "taken from the result as it is"
IN_WORDS = {"Limit", "Why", "Because", "Detail", "Objection", "About", "Rule", "Not used",
            "Source and day",
            "What counts", "Question", "Reason", "State", "In words"}  # fmt: skip
"""Columns whose cells are sentences written by code or a model."""
USED = {"Saved portfolio used", "Saved plan used"}
"""Facts that name a saved version and its day in a sentence."""
HOW = "How it was worked out"
"""A column whose cells are fixed labels."""
_VALUE = re.compile(r"\d{4}-\d\d-\d\d(?:[T ][\d:.+Z-]{1,30})?|-?\d{1,20}(?:\.\d{1,20})?")
"""A day, or an exact decimal, which is saved as text. Other texts without a unit are names."""
NAMES = {"Symbol", "Name", "Portfolio", "Holding", "Account"}
"""Columns whose cells are names, also when a name is a number, such as a code of an exchange."""
NAMED_IN = ("holdings", "names", "open")
"""Saved steps that hold names which a sentence may repeat without a cell of its own."""
_MARKS = re.compile(r"\*\*|__|`|^\s{0,20}(?:#{1,6}|[-*•])\s+")

Cell = Figure | Name | Line | str
"""A plain text is a fixed label."""


@dataclass(frozen=True)
class Origin:
    """Where a group of figures comes from, such as one column of one table."""

    ref: str
    labels: tuple[str, ...]
    how: str
    sources: tuple[int, ...]


@dataclass(frozen=True)
class Grid:
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    picture: chart.Drawing | None = None
    """Drawn above the table, which then names the values that count in it."""


@dataclass(frozen=True)
class Section:
    title: str
    lines: tuple[Line, ...]
    facts: tuple[tuple[str, Cell, str], ...] = ()
    grids: tuple[Grid, ...] = ()
    notes: tuple[Line, ...] = ()
    charts: int = 0
    """How many charts of the result could not be drawn here."""


@dataclass
class Report:
    title: str
    asked: str = ""
    """The user's own words. Shown as they are."""
    sections: tuple[Section, ...] = ()
    left_out: tuple[Line, ...] = ()
    figures: list[Figure] = field(default_factory=list)
    origins: list[Origin] = field(default_factory=list)

    @property
    def lines(self) -> list[Line]:
        """Every sentence that needs words of another language."""
        found = [*self.left_out]
        for s in self.sections:
            found += [*s.lines, *s.notes, *(c for _, c, _ in s.facts if isinstance(c, Line))]
            found += [c for g in s.grids for r in g.rows for c in r if isinstance(c, Line)]
        return found

    @property
    def labels(self) -> list[str]:
        """Every fixed label that is shown."""
        found = [self.title, *(x for o in self.origins for x in (*o.labels, o.how))]
        for s in self.sections:
            found += [s.title, *(x for label, _, how in s.facts for x in (label, how))]
            found += [x for g in s.grids for x in (g.title, *g.columns)]
            found += [c for g in s.grids if HOW in g.columns for r in g.rows
                      if isinstance(c := r[g.columns.index(HOW)], str)]  # fmt: skip
        return [t for t in dict.fromkeys(found) if t]


def build(found: Found) -> Report:
    ask = found.run["kind"] == "ask"
    made = Report(title="Answer" if ask else found.run["title"],
                  asked=found.run["title"] if ask else "")  # fmt: skip
    names = set(_names(found))
    made.sections = tuple(_section(made, p, names) for p in found.parts)
    left = found.result["payload"].get("left_out", [])
    if left:
        origin = _origin(made, ("Left out",), SAID, tuple(range(len(found.result["sources"]))))
        made.left_out = tuple(
            _line(made, t, names, origin, ("payload", "left_out", n)) for n, t in enumerate(left)
        )
    return made


def _names(found: Found) -> Iterator[str]:
    """Texts from the user or the data. A sentence that repeats one shows it as it is."""
    yield from _texts(found.run["input"].get("given", {}))
    yield from (s["provider"] for s in found.result["sources"] if s["provider"] != "you")
    labels = words()["labels"]
    for part in found.parts:
        for table in part.payload.get("tables") or []:
            for row in table["rows"]:
                for column, value in zip(table["columns"], row, strict=False):
                    if not isinstance(value, str) or column in IN_WORDS | {HOW} or value in labels:
                        continue
                    if not _VALUE.fullmatch(value):
                        yield value.strip()
    for step in found.steps:
        if step["kind"] == "tool" and step["name"] in NAMED_IN:
            yield from _called(_opened(found, step["response"].get("value")))


def _opened(found: Found, held: object) -> object:
    try:
        return store.opened(found.run["tenant_id"], held)
    except store.Locked as shut:
        raise CannotDo(str(shut), "locked") from None


def _called(held: object) -> Iterator[str]:
    """The names in a saved step that could be read as something else: those with a figure."""
    if isinstance(held, dict):
        for key, value in held.items():
            texts = value if key == "names" and isinstance(value, list) else [value]
            for text in (t.strip() for t in texts if key in ("name", "names") and _odd(t)):
                # A group is also written in the form that the rules look for.
                group = groups.find(text)
                yield from (text, group.name, *group.words)
            yield from _called(value)
    elif isinstance(held, list):
        for value in held:
            yield from _called(value)


def _odd(name: object) -> bool:
    return (isinstance(name, str) and any(c.isdigit() for c in name)
            and not _VALUE.fullmatch(name.strip()))  # fmt: skip


def _texts(given: object) -> Iterator[str]:
    if isinstance(given, str) and _VALUE.fullmatch(given.strip()):
        return
    if isinstance(given, str) and 1 < len(given.strip()) <= 200:
        yield given.strip()
    elif isinstance(given, dict):
        for value in given.values():
            yield from _texts(value)
    elif isinstance(given, list):
        for value in given:
            yield from _texts(value)


def _section(made: Report, part: Part, names: set[str]) -> Section:
    held, path = part.payload, part.path
    said = _origin(made, (part.title,), SAID, part.sources)
    # Only a model's text has a layout. In a line of code, a line break or a mark is part of a name.
    texts = {n: _split(held.get(n) or "") if n == "text" else [held.get(n) or ""]
             for n in ("headline", "text", "text_note")}  # fmt: skip
    lines = [_line(made, t, names, said, (*path, n)) for n, ts in texts.items() for t in ts if t]
    facts = tuple(_facts(made, part))
    drawn = [_chart(made, c, part, n) for n, c in enumerate(held.get("charts") or [])]
    return Section(
        title=part.title, lines=tuple(lines),
        facts=facts,
        grids=(*filter(None, drawn),
               *(_grid(made, t, names, part, n) for n, t in enumerate(held.get("tables") or []))),
        notes=tuple(_line(made, t, names, said, (*path, "notes", n))
                    for n, t in enumerate(held.get("notes") or [])),
        charts=drawn.count(None),
    )  # fmt: skip


def _split(text: str) -> list[str]:
    """The lines of a text, without the marks of a model's layout."""
    return [t for line in text.splitlines() if (t := _MARKS.sub("", line).strip())]


def _facts(made: Report, part: Part) -> Iterator[tuple[str, Cell, str]]:
    for n, fact in enumerate(part.payload.get("facts") or []):
        origin = _origin(made, (part.title, fact["label"]), fact["how"] or AS_IS, part.sources)
        path, value = (*part.path, "facts", n, "value"), fact["value"]
        if fact["label"] in USED and isinstance(value, str):
            names = {said.partition(", version ")[0] for said in value.split("; ")}
            yield fact["label"], _line(made, value, names, origin, path), fact["how"]
        else:
            yield fact["label"], _cell(made, value, fact["unit"], origin, path), fact["how"]


def _chart(made: Report, held: dict, part: Part, number: int) -> Grid | None:
    """The picture with its first, last, lowest and highest value, each with its origin."""
    picture = chart.lay_out(held)
    if picture is None:
        return None
    title, unit, rows = held["title"], held.get("unit", ""), []
    for name, values in held["series"].items():
        origin = _origin(made, (part.title, title, name), AS_IS, part.sources)
        path = (*part.path, "charts", number)
        called = name if name in words()["labels"] else Name(name)
        for end in chart.ends(values):
            rows.append((
                called, end.which,
                _figure(made, values[end.at], unit, origin, (*path, "series", name, end.at)),
                _figure(made, held["x"][end.at], "", origin, (*path, "x", end.at)),
            ))  # fmt: skip
    return Grid(title, ("Line", "Which", "Value", "Day"), tuple(rows), picture)


def _grid(made: Report, table: dict, names: set[str], part: Part, number: int) -> Grid:
    units = table["units"] or [""] * len(table["columns"])
    origins = [_origin(made, (part.title, table["title"], c), AS_IS, part.sources)
               for c in table["columns"]]  # fmt: skip
    rows = []
    for n, row in enumerate(table["rows"]):
        cells = []
        for k, value in enumerate(row):
            path = (*part.path, "tables", number, "rows", n, k)
            if isinstance(value, str) and table["columns"][k] == HOW:
                cells.append(value)
            elif isinstance(value, str) and table["columns"][k] in IN_WORDS:
                cells.append(_line(made, value, names, origins[k], path) if value else "")
            else:
                cells.append(_cell(made, value, units[k], origins[k], path, table["columns"][k]))
        rows.append(tuple(cells))
    return Grid(table["title"], tuple(table["columns"]), tuple(rows))


def _cell(
    made: Report, value: object, unit: str, origin: Origin, path: tuple, column: str = ""
) -> Cell:  # fmt: skip
    if value is None or isinstance(value, bool):
        return {None: "not known", True: "yes", False: "no"}[value]
    if isinstance(value, str) and not unit:
        if value in words()["labels"]:
            return value
        if column in NAMES or not _VALUE.fullmatch(value):
            return Name(value)
    return _figure(made, value, unit, origin, path)


def _figure(
    made: Report, value: object, unit: str, origin: Origin, path: tuple, said: bool = False
) -> Figure:  # fmt: skip
    new = Figure(f"f{len(made.figures) + 1}", value, unit, origin.ref, path, said)
    made.figures.append(new)
    return new


def _line(made: Report, text: str, names: set[str], origin: Origin, path: tuple) -> Line:
    return cut(text, names, lambda said: _figure(made, said, "", origin, path, said=True))


def _origin(made: Report, labels: tuple, how: str, sources: tuple[int, ...]) -> Origin:
    new = Origin(f"o{len(made.origins) + 1}", labels, how, sources)
    made.origins.append(new)
    return new


def used(made: Report) -> list[Origin]:
    """Only the origins that a figure points to."""
    held = {f.origin for f in made.figures}
    return [o for o in made.origins if o.ref in held]

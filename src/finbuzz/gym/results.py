"""What a model is told about a result, and how its answer gets the real figures back.

A figure whose source does not allow a hosted model is shown as a slot, such as {{r3.2}}. The model
may place the slot in its answer or hand it to another tool; the value stays on this computer.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from finbuzz.harness import numbers
from finbuzz.services.kit import Answer, Fact, Table
from finbuzz.services.run import _beside_slots, no_figures, without_accounts
from finbuzz.services.words import show

SLOT = re.compile(r"\{\{\s*([a-z0-9.]*r\d+[a-z]?)\.(\d+)\s*\}\}")
MOST_FACTS = 20
MOST_NOTES = 6
MOST_ROWS = 8
MOST_CELL = 700
PAGE_ROWS = 25
IN_WORDS = 3
"""Rows of a closed table that an answer can name."""
FEW_COLUMNS = 5
HIDDEN = (
    "These figures may not leave this computer, so you see slots. Write a slot where its figure "
    "belongs, or give it to a tool. Never guess the value or whether it is high or low. Slots for "
    "one sentence or for rows hold finished words, also when there are no rows, and are only for "
    "your answer"
)


FROM_METHOD = " [from a method, not about you]"
KEPT = (
    "A service has already refused a figure that you may not see. So whether this one worked is "
    "not told, and it has no slots. The user sees it. Go on without it"
)


def for_model(ref: str, title: str, found: Answer, open_: bool) -> dict:
    """The short form that goes into the conversation. Slots only, when `open_` is False."""
    if not open_:
        # Only labels and titles, which are fixed words (building-a-service.md, rule 10). A service
        # that puts a figure into one all the same does not get it out. `how` is left out: a word
        # such as "weak" in it would give the figure away.
        return {
            "ref": ref, "title": title, "about": HIDDEN,
            "facts": [
                f"{{{{{ref}.{n}}}}} {no_figures(f.label)}" for n, f in enumerate(found.facts)
            ],
        }  # fmt: skip
    found = without_accounts(found)
    told = {
        "ref": ref, "title": title, "result": found.headline,
        "facts": [f"{f.label}: {show(f.value, f.unit)}" for f in found.facts[:MOST_FACTS]],
        "tables": [_table(t, 0, MOST_ROWS) for t in found.tables if not t.told],
        "notes": found.notes[:MOST_NOTES],
        "as_of": str(found.as_of.date() if hasattr(found.as_of, "date") else found.as_of or ""),
        "sources": sorted({s.provider for s in found.sources}),
    }  # fmt: skip
    if found.status != "ok":
        told["status"] = f"{found.status}: {found.reason_code}"
    return {k: v for k, v in told.items() if v}


def in_words(found: Answer) -> list[Fact]:
    """What else an answer can say of a closed result: its own sentence, and the first rows of each
    table. There is one for every table, also an empty one, so its rows cannot be counted."""
    return [
        Fact(label="The result in one sentence", value=found.headline),
        *(
            Fact(label=f"{_first(t)} of “{t.title}” ({', '.join(t.columns)})", value=_rows(t))
            for t in found.tables if not t.told
        ),
    ]  # fmt: skip


def _first(table: Table) -> str:
    return f"First {IN_WORDS} rows" if len(table.columns) <= FEW_COLUMNS else "First row"


def _rows(table: Table) -> str:
    units = table.units or [""] * len(table.columns)
    few = len(table.columns) <= FEW_COLUMNS

    def one(row: list) -> str:
        cells = [
            (c, _plain(str(show(v, u)))[:MOST_CELL])
            for c, v, u in zip(table.columns, row, units, strict=False) if v not in (None, "")
        ]  # fmt: skip
        named = row[:1] and row[0] not in (None, "")
        said = ", ".join(f"{_inside(c)} {v}" for c, v in cells[bool(named) :])
        if named:
            return f"{cells[0][1]}: {said}" if said else cells[0][1]
        return said[:1].upper() + said[1:]

    said = "; ".join(filter(None, map(one, table.rows[: IN_WORDS if few else 1])))
    return said or f"nothing in “{table.title}”"


def _plain(cell: str) -> str:
    """ "not_known" is for programs."""
    return cell.replace("_", " ") if re.fullmatch(r"[a-z]+(?:_[a-z]+)+", cell) else cell


def _inside(column: str) -> str:
    """The name of a column in the middle of a sentence. "PE" stays as it is."""
    return column if column[1:2].isupper() else column[:1].lower() + column[1:]


def _table(table, start: int, most: int) -> dict:
    units = table.units or [""] * len(table.columns)
    rows = [
        [str(show(v, u))[:MOST_CELL] for v, u in zip(row, units, strict=False)]
        for row in table.rows[start : start + most]
    ]
    left = len(table.rows) - start - len(rows)
    made = {"title": table.title, "columns": table.columns, "rows": rows}
    return {**made, "more_rows": left} if left > 0 else made


def page_of(saved: dict, page: int) -> dict:
    """More rows of a result that the model has already seen in short."""
    if not saved["open"]:
        return saved["told"]  # Its places again, for when the conversation was made shorter.
    found = without_accounts(Answer.model_validate(saved["answer"]))
    start = (page - 1) * PAGE_ROWS
    return {
        "ref": saved["ref"],
        "page": page,
        "tables": [
            _table(t, start, PAGE_ROWS) for t in found.tables if len(t.rows) > start and not t.told
        ],
    }


def fill(
    value: object, look_up: Callable[[str, int], object]
) -> tuple[object, list[tuple[str, int]]]:
    """Values for a tool, with every slot replaced by the figure itself, and the slots that were
    replaced. Rights are taken from that list alone, so no way of writing a slot can lose them."""
    used: list[tuple[str, int]] = []

    def one(slot: re.Match) -> object:
        used.append((slot[1], int(slot[2])))
        return look_up(*used[-1])

    def walk(part: object) -> object:
        if isinstance(part, dict):
            return {str(walk(k)): walk(v) for k, v in part.items()}
        if isinstance(part, (list, tuple)):
            return [walk(v) for v in part]
        if not isinstance(part, str):
            return part
        whole = SLOT.fullmatch(part.strip())
        return one(whole) if whole else SLOT.sub(lambda m: str(one(m)), part)

    return walk(value), used


def written_out(
    text: str, known: Iterable[str], shown: Callable[[str, int], str], methods: Iterable[str] = ()
) -> str:
    """The answer as you read it: figures without proof are taken out, those that only a method
    holds are marked, and slots get their value."""
    known, by_method = ([SLOT.sub(" ", k) for k in some] for some in (known, methods))
    parts = SLOT.split(text)
    words, refs, places = parts[::3], parts[1::3], parts[2::3]
    values = [shown(ref, int(n)) for ref, n in zip(refs, places, strict=True)]
    last = len(values)

    def clean(part: str) -> str:
        part = numbers.remove(part, known + by_method)
        for number in reversed(numbers.unproven(part, known) if by_method else []):
            end = number.start + len(number.text)
            part = part[:end] + FROM_METHOD + part[end:]
        return part

    return "".join(
        _beside_slots(clean(w), first=not n, last=n == last) + v
        for n, (w, v) in enumerate(zip(words, [*values, ""], strict=True))
    )


def without_proof(text: str, known: Iterable[str]) -> list[str]:
    known = [SLOT.sub(" ", k) for k in known]
    return [n.text for w in SLOT.split(text)[::3] for n in numbers.unproven(w, known)]

"""Lists that a person types with one entry on each line, instead of JSON.

    HOLDINGS = rows_of(Holding, "symbol", "quantity")
    class SomeInput(Given):
        holdings: HOLDINGS = lines("What you hold, one on each line, as: INFY, 100")

The first cells follow the named columns. Any other field is written with its name: `account: A`.
A list of records still works, so the API and the Gym stay as they are. How a number and a line are
read stands in written.py: a line that makes sense in two ways is refused with both of them.
"""

from __future__ import annotations

import json
import re
import typing
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

from finbuzz.services import written

DAYS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y")
_NAMED = re.compile(r"^([A-Za-z][A-Za-z0-9_ ]{1,40}?)\s*[:=]\s*(.*)$")

Money = Annotated[Decimal, Field(ge=0, le=Decimal("1e12"))]


def rows_of(model: type[BaseModel], *columns: str) -> Any:
    """The type of a field that takes records, or text with one record on each line."""
    return Annotated[list[model], BeforeValidator(partial(_read, model, columns))]


def lines(description: str, most: int = 300, *, needed: bool = False) -> Any:
    """The field itself. Its description must show one line as an example."""
    start = {} if needed else {"default_factory": list}
    return Field(
        **start, max_length=most, min_length=int(needed), description=description,
        json_schema_extra={"widget": "long"},
    )  # fmt: skip


def _read(model: type[BaseModel], columns: tuple[str, ...], value: object) -> object:
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith("["):
        return json.loads(value)
    found = [line for line in value.splitlines() if line.strip()]
    if found and (header := _header(model, _ways(found[0])[0])):
        columns, found = header, found[1:]
    return [_record(model, columns, line, n) for n, line in enumerate(found, 1)]


def _header(model: type[BaseModel], cells: list[str]) -> tuple[str, ...]:
    """A first line that only names fields says the order of the columns."""
    names = tuple(c.lower().replace(" ", "_") for c in cells)
    return names if len(names) > 1 and all(n in model.model_fields for n in names) else ()


def _ways(line: str) -> list[list[str]]:
    """Cut at bars or tabs, or else at semicolons, or else at commas."""
    line = line.strip(" ")
    for mark in ("|", "\t", ";"):
        if mark in line:
            framed = mark == "|" and len(line) > 1 and line[0] == line[-1] == "|"
            return [[c.strip() for c in (line[1:-1] if framed else line).split(mark)]]
    return written.readings(line)


def _record(model: type[BaseModel], columns: tuple[str, ...], line: str, number: int) -> dict:
    ways = _ways(line)
    if len(ways) == 1:
        return _made(model, columns, ways[0], number)
    able = [way for way in ways if _makes_sense(model, columns, way, number)]
    if len(able) > 1 or len(ways) > written.MOST_WAYS:
        raise ValueError(f"line {number} can be read in two ways: {written.shown(able or ways)}. "
                         "Put a | or a space after the comma between two entries")  # fmt: skip
    return _made(model, columns, (able or ways)[0], number)


def _makes_sense(
    model: type[BaseModel], columns: tuple[str, ...], cells: list[str], number: int
) -> bool:
    try:
        model.model_validate(_made(model, columns, cells, number))
    except ValueError:
        return False
    return True


def _made(model: type[BaseModel], columns: tuple[str, ...], cells: list[str], number: int) -> dict:
    made: dict[str, object] = {}
    free = iter(columns)
    for cell in cells:
        named = _NAMED.match(cell)
        name = named[1].strip().lower().replace(" ", "_") if named else ""
        if name in model.model_fields:
            text = named[2].strip()
        elif (name := next(free, "")) == "":
            raise ValueError(f"line {number}: more entries than {', '.join(columns)}")
        else:
            text = cell
        if text and name in made:
            raise ValueError(f"line {number}: {name.replace('_', ' ')} stands there twice")
        if text:
            made[name] = _value(model.model_fields[name].annotation, text, name, number)
    return made


def _value(kind: object, text: str, name: str, number: int) -> object:
    kinds = _plain_types(kind)
    title = name.replace("_", " ")
    if bool in kinds:
        said = {"yes": True, "true": True, "no": False, "false": False}.get(text.lower())
        if said is None:
            raise ValueError(f"line {number}: {title} must be yes or no")
        return said
    if date in kinds:
        return day(text, f"line {number}: {title}")
    if kinds & {Decimal, int, float} or any(_whole(k) for k in kinds):
        return amount(text, f"line {number}: {title}")
    return text


def _whole(kind: object) -> bool:
    """A choice between whole numbers, such as 1, 2, 4 or 12."""
    return any(isinstance(choice, int) for choice in typing.get_args(kind))


def _plain_types(kind: object) -> set[object]:
    inside = typing.get_args(kind)
    if typing.get_origin(kind) is typing.Literal or not inside:
        return {kind}
    return set().union(*(_plain_types(k) for k in inside if not isinstance(k, str)))


def day(text: str, where: str) -> date:
    for form in DAYS:
        try:
            return datetime.strptime(text.strip(), form).date()
        except ValueError:
            continue
    raise ValueError(f"{where} is no day that can be read. Write it as 2026-01-31")


def amount(text: str, where: str) -> Decimal:
    """`5,00,000`, `₹5 lakh`, `50k` and `7.5%` as a number."""
    found = written.number(text.strip().removesuffix("%"))
    if found is None:
        raise ValueError(f"{where} is no number that can be read")
    return found

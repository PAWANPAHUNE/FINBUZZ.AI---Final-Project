"""What a person typed, shown back as it was read: 25L comes back as 25,00,000."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from finbuzz.services.kit import Capability
from finbuzz.services.words import grouped
from finbuzz.web import forms
from finbuzz.web.problems import resolve

MOST_LINES, MOST_LETTERS = 20, 300
NUMBERS = ("number", "integer")


def entered(held: Capability | None, given: Mapping) -> list[dict]:
    """Label and lines of each box that was filled in. What was left as usual is not repeated."""
    if held is None:
        return []
    schema = held.takes.model_json_schema()
    defs, made = schema.get("$defs", {}), []
    for field in forms.fields(held):
        value = given.get(field["name"])
        if value in (None, "", [], {}) or _as_usual(value, field["usual"]):
            continue
        lines = _lines(value, resolve(schema["properties"][field["name"]], defs), defs)
        made.append({"label": field["label"], "lines": lines})
    return made


def written(held: Capability, name: str, value: object) -> str:
    """One box in one line, as it was read. A text of many lines stays whole."""
    if isinstance(value, str) and ("\n" in value or len(value) > MOST_LETTERS):
        return value.strip()
    schema = held.takes.model_json_schema()
    defs = schema.get("$defs", {})
    return ", ".join(_lines(value, resolve(schema["properties"][name], defs), defs))


def _as_usual(value: object, usual: object) -> bool:
    if isinstance(usual, bool) or isinstance(value, bool):
        return value is usual
    return usual is not None and (value == usual or _number(value) == _number(usual) is not None)


def _number(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _lines(value: object, about: dict, defs: dict) -> list[str]:
    if isinstance(value, list):
        inside = resolve(about.get("items", {}), defs)
        shown = [_one(v, inside, defs) for v in value[:MOST_LINES]]
        more = len(value) - MOST_LINES
        return [*shown, *([f"and {more} more"] if more > 0 else [])]
    return [_one(value, about, defs)]


def _one(value: object, about: dict, defs: dict) -> str:
    if isinstance(value, Mapping):
        inside = about.get("properties", {})
        parts = [
            (name, _one(v, resolve(inside.get(name, {}), defs), defs))
            for name, v in value.items()
            if v not in (None, "", [], {}) and not _as_usual(v, inside.get(name, {}).get("default"))
        ]
        return ", ".join(f"{name.replace('_', ' ')} {text}" for name, text in parts)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return "; ".join(_one(v, resolve(about.get("items", {}), defs), defs) for v in value)
    kinds = {about.get("type"), *(c.get("type") for c in about.get("anyOf", ()))}
    if kinds & set(NUMBERS) and _number(value) is not None:
        places = len(str(value).partition(".")[2].rstrip("0"))
        return grouped(float(value), min(places, 6))  # type: ignore[arg-type]
    text = str(value)
    if about.get("format") == "date":
        day = date.fromisoformat(text)
        return f"{day.day} {day:%b %Y}"
    if len(text) <= MOST_LETTERS:
        return text
    return f"a text of {len(text.splitlines())} lines"

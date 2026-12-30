"""The values that a yes covers, as a person reads them: rows as a table and the rest by name.

Nothing that is there is left out, and hidden signs are made visible: what looks different here
from what is saved would make the yes worth nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from finbuzz.services.words import exact

FIRST = ("look_again",)
"""What a person should read before the rest."""
EMPTY = (None, "", [], {})


def values(given: Mapping, *, whole: bool = True) -> list[dict]:
    """Each value with its name. Inside a record a value that is not given is left out."""
    names = sorted(given, key=lambda n: n not in FIRST)
    return [{"name": exact(n.replace("_", " ")), **_one(given[n])} for n in names
            if whole or not _is_empty(given[n])]  # fmt: skip


def _is_empty(value: object) -> bool:
    return value is None or (not isinstance(value, bool | int | float) and value in EMPTY)


def _one(value: object) -> dict:
    if isinstance(value, Mapping) and value:
        return {"inside": values(value, whole=False)}
    if isinstance(value, Sequence) and not isinstance(value, str) and value:
        if all(isinstance(v, Mapping) for v in value):
            return _table(value)
        return {"lines": [_text(v) for v in value]}
    return {"text": _text(value)}


def _table(rows: Sequence[Mapping]) -> dict:
    names = list(dict.fromkeys(n for r in rows for n, v in r.items() if not _is_empty(v)))
    return {
        "columns": [exact(n.replace("_", " ")) for n in names],
        "rows": [[_text(r.get(n)) for n in names] for r in rows],
    }


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if _is_empty(value):
        return "none" if value == [] else ""
    if isinstance(value, Mapping):
        return ", ".join(f"{exact(k.replace('_', ' '))} {_text(v)}" for k, v in value.items()
                         if not _is_empty(v))  # fmt: skip
    if isinstance(value, Sequence) and not isinstance(value, str):
        return "; ".join(map(_text, value))
    return exact(value)

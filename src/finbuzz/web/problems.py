"""What is wrong with an input, in words that tell a person what to do."""

from __future__ import annotations

from pydantic import ValidationError

from finbuzz.services.kit import Capability

SAYS = {
    "missing": "is needed",
    "decimal_parsing": "is not a number",
    "decimal_type": "is not a number",
    "float_parsing": "is not a number",
    "float_type": "is not a number",
    "finite_number": "is not a number",
    "int_parsing": "is not a whole number",
    "int_type": "is not a whole number",
    "int_from_float": "must be a whole number",
    "bool_parsing": "is neither yes nor no",
    "bool_type": "is neither yes nor no",
    "date_parsing": "is not a day; write it as 2026-01-31",
    "date_from_datetime_parsing": "is not a day; write it as 2026-01-31",
    "datetime_parsing": "is not a time; write it as 2026-01-31T10:30+05:30",
    "datetime_from_date_parsing": "is not a time; write it as 2026-01-31T10:30+05:30",
    "uuid_parsing": "is not the id of anything",
    "literal_error": "must be one of {expected}",
    "enum": "must be one of {expected}",
    "greater_than": "must be more than {gt}",
    "greater_than_equal": "must be {ge} or more",
    "less_than": "must be less than {lt}",
    "less_than_equal": "must be {le} or less",
    "string_too_long": "is longer than {max_length} characters",
    "too_short": "needs at least {min_length}",
    "too_long": "takes at most {max_length}",
}
PERCENT = ". Write the number alone, without %"
RECORD = ("model_type", "model_attributes_type", "dict_type")


def problems(error: ValidationError, held: Capability | None = None) -> list[dict]:
    """`field` is the path for a program, `where` the same place for a person."""
    schema = held.takes.model_json_schema() if held else {}
    return [
        {"field": ".".join(map(str, e["loc"])) or "form", "where": where(e["loc"]),
         "problem": _said(e, schema)}
        for e in error.errors(include_url=False)
    ]  # fmt: skip


def where(path: tuple) -> str:
    """("holdings", 1, "average_cost") is "holdings, row 2, average cost"."""
    parts = [f"row {p + 1}" if isinstance(p, int) else p.replace("_", " ") for p in path]
    return ", ".join(parts)


def _said(e: dict, schema: dict) -> str:
    kind, about = e["type"], e.get("ctx", {})
    if kind in SAYS:
        plain = {k: f"{v:f}".rstrip("0").rstrip(".") if isinstance(v, float) else v
                 for k, v in about.items()}  # fmt: skip
        more = PERCENT if kind.endswith("_parsing") and "%" in str(e["input"]) else ""
        return SAYS[kind].format(**plain) + more
    if kind == "string_too_short":
        least = about["min_length"]
        return "is needed" if least == 1 else f"needs at least {least} characters"
    if kind == "string_pattern_mismatch":
        return at(schema, e["loc"]).get("shape") or "has a character that is not allowed here"
    if kind == "extra_forbidden":
        return f"is not known here. Known are {_names(at(schema, e['loc'][:-1]))}"
    if kind in RECORD:
        return f"is one group of values: {_names(at(schema, e['loc']))}"
    if kind == "list_type":
        inside = _names(at(schema, (*e["loc"], 0)))
        return f"is a list; each row has {inside}" if inside else "is a list"
    return e["msg"].removeprefix("Value error, ")


def _names(about: dict) -> str:
    return ", ".join(about.get("properties", ()))


def at(schema: dict, path: tuple) -> dict:
    """The part of a schema at the place of an error, or {}."""
    defs, here = schema.get("$defs", {}), schema
    for part in path:
        here = resolve(here, defs)
        inner = here.get("items") if isinstance(part, int) else here.get("properties", {}).get(part)
        here = inner or {}
    return resolve(here, defs)


def resolve(about: dict, defs: dict) -> dict:
    """The real type behind a reference or an 'or nothing'."""
    for choice in about.get("anyOf", ()):
        if choice.get("type") != "null":
            return {**resolve(choice, defs), **_extras(about)}
    for ref in (about.get("$ref"), *(a.get("$ref") for a in about.get("allOf", ()))):
        if ref:
            return {**defs[ref.rsplit("/", 1)[-1]], **_extras(about)}
    return about


def _extras(about: dict) -> dict:
    """What a field says itself counts before what its type says."""
    return {k: about[k] for k in ("widget", "yours", "shape", "all", "names") if k in about}

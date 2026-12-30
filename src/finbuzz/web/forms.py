"""A form for any capability, made from its input type, and back again.

A form starts empty, apart from usual values and what the person saved before. The example stands
beside the boxes and is put in them only when it is asked for: a page that arrives full of example
values puts words in a person's mouth.

A field may say more about itself in its schema (`json_schema_extra`):
`widget` chooses another box: long, lines (sentences, one on each line), file, idea, cards (a list
of records, each with its own boxes), rules, portfolio (your saved ones, and with `all` all of them
together) or account (those in them). `names` gives the choices of a list their names. `yours`
names what the person may have saved before (services/risk/known.py), to be filled in here; ""
stops it. `shape` says in plain words what a text must look like.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping

from finbuzz.services.kit import Capability
from finbuzz.web import typed
from finbuzz.web.problems import resolve

SIMPLE = ("string", "number", "integer")
GROUPS = ("boxes", "cards", "rules", "several")
CARDS = 3
"""Records a page has boxes for. More of them go in through the API."""


def describe(held: Capability) -> dict:
    return {
        "id": held.id, "service": held.service, "title": held.title, "does": held.does,
        "items": list(held.items), "writes": held.writes, "private": held.private,
        "explains": held.explains,
        "example": held.example, "fields": fields(held),
        "schema": held.takes.model_json_schema(),
    }  # fmt: skip


def fields(held: Capability, known: Mapping = {}, *, example: bool = False) -> list[dict]:
    """One entry for each input: what to show, what it accepts and what it starts with.

    `known` is what the person saved before. `example` puts the example in the boxes instead."""
    schema = held.takes.model_json_schema()
    whole = known.get(schema.get("yours")) or {}
    return [
        _started(
            f,
            held.example,
            known.get(f["yours"], whole.get(f["name"])),
            example,
            bool(f["yours"] or schema.get("yours")),
        )
        for f in _of(schema, schema.get("$defs", {}), "", known, True)
    ]


def _started(
    field: dict, samples: Mapping, own: object, example: bool, personal: bool
) -> dict:  # fmt: skip
    """A figure about the person starts empty. The page says what counts if it stays so."""
    usual = None if personal and field["widget"] == "number" else field["usual"]
    # The example has the id of a file or an idea that this user does not have.
    sample = None if field["widget"] in ("file", "idea") else samples.get(field["name"])
    start = sample if example else own
    return {
        **filled(field, usual if start is None else start),
        "example": "" if sample is None else as_words(sample), "own": own is not None,
    }  # fmt: skip


def leaves(shown: list[dict]) -> Iterator[dict]:
    """Every box that is sent, also those inside a group."""
    for field in shown:
        inside = [*field.get("fields", ()), *(f for card in field.get("cards", ()) for f in card)]
        if inside or field["widget"] in GROUPS:
            yield from leaves(inside)
        else:
            yield field


def unchanged(shown: list[dict], sent: Mapping[str, str]) -> list[str]:
    """The boxes that still hold what the page put in them, apart from usual values."""
    return [
        f["path"] for f in leaves(shown)
        if f["start"] not in (None, "", False, f["usual"]) and sent_as(f) == sent.get(f["path"])
    ]  # fmt: skip


CHOSEN = ("choice", "tick", "portfolio", "account")
"""Boxes where one picks from what there is. What stays there says nothing untrue of a person."""


def example_boxes(shown: list[dict]) -> Iterator[dict]:
    """The boxes of an example that state a figure or a fact."""
    return (
        f for f in leaves(shown)
        if f["widget"] not in CHOSEN and f["start"] not in (None, "", f["usual"])
    )  # fmt: skip


def still_example(held: Capability, sent: Mapping[str, str], own: Mapping = {}) -> list[str]:
    """The boxes that still hold a value of the example, and not one that the person saved."""
    found = []
    for field in example_boxes(fields(held, example=True)):
        text = sent.get(field["path"], "")
        if text != own.get(field["path"]) and _same(field, text):
            found.append(field["path"])
    return found


def _same(field: dict, text: str) -> bool:
    if field["widget"] != "number":
        return text.strip() == sent_as(field).strip()
    try:
        return float(text.replace(",", "")) == float(field["start"])
    except ValueError:
        return False


def sent_as(field: dict) -> str:
    """What a browser sends for a box that nobody touched."""
    start = field["start"]
    if field["widget"] == "tick":
        return "on" if start is True else ""
    return "" if start is None else _as_text(start)


def as_words(value: object) -> str:
    """An example in one line, to stand beside a box."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Mapping):
        return ", ".join(f"{k.replace('_', ' ')} {as_words(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return "; ".join(map(as_words, value))
    return str(value)


def _of(schema: dict, defs: dict, before: str, known: Mapping, sure: bool) -> list[dict]:
    """`sure`: these boxes are needed whatever else is typed. Those of a group that may be left
    out are not, and a browser must not ask for them."""
    needed = set(schema.get("required", ()))
    return [
        _field(name, about, defs, (name in needed, sure), before, known)
        for name, about in schema.get("properties", {}).items()
    ]


SHORT = {
    "atr": "ATR", "eps": "EPS", "epf": "EPF", "etf": "ETF", "etfs": "ETFs", "ftd": "FTD",
    "gst": "GST", "id": "ID", "isin": "ISIN", "nps": "NPS", "pb": "P/B", "pdf": "PDF", "pe": "P/E",
    "ppf": "PPF", "rsi": "RSI", "sebi": "SEBI", "sec": "SEC", "stt": "STT", "taf": "TAF",
    "us": "US", "usdinr": "USDINR",
}  # fmt: skip
"""Short names that a person reads in capitals."""


def label_of(name: str) -> str:
    """ "stt_buy" is "STT buy"."""
    text = " ".join(SHORT.get(word, word) for word in name.split("_"))
    return text[:1].upper() + text[1:]


def _field(
    name: str, about: dict, defs: dict, needed: tuple[bool, bool], before: str, known: Mapping
) -> dict:
    required, must = needed[0], all(needed)
    kind = resolve(about, defs)
    empty = any(c.get("type") == "null" for c in about.get("anyOf", ()))
    options = kind.get("enum") or ([kind["const"]] if "const" in kind else None)
    usual = about.get("default")
    if kind.get("type") == "boolean" and (empty or (before and usual)):
        options = [True, False]  # A tick cannot say "not given".
    inside = resolve(kind.get("items", {}), defs)
    widget = "choice" if options else kind.get("widget") or _widget(kind, inside, bool(before))
    field = {
        "name": name, "path": before + name, "label": label_of(name),
        "widget": widget, "help": about.get("description", ""), "options": options,
        "required": required, "must": must, "empty": empty or not required,
        "items": inside.get("type"), "whole": kind.get("type") == "integer", "usual": usual,
        "start": None, "yours": kind.get("yours", ""),
    }  # fmt: skip
    if widget == "idea":
        field["ideas"] = known.get("ideas", [])
    elif widget in ("portfolio", "account"):
        field |= _saved(field, known.get("portfolios", []), kind, known.get("practice", []))
    elif widget == "boxes":
        field["fields"] = _of(kind, defs, f"{field['path']}.", known, must)
    elif widget == "rows":
        field["columns"] = _of(inside, defs, f"{field['path']}.", known, False)
    elif widget == "cards":
        field["cards"] = [
            _of(inside, defs, f"{field['path']}.{n}.", known, must and n == 0) for n in range(CARDS)
        ]
    elif widget == "several":
        field["fields"] = _ticks(field["path"], inside["enum"], kind.get("names", {}), usual or [])
    elif widget == "rules":
        field["fields"] = [_rule(field["path"], r, inside) for r in known.get("rules", ())]
    return field


def _saved(field: dict, held: list[dict], kind: dict, names: list[str]) -> dict:
    """What can be chosen, and which one is chosen at the start: the usual one, or the only one.
    `all`: also all of them together. `plan`: a plan is asked for, and not what the person owns.
    `names`: of the practice accounts."""
    if kind.get("of") == "practice":
        return {"choices": [{"value": n, "text": n} for n in names], "none": "Your only one"}
    if field["widget"] == "account":
        names = sorted({a for p in held for a in p["accounts"]}, key=str.casefold)
        return {"choices": [{"value": n, "text": n} for n in names], "none": "All accounts"}
    choices = [{"value": p["name"], "text": p["text"]} for p in held]
    own = [p["name"] for p in held if not p["plan"]]
    if kind.get("all") and len(own) > 1:
        choices.append({"value": "*", "text": "All portfolios together, without plans"})
    none = "You have saved no portfolio yet" if not held else \
        "None" if field["usual"] == "" else "Choose a portfolio"  # fmt: skip
    fit = [p["name"] for p in held if p["plan"]] if kind.get("plan") else own
    usual = field["usual"]
    if usual and usual not in [c["value"] for c in choices if c["value"] in (*fit, "*")]:
        usual = fit[0] if len(fit) == 1 else None
    return {"choices": choices, "none": none, "usual": usual}


def _widget(kind: dict, inside: dict, in_record: bool) -> str:
    shape = kind.get("type", "object")
    if shape == "array":
        if inside.get("enum"):
            return "several"
        if inside.get("type") in SIMPLE:
            return "list"
        simple = inside.get("properties") and not in_record
        return "rows" if simple else "json"
    if shape == "object":
        return "boxes" if kind.get("properties") and not in_record else "json"
    if shape in ("number", "integer"):
        return "number"
    if shape == "boolean":
        return "tick"
    if kind.get("format") == "date":
        return "date"
    return "long" if kind.get("maxLength", 0) > 300 else "text"


def _ticks(before: str, options: list, names: Mapping, usual: list) -> list[dict]:
    """One tick for each choice of a list."""
    return [
        {"name": o, "path": f"{before}.{o}", "label": names.get(o, o), "widget": "tick", "help": "",
         "required": False, "must": False, "empty": True, "usual": o in usual, "start": None}
        for o in options
    ]  # fmt: skip


def _rule(before: str, rule: Mapping, answer: dict) -> dict:
    """One of the person's own rules: is it kept, and if not, why."""
    path, about = f"{before}.{rule['rule_id']}", answer["properties"]
    plain = {"help": "", "required": False, "must": False, "empty": True, "start": None,
             "usual": None}  # fmt: skip
    return {
        **plain, "name": rule["rule_id"], "path": path, "label": rule["text"], "widget": "boxes",
        "fields": [
            {**plain, "name": "answer", "path": f"{path}.answer", "label": "Your answer",
             "widget": "choice", "options": about["answer"]["enum"]},
            {**plain, "name": "note", "path": f"{path}.note", "widget": "text",
             "label": "Why, for an exception"},
        ],
    }  # fmt: skip


def filled(field: dict, value: object) -> dict:
    """The field with this value in its box or boxes."""
    if field["widget"] == "several":
        ticks = [{**f, "start": f["name"] in (value or [])} for f in field["fields"]]
        return {**field, "fields": ticks}
    if field["widget"] in ("boxes", "rules"):
        held = value if isinstance(value, Mapping) else {}
        return {**field, "fields": [filled(f, held.get(f["name"])) for f in field["fields"]]}
    if field["widget"] == "cards":
        held = value if isinstance(value, list) else []
        cards = [
            [filled(f, (held[n] if n < len(held) else {}).get(f["name"])) for f in card]
            for n, card in enumerate(field["cards"])
        ]
        return {**field, "cards": cards}
    return {**field, "start": _as_typed(field, value)}


def _as_typed(field: dict, value: object) -> object:
    """A value as the text that a person would type for it."""
    if value is None:
        return None
    if field["widget"] == "rows":
        return typed.as_rows(value, field["columns"]) if value else ""
    if field["widget"] in ("list", "lines"):
        return "\n".join(map(str, value))
    if field["widget"] == "json":
        return json.dumps(value, ensure_ascii=False)
    return value


def again(shown: list[dict], sent: Mapping[str, str]) -> list[dict]:
    """The same boxes as they were sent. A tick that is not sent was taken away."""
    return [
        {
            **f, "start": sent.get(f["path"], ""),
            **({"fields": again(f["fields"], sent)} if "fields" in f else {}),
            **({"cards": [again(card, sent) for card in f["cards"]]} if "cards" in f else {}),
        }
        for f in shown
    ]  # fmt: skip


def read(held: Capability, sent: Mapping[str, str], known: Mapping = {}) -> dict:
    """What a browser form sends, as values. An empty box means "not given".

    Raises typed.Unclear when a text could mean two things."""
    return _values(fields(held, known), sent, inside=False)


def _values(shown: list[dict], sent: Mapping[str, str], inside: bool) -> dict:
    given = {}
    for field in shown:
        try:
            value = _value(field, sent)
        except typed.Unclear as why:
            row = "" if why.row is None else f", row {why.row}"
            raise typed.Unclear(f"{field['label']}{row}: {why.reason}") from None
        if value is None or (inside and value is False and field["widget"] == "tick"):
            continue
        given[field["name"]] = value
    return given


def _value(field: dict, sent: Mapping[str, str]) -> object:
    text, widget = sent.get(field["path"], ""), field["widget"]
    if widget == "tick":
        return text == "on"
    if text.strip() == "":
        return _of_boxes(field, sent)
    if widget == "choice":
        # The page sends every option as text.
        return {_as_text(o): o for o in field["options"]}.get(text, text)
    if text.lstrip()[0] in "[{" and widget in ("list", "lines", "json", "rows", "boxes", "cards"):
        return _parsed(text)
    if widget == "lines":
        return [line.strip() for line in text.split("\n") if line.strip()]
    if widget == "list":
        # "1,00,000" could be one amount or three, so a number with a comma inside is refused.
        split = r"\n|(?<!\d),|,(?!\d)" if field["items"] == "string" else r"\n|,\s|\s"
        return [x.strip() for x in re.split(split, text) if x.strip()]
    if widget == "rows":
        return typed.rows(text, field["columns"])
    if widget == "number":
        return typed.number(text)
    return _parsed(text) if widget == "json" else text


def _of_boxes(field: dict, sent: Mapping[str, str]) -> object:
    """A record, or a list of them, from its boxes. None when nothing was typed."""
    if field["widget"] == "boxes":
        found = _values(field["fields"], sent, inside=True)
        return found or ({} if field["required"] else None)
    if field["widget"] == "several":
        # None ticked is a list with nothing in it, not "as usual".
        return list(_values(field["fields"], sent, inside=True))
    if field["widget"] == "cards":
        cards = [_values(card, sent, inside=True) for card in field["cards"]]
        used = [n for n, card in enumerate(cards) if card]
        if used and (gap := next((n for n in range(used[-1]) if n not in used), None)) is not None:
            raise typed.Unclear(f"row {gap + 1} is empty, but row {used[-1] + 1} is not")
        return cards[: len(used)] or None
    if field["widget"] == "rules":
        answers = _values(field["fields"], sent, inside=True)
        return [{"rule": rule, **said} for rule, said in answers.items()] or None
    return None


def _as_text(option: object) -> str:
    return str(option).lower() if isinstance(option, bool) else str(option)


def _parsed(text: str) -> object:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return text  # The input type says what is wrong with it.

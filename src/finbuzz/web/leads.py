"""A value of a result as a person reads it, and where it leads.

Days are written as in India. The id of an idea or a note, a symbol, a service, a method and an
official page are links. A link carries an id, a symbol or a market and nothing else, so it cannot
put words or figures in a form.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from urllib.parse import quote

from markupsafe import Markup

from finbuzz.data import titles
from finbuzz.data.order import INDIA
from finbuzz.services.registry import get
from finbuzz.services.words import show
from finbuzz.skills.india import overlay

_DAY = re.compile(r"\d{4}-\d\d-\d\d")
_MOMENT = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d[\d:.+Z-]*")
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_FILE = re.compile(rf"/files/{_ID.pattern}")
_NOTE = re.compile(r"[0-9a-f]{8}")
_BOTH = re.compile(r"([0-9a-f]{8}) and ([0-9a-f]{8})")
_SKILL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&.^=_-]{0,39}")
_PAGE = re.compile(r"https://[^\s\"'<>]{4,1000}")
_NAMES = re.compile(r"[a-z][a-z0-9_.-]*(?:, [a-z][a-z0-9_.-]*)*")
_CODE = re.compile(r"[A-Z]{2,}(?:_[A-Z]{2,})+")
SYMBOLS = ("Symbol", "Matched to")
NO_END = {"To": "still holds", "Until": "still holds", "True until": "still holds",
          "Left the exchange": ""}  # fmt: skip
"""What an empty end means. Any other empty value is "not known"."""
ELSEWHERE = ("US", "CRYPTO", "FX", "GLOBAL")


def cells(row: Sequence[object], table: Mapping, market: str = "IN") -> list[str]:
    names, units = table["columns"], table.get("units") or []
    if "Market" in names:
        market = str(row[names.index("Market")])
    return [
        cell(v, names[n] if n < len(names) else "", units[n] if n < len(units) else "", market)
        for n, v in enumerate(row)
    ]


def spoken(value: object) -> object:
    """TRADING_ALLOWED is a word for programs. A person reads "Trading allowed"."""
    if isinstance(value, str) and _CODE.fullmatch(value):
        return value.replace("_", " ").capitalize()
    return value


def cell(value: object, name: str = "", unit: str = "", market: str = "IN") -> str:
    """The value of a fact or a table. `name` is its label or column."""
    if value is None and name in NO_END:
        return NO_END[name]
    if not isinstance(value, str) or unit:
        return show(value, unit)
    if _DAY.fullmatch(value) or _MOMENT.fullmatch(value):
        return _in_india(value)
    if _PAGE.fullmatch(value):
        text = value if len(value) <= 60 else f"{value[:59]}…"
        return Markup('<a href="{}" rel="noreferrer noopener" target="_blank">{}</a>').format(
            value, text
        )
    if name == "Address" and _FILE.fullmatch(value):
        return _to(value, "open")
    if name == "Idea" and _ID.fullmatch(value):
        return _to(f"/capabilities/journal.idea?idea={value}", value[:8])
    if name == "Into the journal" and _ID.fullmatch(value):
        return _to(f"/capabilities/journal.from_file?file={value}", "choose what to take over")
    if name == "Note" and _NOTE.fullmatch(value):
        return _to(f"/capabilities/memory.history?note={value}", value)
    if name == "Ids" and (both := _BOTH.fullmatch(value)):
        one, other = (_to(f"/capabilities/memory.history?note={n}", n) for n in both.groups())
        settle = f"/capabilities/memory.both_right?first={both[1]}&second={both[2]}"
        return Markup("{} and {}, or {}").format(one, other, _to(settle, "both are right"))
    if name == "Skill" and _SKILL.fullmatch(value):
        return _to(f"/skills/{value}", value)
    if _CODE.fullmatch(value) and name not in SYMBOLS:
        return spoken(value)
    if name in SYMBOLS and _SYMBOL.fullmatch(value):
        there = f"&market={market}" if market in ELSEWHERE else ""
        return _to(f"/capabilities/data.prices?symbol={quote(value, safe='')}{there}", value)
    if _NAMES.fullmatch(value) and ("." in value or "-" in value):
        return Markup(", ").join(_named(n) for n in value.split(", "))
    return value


CHECKS = (
    ("Is it more than luck?", "robust"), ("Look at the unseen days", "unseen"),
    ("Score this backtest", "expert"), ("Evidence for this strategy", "evidence"),
)  # fmt: skip


def _of_a_test(run: Mapping, data: Mapping) -> list[tuple[str, str]]:
    """The checks of a backtest, from its own page and from that of each check."""
    ref = "backtest.run" if run["ref"].startswith("backtest-") else run["ref"]
    if not ref.startswith("backtest.") or not (data.get("try_id") or run["kind"] == "workflow"):
        return []
    return [(text, f"backtest.{name}?run={run['id']}") for text, name in CHECKS
            if ref != f"backtest.{name}"]  # fmt: skip


def after(run: Mapping) -> list[dict]:
    """What can be done next with a finished result: links that carry nothing but an id."""
    payload = (run["result"] or {}).get("payload") or {}
    if run["status"] != "done" or run["kind"] not in ("service", "workflow") or not payload:
        return []
    data, made = payload.get("data") or {}, []
    if run["ref"].startswith("portfolio.") and data.get("plans"):
        made.append(("Save one of these plans", f"portfolio.save_plan?run={run['id']}"))
    if run["ref"] == "report.make" and _ID.fullmatch(str(data.get("proof"))):
        made.append(("Check this report", f"report.verify?file={data['proof']}"))
    if run["ref"] == "data.rule":
        made += _pages_behind(data)
    made += _of_a_test(run, data)
    if not run["ref"].startswith("report"):
        made.append(("Make a report of this", f"report.make?run={run['id']}"))
    return [{"text": text, "where": f"/capabilities/{where}"} for text, where in made]


MOST_RULES = 3


def _pages_behind(data: Mapping) -> list[tuple[str, str]]:
    """From a figure of the rule book to the page of the official paper the person saved."""
    on = f"&on={data['on']}" if _DAY.fullmatch(str(data.get("on"))) else ""
    figures = [r for r in data.get("rules") or [] if type(r["value"]) in (int, float)]
    return [
        (f"Find {titles.of_rule(r['name'])} in your saved rule documents",
         f"research.rule_page?rule={quote(r['name'], safe='')}{on}")
        for r in figures[:MOST_RULES]
    ]  # fmt: skip


def _named(name: str) -> str:
    if get(name):
        return _to(f"/capabilities/{name}", name)
    return _to(f"/skills/{name}", name) if "-" in name and overlay(name) else name


def _to(where: str, text: str) -> Markup:
    return Markup('<a href="{}">{}</a>').format(where, text)


def _in_india(value: str) -> str:
    try:
        if _DAY.fullmatch(value):
            return _day(date.fromisoformat(value))
        at = datetime.fromisoformat(value)
    except ValueError:
        return value
    at = at.astimezone(INDIA) if at.tzinfo else at
    return f"{_day(at)}, {at:%H:%M}"


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"

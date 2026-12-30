"""Turns a template and values into a page."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from fastapi import Request, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from finbuzz.services.words import exact, indian, show, signs
from finbuzz.web.draw import chart
from finbuzz.web.leads import cell, cells, spoken
from finbuzz.web.once import form_key
from finbuzz.web.said import values

_templates = Jinja2Templates(directory=Path(__file__).with_name("templates"))
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
# A line with bars, a line of dashes, and more lines with bars: a table as models write it.
_TABLE = re.compile(
    r"^[ \t]*\|[^\n]*\|[ \t]*\n[ \t]*\|(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*"
    r"(?:\n[ \t]*\|[^\n]*\|[ \t]*)*\n?",
    re.MULTILINE,
)


def model_text(text: str) -> Markup:
    """Everything a model wrote is escaped first. Only **bold** and tables are then allowed."""
    safe = _TABLE.sub(_table, str(escape(indian(str(text)))))
    return Markup(_BOLD.sub(r"<strong>\1</strong>", safe))


def _table(found: re.Match) -> str:
    head, _, *rows = ([c.strip() for c in line.strip().strip("|").split("|")]
                      for line in found[0].strip().split("\n"))  # fmt: skip
    names = "".join(f'<th scope="col">{c}</th>' for c in head)
    body = "".join(f"<tr>{''.join(f'<td>{c}</td>' for c in row)}</tr>" for row in rows)
    return (
        f'<div class="scroll"><table><thead><tr>{names}</tr></thead><tbody>{body}</tbody></table>'
        "</div>"
    )


def _when(at: datetime | None) -> str:
    return at.astimezone().strftime("%d %b %Y, %H:%M") if at else ""


def named(sources: list[dict]) -> list[str]:
    """Each source once, however many of its values went into the result."""
    return list(dict.fromkeys(f"{s['provider']}, {s['dataset']}" for s in sources))


def said(asked: dict) -> list[dict]:
    """What the yes to this question covers."""
    inner = {"version"} if asked["action"] == "risk.allow_orders" else set()
    return values({n: v for n, v in asked["given"].items() if n not in inner})


_templates.env.globals["form_key"] = form_key
_templates.env.filters["said"] = said
_templates.env.filters["model_text"] = model_text
_templates.env.filters["when"] = _when
_templates.env.filters["show"] = show
_templates.env.filters["chart"] = chart
_templates.env.filters["cell"] = cell
_templates.env.filters["cells"] = cells
_templates.env.filters["signs"] = signs
_templates.env.filters["exact"] = exact
_templates.env.filters["named"] = named
_templates.env.filters["spoken"] = spoken


def page(request: Request, name: str, status: int = 200, **values: object) -> Response:
    return _templates.TemplateResponse(request, name, values, status_code=status)

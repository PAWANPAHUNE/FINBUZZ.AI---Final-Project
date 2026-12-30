"""One report as an HTML file that needs nothing else: no script, no picture, no web address.

Each figure links to how it was worked out, and from there to its sources. `data-f` lets the
verifier find every figure again.
"""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

from finbuzz.services.reports import chart
from finbuzz.services.reports.content import Cell, Grid, Report, Section, used
from finbuzz.services.reports.hindi import English
from finbuzz.services.reports.place import Figure, Line, Name
from finbuzz.services.reports.words import EMPTY, About, Head
from finbuzz.services.words import exact

STYLE = """
:root{color-scheme:light dark}
body{font:16px/1.55 system-ui,"Kohinoor Devanagari","Noto Sans Devanagari",sans-serif;
max-width:62rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.6rem}h2{font-size:1.25rem;margin-top:2rem}h3{font-size:1rem}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid #8886;padding:.35rem .5rem;text-align:left;vertical-align:top}
.scroll{overflow-x:auto}.flag{border-left:4px solid #b45309;padding:.4rem .8rem}
.quiet{opacity:.75;font-size:.9rem}a.f{color:inherit;text-decoration-style:dotted}
:target{background:#fde04766}dt{font-weight:600}dd{margin:0 0 .5rem}
@media print{.scroll{overflow:visible}}
"""


def render(made: Report, about: About, tongue: English) -> str:
    t = tongue.label
    title = escape(t(made.title))
    parts = [
        f'<!doctype html>\n<html lang="{tongue.code}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>{title}</title><style>{STYLE}{chart.STYLE}</style></head><body><main>",
        f"<h1>{title}</h1>",
        f"<p>{escape(exact(made.asked))}</p>" if made.asked else "",
        *(f'<p class="flag">{escape(w)}</p>' for w in about.warnings[tongue.code]),
        _heads(about.heads[tongue.code]),
        *(_section(s, tongue) for s in made.sections),
        _lines("Left out", made.left_out, tongue),
        _origins(made, tongue),
        _sources(about, tongue),
        f"<h2>{escape(t('When this no longer holds'))}</h2>",
        _list(escape(x) for x in about.void_when[tongue.code]),
        f"<h2>{escape(t('How to check this report'))}</h2>",
        *(f"<p>{escape(x)}</p>" for x in about.checking[tongue.code]),
        "</main></body></html>\n",
    ]
    return "\n".join(p for p in parts if p)


def _heads(heads: Iterable[Head]) -> str:
    rows = "".join(f"<dt>{escape(h.label)}</dt><dd>{escape(h.text)}</dd>" for h in heads)
    return f"<dl class='quiet'>{rows}</dl>"


def _section(s: Section, tongue: English) -> str:
    t = tongue.label
    out = [f"<section><h2>{escape(t(s.title))}</h2>"]
    out += [f"<p>{_line(line, tongue)}</p>" for line in s.lines]
    if s.facts:
        rows = "".join(
            f"<dt>{escape(t(label))}</dt><dd>{_cell(cell, tongue)}"
            f"{f' <span class=quiet>{escape(t(how))}</span>' if how else ''}</dd>"
            for label, cell, how in s.facts
        )
        out.append(f"<dl>{rows}</dl>")
    for grid in s.grids:
        if not grid.rows:
            out.append(f"<h3>{escape(t(grid.title))}</h3><p>{escape(t(EMPTY))}</p>")
            continue
        head = "".join(f'<th scope="col">{escape(t(c))}</th>' for c in grid.columns)
        body = "".join(
            f"<tr>{''.join(f'<td>{_cell(c, tongue)}</td>' for c in row)}</tr>" for row in grid.rows
        )
        out.append(f"<h3>{escape(t(grid.title))}</h3>{_picture(grid, tongue)}")
        out.append(f"<div class='scroll'><table><thead><tr>{head}</tr></thead>"
                   f"<tbody>{body}</tbody></table></div>")  # fmt: skip
    if s.notes:
        out.append(f"<h3>{escape(t('Good to know'))}</h3>")
        out.append(_list(_line(n, tongue) for n in s.notes))
    return "\n".join([*out, "</section>"])


def _picture(grid: Grid, tongue: English) -> str:
    if grid.picture is None:
        return ""
    names = [tongue.label(n) for n in grid.picture.names]
    return chart.svg(grid.picture, f"{tongue.label(grid.title)}: {', '.join(names)}", names)


def _lines(title: str, lines: Iterable[Line], tongue: English) -> str:
    shown = [_line(x, tongue) for x in lines]
    return f"<h2>{escape(tongue.label(title))}</h2>{_list(shown)}" if shown else ""


def _list(items: Iterable[str]) -> str:
    return f"<ul>{''.join(f'<li>{i}</li>' for i in items)}</ul>"


def _line(line: Line, tongue: English) -> str:
    return "".join(_piece(p, tongue) for p in tongue.line(line))


def _piece(piece: object, tongue: English) -> str:
    if isinstance(piece, Figure):
        shown = escape(tongue.figure(piece))
        return f'<a class="f" data-f="{piece.ref}" href="#{piece.origin}">{shown}</a>'
    return escape(piece.seen if isinstance(piece, Name) else str(piece))


def _cell(cell: Cell, tongue: English) -> str:
    if isinstance(cell, Line):
        return _line(cell, tongue)
    return escape(tongue.label(cell)) if isinstance(cell, str) else _piece(cell, tongue)


def _origins(made: Report, tongue: English) -> str:
    t = tongue.label
    rows = "".join(
        f'<tr id="{o.ref}"><td>{escape(" · ".join(t(x) for x in o.labels))}</td>'
        f"<td>{escape(t(o.how))}</td><td>"
        f"{' '.join(f'<a href="#s{n + 1}">S{n + 1}</a>' for n in o.sources)}</td></tr>"
        for o in used(made)
    )
    heads = "".join(f'<th scope="col">{escape(t(x))}</th>'
                    for x in ("Figure", "How it was worked out",
                              "Sources of this part"))  # fmt: skip
    return (f"<h2>{escape(t('Where each figure comes from'))}</h2><div class='scroll'><table>"
            f"<thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table></div>")  # fmt: skip


def _sources(about: About, tongue: English) -> str:
    t = tongue.label
    heads = "".join(f'<th scope="col">{escape(t(x))}</th>'
                    for x in ("Source", "Data", "Fetched at", "Terms"))  # fmt: skip
    rows = "".join(
        f'<tr id="s{n}"><th scope="row">S{n}</th>'
        f"{''.join(f'<td>{escape(x)}</td>' for x in row)}</tr>"
        for n, row in enumerate(about.sources, 1)
    )
    return (f"<h2>{escape(t('Sources'))}</h2><div class='scroll'><table><thead><tr><td></td>{heads}"
            f"</tr></thead><tbody>{rows}</tbody></table></div>")  # fmt: skip

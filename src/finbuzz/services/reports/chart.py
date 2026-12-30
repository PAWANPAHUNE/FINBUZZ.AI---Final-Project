"""A chart of a result, laid out once in plain numbers for the page and the PDF alike.

It is drawn from the saved run and nothing is smoothed, joined over a gap or left out in silence.
What cannot be drawn truly here is not drawn: the report then says that it is in the run.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape

from finbuzz.services.words import show

KINDS = ("line", "area")
MOST_LINES = 4
"""More lines than this cannot be told apart on paper."""
LIGHT = ("#257de0", "#f47230", "#00b894", "#f2a600")
DARK = ("#338ced", "#e76624", "#00a888", "#d28e05")
"""The colours of the app, in its order."""
WIDE, HIGH, LEFT, RIGHT, TOP, BOTTOM = 720, 230, 76, 708, 10, 200
STYLE = (
    ":root{" + "".join(f"--k{n}:light-dark({a},{b});"
                       for n, (a, b) in enumerate(zip(LIGHT, DARK, strict=True))) + "}"
    ".chart{display:block;width:100%;min-width:30rem;height:auto;font-size:12px}"
    ".chart text{fill:currentColor;opacity:.75}.chart .rule{stroke:#8885}"
    ".chart .line{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}"
    ".key{display:inline-block;width:1.4rem;border-top:3px solid;vertical-align:middle;"
    "margin:0 .4rem 0 0}.keys span+span{margin-left:0}.keys b{font-weight:400;margin-right:1rem}"
)  # fmt: skip

Point = tuple[float, float]


@dataclass(frozen=True)
class Drawing:
    """Places go from 0 to 1, from the left and from the bottom."""

    kind: str
    names: tuple[str, ...]
    lines: tuple[tuple[tuple[Point, ...], ...], ...]
    """For each name its pieces. A value that is not known ends a piece."""
    heights: tuple[tuple[float, str], ...]
    days: tuple[tuple[float, str], ...]
    zero: float
    """Where the fill of an area begins."""


@dataclass(frozen=True)
class End:
    """One value that the table under a chart names: which, and its place in the saved lists."""

    which: str
    at: int


def number(value: object) -> float | None:
    """A saved figure as a number. Exact ones are saved as text."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        found = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return found if math.isfinite(found) else None


def lay_out(chart: Mapping) -> Drawing | None:
    """None when this chart cannot be drawn truly in a report."""
    days, series = _days(chart.get("x") or []), dict(chart.get("series") or {})
    fits = chart.get("kind", "line") in KINDS and not chart.get("marks")
    if not fits or not days or not 1 <= len(series) <= MOST_LINES:
        return None
    rows = {n: [number(v) for v in vs] for n, vs in series.items()}
    if any(len(vs) != len(days) or all(v is None for v in vs) for vs in rows.values()):
        return None
    if any(v is not None and n is None for name in rows
           for v, n in zip(series[name], rows[name], strict=True)):  # fmt: skip
        return None  # Something stands there that is no number.
    known = [v for vs in rows.values() for v in vs if v is not None]
    kind = chart.get("kind", "line")
    ticks = steps(min(known + [0.0] * (kind == "area")), max(known + [0.0] * (kind == "area")))
    low, high = ticks[0], ticks[-1]

    def up(value: float) -> float:
        return (value - low) / (high - low)

    unit = chart.get("unit", "")
    span = (days[-1] - days[0]).days
    return Drawing(
        kind=kind, names=tuple(rows),
        lines=tuple(_pieces([((d - days[0]).days / span, None if v is None else up(v))
                             for d, v in zip(days, vs, strict=True)]) for vs in rows.values()),
        heights=tuple((up(t), show(t, unit if unit in ("%", "INR", "USD") else "")) for t in ticks),
        days=tuple((n / span, (days[0] + timedelta(n)).isoformat()) for n in _spread(span)),
        zero=min(max(up(0.0), 0.0), 1.0),
    )  # fmt: skip


def ends(values: Sequence) -> list[End]:
    """The values worth naming: the first and the last, and the lowest and the highest."""
    held = [(n, v) for n, v in enumerate(map(number, values)) if v is not None]
    if not held:
        return []
    return [End("First", held[0][0]), End("Lowest", min(held, key=lambda p: p[1])[0]),
            End("Highest", max(held, key=lambda p: p[1])[0]), End("Last", held[-1][0])]  # fmt: skip


def _days(x: Sequence) -> list[date]:
    """Empty unless these are two or more days, each after the one before."""
    try:
        days = [date.fromisoformat(str(v)[:10]) for v in x]
    except ValueError:
        return []
    rising = all(a < b for a, b in zip(days, days[1:], strict=False))
    return days if len(days) > 1 and rising else []


def _pieces(points: Sequence[tuple[float, float | None]]) -> tuple[tuple[Point, ...], ...]:
    pieces: list[list[Point]] = [[]]
    for x, y in points:
        if y is None:
            pieces.append([])
        else:
            pieces[-1].append((x, y))
    return tuple(tuple(p) for p in pieces if p)


def _spread(span: int) -> list[int]:
    return sorted({0, span} if span < 3 else {0, round(span / 3), round(span * 2 / 3), span})


def steps(low: float, high: float, count: int = 4) -> list[float]:
    """Round values that cover the range."""
    if high <= low:
        high, low = high + (abs(high) or 1) * 0.05, low - (abs(low) or 1) * 0.05
    raw = (high - low) / count
    size = 10 ** math.floor(math.log10(raw))
    step = next(size * m for m in (1, 2, 2.5, 5, 10) if size * m >= raw * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(n * step, 10) for n in range(first, last + 1)]


def svg(drawing: Drawing, said: str, names: Sequence[str]) -> str:
    """The picture for the page, with a name for a reader who does not see it."""

    def across(x: float) -> float:
        return LEFT + x * (RIGHT - LEFT)

    def down(y: float) -> float:
        return BOTTOM - y * (BOTTOM - TOP)

    parts = [f'<line class="rule" x1="{LEFT}" x2="{RIGHT}" y1="{down(y):.1f}" y2="{down(y):.1f}"/>'
             f'<text x="{LEFT - 8}" y="{down(y) + 4:.1f}" text-anchor="end">{escape(t)}</text>'
             for y, t in drawing.heights]  # fmt: skip
    for n, (x, day) in enumerate(drawing.days):
        side = "start" if n == 0 else "end" if n == len(drawing.days) - 1 else "middle"
        parts.append(f'<text x="{across(x):.1f}" y="{BOTTOM + 20}" text-anchor="{side}">{day}'
                     "</text>")  # fmt: skip
    for n, pieces in enumerate(drawing.lines):
        for piece in pieces:
            path = " ".join(f"{across(x):.2f},{down(y):.2f}" for x, y in piece)
            if drawing.kind == "area":
                base = down(drawing.zero)
                parts.append(
                    f'<polygon fill="var(--k{n})" opacity=".12" points="{across(piece[0][0]):.2f},'
                    f'{base:.2f} {path} {across(piece[-1][0]):.2f},{base:.2f}"/>'
                )
            if len(piece) == 1:
                x, y = piece[0]
                parts.append(f'<circle fill="var(--k{n})" r="3" cx="{across(x):.2f}" '
                             f'cy="{down(y):.2f}"/>')  # fmt: skip
            else:
                parts.append(f'<polyline class="line" stroke="var(--k{n})" points="{path}"/>')
    picture = (f'<div class="scroll"><svg class="chart" viewBox="0 0 {WIDE} {HIGH}" role="img" '
               f'aria-label="{escape(said)}">{"".join(parts)}</svg></div>')  # fmt: skip
    if len(names) < 2:
        return picture
    keys = "".join(f'<span class="key" style="border-color:var(--k{n})"></span><b>{escape(name)}'
                   "</b>" for n, name in enumerate(names))  # fmt: skip
    return f'<p class="keys quiet">{keys}</p>{picture}'

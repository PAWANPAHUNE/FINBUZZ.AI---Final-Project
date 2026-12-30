"""Draws the charts of an answer on the server, as SVG without any script.

Every drawing has its figures beside it as a table, a name for each point under the pointer, and
says it when something could not be drawn.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date

from markupsafe import Markup

from finbuzz.services.words import show

WIDE, HIGH = 760, 300
LEFT, RIGHT, TOP, BOTTOM = 72, 744, 14, 268
MOST_SERIES = 8
CANDLE = ("open", "high", "low", "close")
LINE_HEIGHT = 13


def chart(held: Mapping) -> Markup:
    """The drawing, its legend, and the same figures as a table."""
    x, series = list(held.get("x") or []), dict(held.get("series") or {})
    kind, unit = held.get("kind", "line"), held.get("unit", "")
    title, table = str(held.get("title", "")), _table(x, series, unit)
    numbers = {k: [_number(v) for v in vs] for k, vs in series.items()}
    if not x or not any(v is not None for vs in numbers.values() for v in vs):
        return Markup("<h2>{}</h2><p class=quiet>There are no figures to draw.</p>").format(title)
    if any(len(vs) != len(x) for vs in numbers.values()):
        return Markup("<h2>{}</h2><p class=quiet>This chart could not be drawn: its rows do not "
                      "have the same length.</p>").format(title)  # fmt: skip
    drawn = dict(list(numbers.items())[:MOST_SERIES])
    marks = [m for m in held.get("marks") or [] if _number(m.get("y")) is not None]
    heat = kind == "heat"
    inside = _heat(x, numbers, unit) if heat else _plot(kind, x, drawn, marks, unit)
    names = [] if heat else [n for n in drawn if kind != "candles" or n not in CANDLE]
    lost = "" if heat or len(drawn) == len(numbers) else Markup(
        '<p class="quiet">Only the first {} rows are drawn. The table has all.</p>'
    ).format(MOST_SERIES)  # fmt: skip
    return Markup(
        '<h2>{}</h2><figure class="chart">{}<svg viewBox="0 0 {} {}" role="img" aria-label="{}">'
        "{}</svg></figure>{}<details><summary>The figures of this chart</summary>{}</details>"
    ).format(title, _legend(kind, names), WIDE, HIGH, title, inside, lost, table)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _name(value: object) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return str(value)


def _table(x: Sequence, series: Mapping[str, Sequence], unit: str) -> Markup:
    row = Markup("").join
    head = row(Markup('<th scope="col">{}</th>').format(k) for k in series)
    body = row(
        Markup("<tr><td>{}</td>{}</tr>").format(
            _name(at), row(Markup("<td>{}</td>").format(show(vs[n], unit) if n < len(vs) else "")
                           for vs in series.values())
        )
        for n, at in enumerate(x)
    )  # fmt: skip
    return Markup('<div class="scroll"><table><thead><tr><th scope="col"></th>{}</tr></thead>'
                  "<tbody>{}</tbody></table></div>").format(head, body)  # fmt: skip


def _legend(kind: str, names: Sequence[str]) -> Markup:
    candles = kind == "candles"
    if len(names) < 2 and not candles:
        return Markup("")
    keys = [Markup('<span class="key up"></span>closed higher <span class="key down"></span>'
                   "closed lower")] if candles else []  # fmt: skip
    keys += [Markup('<span class="key k{}"></span>{}').format(n, name)
             for n, name in enumerate(names, 2 if candles else 1)]  # fmt: skip
    return Markup('<p class="legend">{}</p>').format(Markup(" ").join(keys))


def steps(low: float, high: float, count: int = 5) -> list[float]:
    """Round values that cover the range."""
    if high <= low:
        high, low = high + (abs(high) or 1) * 0.05, low - (abs(low) or 1) * 0.05
    raw = (high - low) / count
    size = 10 ** math.floor(math.log10(raw))
    step = next(size * m for m in (1, 2, 2.5, 5, 10) if size * m >= raw * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(n * step, 10) for n in range(first, last + 1)]


def _plot(kind: str, x: Sequence, series: dict, marks: Sequence[Mapping], unit: str) -> Markup:
    values = [v for vs in series.values() for v in vs if v is not None]
    values += [_number(m["y"]) for m in marks]
    if kind in ("bar", "area", "pie"):
        values.append(0.0)
    ticks = steps(min(values), max(values))
    low, high = ticks[0], ticks[-1]
    slot = (RIGHT - LEFT) / len(x)

    def across(n: int) -> float:
        return LEFT + slot * (n + 0.5)

    def up(value: float) -> float:
        return BOTTOM - (value - low) / (high - low) * (BOTTOM - TOP)

    parts = [_axes(x, ticks, across, up, unit)]
    if kind == "candles":
        parts.append(_candles(series, across, up, slot))
    elif kind in ("bar", "pie"):
        parts.append(_bars(series, across, up, slot))
    else:
        for n, vs in enumerate(series.values(), 1):
            parts.append(_line(kind, n, vs, across, up))
    parts += [_marks(marks, x, across, up), _names(x, series, slot, unit)]
    return Markup("").join(parts)


def _axes(x: Sequence, ticks: Sequence[float], across, up, unit: str) -> Markup:
    held = [
        Markup('<line class="grid" x1="{}" x2="{}" y1="{:.1f}" y2="{:.1f}"/>'
               '<text x="{}" y="{:.1f}" text-anchor="end">{}</text>').format(
            LEFT, RIGHT, up(t), up(t), LEFT - 8, up(t) + 4, show(t, unit if unit != "INR" else ""))
        for t in ticks
    ]  # fmt: skip
    most = min(5, len(x))
    at = sorted({round(k * (len(x) - 1) / max(most - 1, 1)) for k in range(most)})
    for n in at:
        ends = {0: "start", len(x) - 1: "end"} if len(x) > most else {}
        held.append(Markup('<text x="{:.1f}" y="{}" text-anchor="{}">{}</text>').format(
            across(n), BOTTOM + 20, ends.get(n, "middle"), _name(x[n])[:24]))  # fmt: skip
    return Markup("").join(held)


def _line(kind: str, n: int, values: Sequence[float | None], across, up) -> Markup:
    runs: list[list[tuple[float, float]]] = [[]]
    for k, v in enumerate(values):
        if v is None:
            runs.append([])
        else:
            runs[-1].append((across(k), up(v)))
    held = []
    for run in filter(None, runs):
        if kind == "scatter" or len(run) == 1:
            held += [Markup('<circle class="k{}" cx="{:.1f}" cy="{:.1f}" r="4"/>').format(n, a, b)
                     for a, b in run]  # fmt: skip
            continue
        way = "L".join(f"{a:.1f} {b:.1f}" for a, b in run)
        if kind == "area":
            held.append(Markup('<path class="fill k{}" d="M{}L{:.1f} {:.1f}L{:.1f} {:.1f}Z"/>')
                        .format(n, way, run[-1][0], up(0), run[0][0], up(0)))  # fmt: skip
        held.append(Markup('<path class="line k{}" d="M{}"/>').format(n, way))
    return Markup("").join(held)


def _bars(series: dict, across, up, slot: float) -> Markup:
    wide = max(1.0, min(40.0, slot * 0.8 / len(series)))
    held = []
    for n, vs in enumerate(series.values()):
        for k, v in enumerate(vs):
            if v is None:
                continue
            left = across(k) + (n - len(series) / 2) * wide
            top, foot = sorted((up(v), up(0)))
            held.append(Markup('<rect class="k{}" x="{:.1f}" y="{:.1f}" width="{:.1f}" '
                               'height="{:.1f}"/>').format(
                n + 1, left, top, max(wide - 1, 1), max(foot - top, 0.5)))  # fmt: skip
    return Markup("").join(held)


def _candles(series: dict, across, up, slot: float) -> Markup:
    if not set(CANDLE) <= series.keys():
        return Markup("")
    wide, held = max(1.5, min(14.0, slot * 0.65)), []
    for k, (o, h, low, c) in enumerate(zip(*(series[name] for name in CANDLE), strict=True)):
        if None in (o, h, low, c):
            continue
        at, top, foot = across(k), up(max(o, c)), up(min(o, c))
        held.append(Markup(
            '<g class="{}"><line x1="{:.1f}" x2="{:.1f}" y1="{:.1f}" y2="{:.1f}"/><rect '
            'x="{:.1f}" y="{:.1f}" width="{:.1f}" height="{:.1f}"/></g>'
        ).format("up" if c >= o else "down", at, at, up(h), up(low), at - wide / 2, top, wide,
                 max(foot - top, 1)))  # fmt: skip
    # Averages and other lines beside the four prices of the day.
    others = [vs for name, vs in series.items() if name not in CANDLE]
    held += [_line("line", n, vs, across, up) for n, vs in enumerate(others, 2)]
    return Markup("").join(held)


def _marks(marks: Sequence[Mapping], x: Sequence, across, up) -> Markup:
    place, held, used = {str(at): n for n, at in enumerate(x)}, [], []
    for m in sorted(marks, key=lambda m: _number(m["y"]) or 0, reverse=True):
        at, height = place.get(str(m.get("x"))), up(_number(m["y"]) or 0)
        label = str(m.get("label", ""))[:60]
        text = height - 5
        while any(abs(text - other) < LINE_HEIGHT for other in used):
            text += 2
        used.append(text)
        if at is None:
            held.append(Markup('<line class="level" x1="{}" x2="{}" y1="{:.1f}" y2="{:.1f}"/>'
                               '<text class="mark" x="{}" y="{:.1f}">{}</text>').format(
                LEFT, RIGHT, height, height, LEFT + 6, text, label))  # fmt: skip
        else:
            side = "end" if across(at) > (LEFT + RIGHT) / 2 else "start"
            held.append(Markup('<circle class="point" cx="{:.1f}" cy="{:.1f}" r="4"/><text '
                               'class="mark" x="{:.1f}" y="{:.1f}" text-anchor="{}">{}</text>')
                        .format(across(at), height, across(at), text - 4, side, label))  # fmt: skip
    return Markup("").join(held)


def _names(x: Sequence, series: dict, slot: float, unit: str) -> Markup:
    """What the pointer shows for each place along the chart."""
    held = []
    for k, at in enumerate(x):
        lines = [_name(at)] + [f"{name}: {show(vs[k], unit)}" for name, vs in series.items()]
        held.append(Markup('<rect class="spot" x="{:.1f}" y="{}" width="{:.1f}" height="{}">'
                           "<title>{}</title></rect>").format(
            LEFT + slot * k, TOP, slot, BOTTOM - TOP, "\n".join(lines)))  # fmt: skip
    return Markup("").join(held)


def _heat(x: Sequence, series: dict, unit: str) -> Markup:
    most = max((abs(v) for vs in series.values() for v in vs if v is not None), default=0) or 1
    left = 150
    wide, high = (RIGHT - left) / len(x), (BOTTOM - TOP) / len(series)
    held = []
    for r, (name, vs) in enumerate(series.items()):
        top = TOP + r * high
        held.append(Markup('<text x="{}" y="{:.1f}" text-anchor="end">{}</text>').format(
            left - 8, top + high / 2 + 4, name[:22]))  # fmt: skip
        for k, v in enumerate(vs):
            if v is None:
                continue
            held.append(Markup(
                '<rect class="{}" fill-opacity="{:.2f}" x="{:.1f}" y="{:.1f}" width="{:.1f}" '
                'height="{:.1f}"><title>{}</title></rect>'
            ).format("k1" if v >= 0 else "k8", 0.15 + 0.85 * abs(v) / most, left + k * wide, top,
                     max(wide - 2, 1), max(high - 2, 1),
                     f"{name}, {_name(x[k])}: {show(v, unit)}"))  # fmt: skip
    for k in sorted({0, len(x) // 2, len(x) - 1}):
        held.append(Markup('<text x="{:.1f}" y="{}" text-anchor="middle">{}</text>').format(
            left + (k + 0.5) * wide, BOTTOM + 20, _name(x[k])[:16]))  # fmt: skip
    return Markup("").join(held)

"""Draws candles as chart programs do, so that what a reader finds can be held against the truth.

These are our own drawings in the colours of common programs, not screenshots of them."""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter, MaxNLocator


@dataclass(frozen=True)
class Style:
    paper: str = "#ffffff"
    ink: str = "#4a4e59"
    grid: str = "#e6e9f0"
    up: str = "#26a69a"
    down: str = "#ef5350"
    hollow: str = ""
    """'up': rising candles are only an outline. 'app': an outline when it closed above its open,
    in the colour of the move since the close before."""
    side: str = "right"
    averages: tuple[tuple[int, str], ...] = ()
    volume: str = ""
    """'over': bars behind the candles at the bottom. 'below': in a field of their own."""
    label: bool = False
    line: str = ""
    filled: bool = False
    log: bool = False
    size: tuple[int, int] = (1280, 720)
    digits: int = 2
    indian: bool = False
    letters: int = 11
    title: str = "Example Ltd, one day"


STYLES = {
    "light": Style(volume="over", label=True),
    "dark": Style("#131722", "#b2b5be", "#232733", volume="over", label=True),
    "light with averages": Style(averages=((20, "#2962ff"), (50, "#ff9800")), label=True),
    "dark with averages": Style("#131722", "#b2b5be", "#232733",
                                averages=((20, "#f0c419"), (50, "#b36bff"))),
    "green and red, volume below": Style(up="#0a8f3c", down="#d91e2a", volume="below", digits=0),
    "axis on the left": Style(side="left", up="#089981", down="#f23645", grid="#dddddd"),
    "outlines": Style(up="#000000", down="#c00000", hollow="up", ink="#000000"),
    "outlines of an app": Style(hollow="app"),
    "black and white": Style(up="#000000", down="#000000", hollow="up", grid="#cccccc"),
    "blue and red": Style(up="#2f6fde", down="#e0483e", side="left", size=(1000, 620), digits=0),
    "no grid": Style(grid="", up="#12a150", down="#e5484d", indian=True),
    "logarithmic": Style(log=True, volume="over"),
    "small": Style(size=(760, 460), letters=9),
    "large": Style(size=(2200, 1200), letters=16, volume="over", label=True),
    "line": Style(line="#2962ff"),
    "line with a filled area": Style(line="#0f9d58", filled=True, digits=0),
    "dark line": Style("#101418", "#c5c8ce", "#22272e", line="#4ea1ff"),
}  # fmt: skip


def grouped(value: float, digits: int, indian: bool) -> str:
    text = f"{value:,.{digits}f}"
    if not indian or value < 100_000:
        return text
    whole, dot, rest = f"{value:.{digits}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    pairs = [head[max(i - 2, 0) : i] for i in range(len(head), 0, -2)][::-1]
    return ",".join([*pairs, tail]) + dot + rest


def draw(rows: Sequence[tuple[float, float, float, float, float]], style: Style, *,
         names: Sequence[str] = (), jpeg: int = 0) -> bytes:  # fmt: skip
    """`rows` are open, high, low, close and volume, oldest first."""
    wide, high = style.size
    page = Figure(figsize=(wide / 100, high / 100), dpi=100, facecolor=style.paper)
    FigureCanvasAgg(page)
    left, right = (0.02, 0.92) if style.side == "right" else (0.09, 0.985)
    bottom = 0.27 if style.volume == "below" else 0.07
    field = page.add_axes((left, bottom, right - left, 0.93 - bottom), facecolor=style.paper)
    n = len(rows)
    closes = [r[3] for r in rows]
    if style.line:
        field.plot(range(n), closes, color=style.line, lw=1.6)
        low, top = min(closes), max(closes)
    else:
        _candles(field, rows, style, wide * (right - left) / (n + 2))
        low, top = min(r[2] for r in rows), max(r[1] for r in rows)
    for days, colour in style.averages:
        held = [sum(closes[max(i - days + 1, 0) : i + 1]) / min(i + 1, days) for i in range(n)]
        field.plot(range(n), held, color=colour, lw=1.3)
    if style.log:
        field.set_yscale("log")
    room = (top - low) * 0.06
    under = low - room - ((top - low) * 0.25 if style.volume == "over" else 0)
    field.set_ylim(max(under, low * 0.5), top + room)
    field.set_xlim(-1.5, n + 0.5)
    if style.filled:
        field.fill_between(range(n), closes, field.get_ylim()[0], color=style.line, alpha=0.15,
                           lw=0)  # fmt: skip
    field.yaxis.set_major_locator(MaxNLocator(9))
    field.yaxis.set_minor_locator(MaxNLocator(1))
    field.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    field.yaxis.set_major_formatter(
        FuncFormatter(lambda v, _: grouped(v, style.digits, style.indian)))  # fmt: skip
    _dates(field, style, n, names)
    if style.volume:
        _volume(page, field, rows, style, (left, right))
    field.yaxis.set_ticks_position(style.side)  # A second scale moves the first one over.
    field.tick_params(length=0)
    if style.label:
        rose = rows[-1][3] >= rows[-1][0]
        field.annotate(
            grouped(closes[-1], style.digits, style.indian), (1.0, closes[-1]),
            xycoords=("axes fraction", "data"), xytext=(7, 0), textcoords="offset points",
            va="center", color="#ffffff", fontsize=style.letters * 0.75, annotation_clip=False,
            bbox={"fc": style.up if rose else style.down, "ec": "none", "pad": 2},
        )  # fmt: skip
        field.axhline(closes[-1], color=style.up if rose else style.down, lw=0.8, ls=":")
    page.text(left + 0.005, 0.955, style.title, color=style.ink, fontsize=style.letters * 0.9)
    held = io.BytesIO()
    if jpeg:
        page.savefig(held, format="jpeg", facecolor=style.paper, pil_kwargs={"quality": jpeg})
    else:
        page.savefig(held, format="png", facecolor=style.paper)
    return held.getvalue()


def _candles(field, rows, style: Style, each: float) -> None:
    body = max(round(each * 0.7), 1) / each
    before = rows[0][0]
    wicks, colours = [], []
    for i, (opened, high, low, close, _) in enumerate(rows):
        rose = close >= opened
        colour = style.up if (close >= before if style.hollow == "app" else rose) else style.down
        outline = bool(style.hollow) and rose
        top, foot = max(opened, close), min(opened, close)
        parts = [(low, foot), (top, high)] if outline else [(low, high)]
        wicks += [[(i, a), (i, b)] for a, b in parts]
        colours += [colour] * len(parts)
        field.add_patch(Rectangle((i - body / 2, foot), body, max(top - foot, 1e-9),
                                  fc=style.paper if outline else colour, ec=colour,
                                  lw=0.75, zorder=3))  # fmt: skip
        before = close
    field.add_collection(LineCollection(wicks, colors=colours, linewidths=0.75, zorder=2))


def _dates(field, style: Style, n: int, names: Sequence[str]) -> None:
    places = list(range(n // 12, n, max(n // 6, 1)))
    field.set_xticks(places, [names[i] if names else f"{i % 28 + 1}" for i in places])
    field.tick_params(colors=style.ink, labelsize=style.letters * 0.72, length=0)
    for edge in field.spines.values():
        edge.set_visible(False)
    if style.grid:
        field.grid(color=style.grid, lw=0.8)
    field.set_axisbelow(True)


def _volume(page, field, rows, style: Style, sides: tuple[float, float]) -> None:
    if style.volume == "over":
        small = field.twinx()
        small.set_ylim(0, max(r[4] for r in rows) * 5)
    else:
        small = page.add_axes((sides[0], 0.06, sides[1] - sides[0], 0.16), facecolor=style.paper)
        small.set_xlim(*field.get_xlim())
        field.tick_params(labelbottom=False)
    ways = [style.up if r[3] >= r[0] else style.down for r in rows]
    small.bar(range(len(rows)), [r[4] for r in rows], width=0.7, color=ways, alpha=0.4)
    small.set_yticks([])
    if style.volume == "below":
        small.set_xticks([])
    for edge in small.spines.values():
        edge.set_visible(False)

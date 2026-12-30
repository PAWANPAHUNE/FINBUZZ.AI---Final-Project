"""Made-up pages in the shapes that real reports have. Places are points from the top left."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from fpdf import FPDF


@dataclass(frozen=True)
class Said:
    x: float
    y: float
    text: str
    size: float = 9
    bold: bool = False
    right: bool = False
    """`x` is where it ends."""


Line = tuple[float, float, float, float]


class Book:
    """Pages with words and lines at exact places."""

    def __init__(self) -> None:
        self.made = FPDF(unit="pt", format="A4")
        self.made.set_auto_page_break(False)
        self.made.set_margin(0)

    def page(self, *said: Said, lines: Sequence[Line] = (), mark: str = "") -> Book:
        self.made.add_page()
        if mark:
            self.made.start_section(mark)
        for s in said:
            self.made.set_font("helvetica", style="B" if s.bold else "", size=s.size)
            wide = self.made.get_string_width(s.text) if s.right else 0
            self.made.text(s.x - wide, s.y, s.text)
        for x0, y0, x1, y1 in lines:
            self.made.line(x0, y0, x1, y1)
        return self

    def letters(self, x: float, y: float, text: str, room: float, size: float = 9) -> Book:
        """Letters one by one, each a little away from the one before."""
        self.made.set_font("helvetica", size=size)
        for c in text:
            self.made.text(x, y, c)
            x += self.made.get_string_width(c) + room
        return self

    def bytes(self) -> bytes:
        return bytes(self.made.output())


def column(x: float, y: float, lines: Sequence[str], step: float = 12, size: float = 9):
    return [Said(x, y + n * step, text, size) for n, text in enumerate(lines)]


def cells(y: float, rows: Sequence[Sequence[str]], at: Sequence[float], step: float = 14):
    """A table without walls. The names begin at their place, the figures end there."""
    return [
        Said(x, y + n * step, text, right=x != at[0])
        for n, row in enumerate(rows) for x, text in zip(at, row, strict=True) if text
    ]  # fmt: skip

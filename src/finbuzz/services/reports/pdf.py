"""The same report as a PDF. Each figure is a link to its origin at the end."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from fpdf import FPDF
from fpdf.enums import TableBordersLayout, XPos, YPos
from fpdf.fonts import FontFace

from finbuzz.services.reports import chart, letters
from finbuzz.services.reports.content import Cell, Grid, Report, Section, used
from finbuzz.services.reports.hindi import English
from finbuzz.services.reports.place import Figure, Line, Name
from finbuzz.services.reports.words import EMPTY, About, Head
from finbuzz.services.words import exact

NO_LETTER = "□"
_SIZE, _SMALL, _HEIGHT = 10, 8, 5.6
_GREY = 90
_PAD = 0.8
_LONGEST_WORD, _WIDEST = 24, 75
"""Letters of a word that is never broken, and the millimetres that one column may ask for."""
_SIZES = (_SMALL, 7, 6)
"""For a table: the first in which no figure and no short word has to be broken."""
_PICTURE, _BESIDE = 46, 19
"""The height of a chart and the room for its scale, in millimetres."""


class _Page(FPDF):
    footer_text = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(letters.FAMILY, size=7)
        self.set_text_color(_GREY)
        self.cell(0, 5, f"{self.footer_text} {self.page_no()}", align="R")


class _Writer:
    def __init__(self, made: Report, about: About, tongue: English, made_at: datetime) -> None:
        self.made, self.about, self.tongue = made, about, tongue
        self.lost: set[str] = set()
        self.pdf = _Page(orientation="L" if _wide(made) else "P", format="A4")
        self.pdf.set_creation_date(made_at)
        self.pdf.set_title(tongue.label(made.title))
        self.pdf.set_lang(tongue.code)
        self.has = letters.add(self.pdf, hindi=tongue.code == "hi" or _devanagari(made))
        self.dot = "·" if ord("·") in self.has else "|"
        self.pdf.footer_text = self.safe(f"Finbuzz · {tongue.label('page')}")
        self.pdf.set_auto_page_break(True, 16)
        self.pdf.add_page()
        self.origins = {o.ref: self.pdf.add_link() for o in used(made)}
        self.sources = [self.pdf.add_link() for _ in about.sources]

    def draw(self) -> bytes:
        t, code = self.tongue.label, self.tongue.code
        self.title(t(self.made.title), 16)
        if self.made.asked:
            self.words(exact(self.made.asked))
        for text in self.about.warnings[code]:
            self.words(f"{t('Warning')}: {text}", bold=True)
        self.heads(self.about.heads[code])
        for section in self.made.sections:
            self.section(section)
        if self.made.left_out:
            self.title(t("Left out"), 13)
            self.bullets(self.made.left_out)
        self.origin_table()
        self.source_table()
        self.title(t("When this no longer holds"), 13)
        for text in self.about.void_when[code]:
            self.words(f"• {text}")
        self.title(t("How to check this report"), 13)
        for text in self.about.checking[code]:
            self.words(text)
        return bytes(self.pdf.output())

    # Texts

    def safe(self, text: str) -> str:
        """A letter that the font lacks is shown as a box and never left out in silence."""
        found = []
        for c in " ".join(text.split()).replace("·", self.dot):
            # Joiners have no picture of their own.
            fits = ord(c) in self.has or c in "\u200c\u200d"
            self.lost |= set() if fits else {c}
            found.append(c if fits else NO_LETTER if ord(NO_LETTER) in self.has else "?")
        return "".join(found)

    def font(self, size: float = _SIZE, bold: bool = False, grey: bool = False) -> None:
        self.pdf.set_font(letters.FAMILY, "B" if bold else "", size)
        self.pdf.set_text_color(_GREY if grey else 0)

    def title(self, text: str, size: float) -> None:
        if self.pdf.will_page_break(24):
            self.pdf.add_page()
        self.pdf.ln(3)
        self.font(size, bold=True)
        self.block(text, size * 0.55)

    def words(self, text: str, *, bold: bool = False) -> None:
        self.font(bold=bold)
        self.block(text, _HEIGHT)

    def block(self, text: str, height: float) -> None:
        self.pdf.multi_cell(0, height, self.safe(text), align="L", new_x=XPos.LMARGIN,
                            new_y=YPos.NEXT)  # fmt: skip

    def heads(self, heads: Iterable[Head]) -> None:
        self.font(_SMALL, grey=True)
        self.block(" · ".join(f"{h.label}: {h.text}" for h in heads), 4.5)

    def line(self, line: Line, before: str = "") -> None:
        self.font()
        if before:
            self.pdf.write(_HEIGHT, before)
        for piece in self.tongue.line(line):
            if isinstance(piece, Figure):
                self.pdf.write(_HEIGHT, self.safe_piece(self.tongue.figure(piece)),
                               link=self.origins[piece.origin])  # fmt: skip
            else:
                text = piece.seen if isinstance(piece, Name) else piece
                self.pdf.write(_HEIGHT, self.safe_piece(text))
        self.pdf.ln(_HEIGHT + 0.8)

    def safe_piece(self, text: str) -> str:
        """Like `safe`, but the space at each end belongs to the sentence."""
        start = " " if text[:1].isspace() else ""
        end = " " if text[-1:].isspace() and text.strip() else ""
        return f"{start}{self.safe(text)}{end}"

    def bullets(self, lines: Iterable[Line]) -> None:
        for line in lines:
            self.line(line, "• ")

    # Parts

    def section(self, s: Section) -> None:
        t = self.tongue.label
        self.title(t(s.title), 13)
        for line in s.lines:
            self.line(line)
        if s.facts:
            rows = [[label, cell, how] for label, cell, how in s.facts]
            self.table(("", "", ""), rows, (3, 2, 5), head=False)
        for grid in s.grids:
            self.grid(grid)
        if s.notes:
            self.title(t("Good to know"), 11)
            self.bullets(s.notes)

    def grid(self, grid: Grid) -> None:
        if grid.picture and self.pdf.will_page_break(_PICTURE + 24):
            self.pdf.add_page()
        self.title(self.tongue.label(grid.title), 11)
        if not grid.rows:
            self.words(self.tongue.label(EMPTY))
            return
        if grid.picture:
            self.picture(grid.picture)
        size, widths = self.widths(grid)
        self.table(grid.columns, grid.rows, widths, size=size)

    def picture(self, drawing: chart.Drawing) -> None:
        """The same layout as on the page. What it changes on the pen ends with it."""
        pdf = self.pdf
        if len(drawing.names) > 1:
            self.keys(drawing.names)
        left, top = pdf.l_margin + _BESIDE, pdf.get_y() + 2
        wide, base = pdf.epw - _BESIDE, top + _PICTURE - 7
        self.font(7, grey=True)
        with pdf.local_context(line_width=0.1, draw_color=205):
            for y, text in drawing.heights:
                at = base - y * (base - top)
                pdf.line(left, at, left + wide, at)
                self.beside(pdf.l_margin, at - 2, _BESIDE - 2, text, "R")
        for n, (x, day) in enumerate(drawing.days):
            side = "L" if n == 0 else "R" if n == len(drawing.days) - 1 else "C"
            start = {"L": 0, "C": -15, "R": -30}[side]
            self.beside(left + x * wide + start, base + 1.5, 30, day, side)
        for colour, pieces in zip(chart.LIGHT, drawing.lines, strict=False):
            for piece in pieces:
                points = [(left + x * wide, base - y * (base - top)) for x, y in piece]
                self.piece(points, base - drawing.zero * (base - top), colour, drawing.kind)
        pdf.set_xy(pdf.l_margin, top + _PICTURE)

    def piece(self, points: list, zero: float, colour: str, kind: str) -> None:
        pdf = self.pdf
        if kind == "area" and len(points) > 1:
            with pdf.local_context(fill_color=colour, fill_opacity=0.12):
                pdf.polygon([(points[0][0], zero), *points, (points[-1][0], zero)], style="F")
        with pdf.local_context(line_width=0.45, draw_color=colour, fill_color=colour):
            if len(points) > 1:
                pdf.polyline(points)
            else:
                pdf.circle(points[0][0], points[0][1], 0.6, style="F")

    def beside(self, x: float, y: float, wide: float, text: str, side: str) -> None:
        self.pdf.set_xy(x, y)
        self.pdf.cell(wide, 4, self.safe(text), align=side)

    def keys(self, names: tuple[str, ...]) -> None:
        pdf = self.pdf
        self.font(_SMALL)
        for colour, name in zip(chart.LIGHT, names, strict=False):
            x, y = pdf.get_x(), pdf.get_y()
            with pdf.local_context(line_width=0.7, draw_color=colour):
                pdf.line(x + 1, y + 2.3, x + 7, y + 2.3)
            pdf.set_x(x + 8)
            text = self.safe(self.tongue.label(name))
            pdf.cell(pdf.get_string_width(text) + 6, 4.6, text)
        pdf.ln(5)

    def widths(self, grid: Grid) -> tuple[float, tuple[float, ...]]:
        """The size of the letters and the columns, measured as they are drawn. A figure on two
        lines would read as another figure."""
        heads = [self.safe(self.tongue.label(c)) for c in grid.columns]
        rows = [[self.safe(self.text(cell)) for cell in row] for row in grid.rows]
        columns = [dict.fromkeys(row[n] for row in rows) for n in range(len(heads))]
        for size in _SIZES:
            need, want = [], []
            for head, texts in zip(heads, columns, strict=True):
                self.font(size, bold=True)
                sizes = [self.measured(head)]
                self.font(size)
                sizes += map(self.measured, texts)
                need.append(max(n for n, _ in sizes))
                want.append(max(w for _, w in sizes))
            if sum(need) <= self.pdf.epw:
                break
        left = self.pdf.epw - sum(need)
        more = [w - n for n, w in zip(need, want, strict=True)]
        if left <= 0:
            return size, tuple(need)
        if sum(more) <= left:
            return size, tuple(want)
        return size, tuple(n + left * m / sum(more) for n, m in zip(need, more, strict=True))

    def measured(self, text: str) -> tuple[float, float]:
        """The room for the longest word that may not be broken, and for all of it."""
        around = 2 * (_PAD + self.pdf.c_margin) + 0.2
        words = [w[:_LONGEST_WORD] for w in text.split(" ")]
        word = max(self.pdf.get_string_width(w) for w in words)
        return word + around, max(word, min(_WIDEST, self.pdf.get_string_width(text))) + around

    def table(
        self, columns: Iterable[str], rows: Iterable[Iterable[Cell]], widths: tuple[float, ...],
        *, head: bool = True, size: float = _SMALL,
    ) -> None:  # fmt: skip
        self.font(size)
        with self.pdf.table(
            col_widths=widths, text_align="LEFT", line_height=4.4, first_row_as_headings=head,
            headings_style=FontFace(emphasis="BOLD"),
            borders_layout=TableBordersLayout.HORIZONTAL_LINES, padding=_PAD,
        ) as table:  # fmt: skip
            if head:
                table.row([self.safe(self.tongue.label(c)) for c in columns])
            for row in rows:
                line = table.row()
                for cell in row:
                    line.cell(self.safe(self.text(cell)), link=self.link(cell))
        self.pdf.ln(1)

    def text(self, cell: Cell) -> str:
        if isinstance(cell, Line):
            return "".join(
                self.tongue.figure(p) if isinstance(p, Figure)
                else p.seen if isinstance(p, Name) else p
                for p in self.tongue.line(cell)
            )  # fmt: skip
        if isinstance(cell, Figure):
            return self.tongue.figure(cell)
        return cell.seen if isinstance(cell, Name) else self.tongue.label(cell)

    def link(self, cell: Cell) -> int | None:
        if isinstance(cell, Line):
            cell = next((p for p in cell.pieces if isinstance(p, Figure)), "")
        return self.origins[cell.origin] if isinstance(cell, Figure) else None

    # The end

    def origin_table(self) -> None:
        t = self.tongue.label
        self.title(t("Where each figure comes from"), 13)
        for origin in used(self.made):
            self.mark(self.origins[origin.ref])
            self.font(_SMALL)
            said = f"{' · '.join(t(x) for x in origin.labels)}: {t(origin.how)} "
            self.pdf.write(4.6, self.safe_piece(said))
            for n in origin.sources:
                self.pdf.write(4.6, f" S{n + 1}", link=self.sources[n])
            self.pdf.ln(5)

    def source_table(self) -> None:
        t = self.tongue.label
        self.title(t("Sources"), 13)
        for n, (provider, data, at, terms) in enumerate(self.about.sources, 1):
            self.mark(self.sources[n - 1])
            self.font(_SMALL)
            self.block(f"S{n} {provider}, {data}. {t('Fetched at')}: {at}. {t('Terms')}: {terms}",
                       4.6)  # fmt: skip

    def mark(self, link: int) -> None:
        if self.pdf.will_page_break(10):
            self.pdf.add_page()
        self.pdf.set_link(link, y=self.pdf.get_y(), page=self.pdf.page_no())


def _wide(made: Report) -> bool:
    return any(len(g.columns) > 6 for s in made.sections for g in s.grids)


def _devanagari(made: Report) -> bool:
    """A name in Hindi letters stands in an English report too."""
    texts = [made.asked, *(p.text for x in made.lines for p in x.pieces if isinstance(p, Name)),
             *(c.text for s in made.sections for g in s.grids for r in g.rows for c in r
               if isinstance(c, Name)),
             *(p for x in made.lines for p in x.pieces if isinstance(p, str))]  # fmt: skip
    if not any("\u0900" <= c <= "\u097f" for t in texts for c in t):
        return False
    try:
        letters.hindi_font()
    except letters.NoLetters:
        return False
    return True


def render(
    made: Report, about: About, tongue: English, made_at: datetime
) -> tuple[bytes, list[str]]:  # fmt: skip
    """The file, and the letters it could not show."""
    writer = _Writer(made, about, tongue, made_at)
    return writer.draw(), sorted(writer.lost)

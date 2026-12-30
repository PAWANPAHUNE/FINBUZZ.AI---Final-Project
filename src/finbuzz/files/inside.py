"""Reads one file. This code runs in the closed box only, because the file may be hostile.

It writes `result.json`, which the program outside checks like any other outside data.
"""

import csv
import io
import json
import re
import sys
import zipfile
from collections import Counter
from html.parser import HTMLParser

IN = "../in/"
ROWS = 100_000
COLUMNS = 200
CELL = 5_000
PAGES = 1_000
SHEETS = 50
ZIP_PARTS = 2_000
ZIP_BYTES = 200 * 2**20
ID_LENGTH = 9
MERGES = 20_000
DELIMITERS = ",;\t|"
_BANNED = [
    w.encode(c) for w in ("<!DOCTYPE", "<!ENTITY") for c in ("utf-8", "utf-16-le", "utf-16-be")
]


class Problem(Exception):
    """A code that the program outside turns into words."""


class Found:
    def __init__(self):
        self.pages, self.tables, self.paragraphs, self.notes = [], [], [], []
        self.count, self.labels, self.outline = 0, [], []

    def page(self, number, text):
        self.pages.append({"number": number, "text": text})

    def table(self, page, place, rows, above=""):
        kept = [[n, [c[:CELL] for c in cells[:COLUMNS]]] for n, cells in rows if any(cells)]
        if any(len(cells) > COLUMNS for _, cells in rows):
            self.note("columns_cut")
        if kept:
            self.tables.append({"page": page, "place": place, "rows": kept, "above": above})

    def paragraph(self, page, text, heading=False, edge=False):
        if text := " ".join(text.split()):
            self.paragraphs.append({"page": page, "text": text, "heading": heading, "edge": edge})

    def note(self, code, page=0):
        if [code, page] not in self.notes:
            self.notes.append([code, page])


# Text and tables of text


def read_csv(found, content, _):
    text = content.decode("utf-8")
    csv.field_size_limit(10**6)
    best = max(DELIMITERS, key=lambda mark: _fit(text, mark))
    rows = []
    try:
        for n, cells in enumerate(csv.reader(io.StringIO(text), delimiter=best), 1):
            if n > ROWS:
                found.note("rows_cut")
                break
            rows.append((n, [c.strip() for c in cells]))
    except csv.Error as error:
        raise Problem("broken") from error
    found.table(1, "", rows)


def _fit(text, mark):
    """How many rows have the same number of cells, and how many cells."""
    widths = Counter()
    try:
        for n, cells in enumerate(csv.reader(io.StringIO(text), delimiter=mark)):
            if n > 2_000:
                break
            if len(cells) > 1:
                widths[len(cells)] += 1
    except csv.Error:
        return (0, 0)
    return max(((count, width) for width, count in widths.items()), default=(0, 0))


def read_text(found, content, _):
    for number, page in enumerate(content.decode("utf-8").split("\f"), 1):
        if number > PAGES:
            raise Problem("pages")
        found.page(number, page)
        block = []
        for line in [*page.splitlines(), ""]:
            if line.strip():
                block.append(line)
            elif block:
                _lines(found, number, block)
                block = []


def _lines(found, page, lines):
    """A short first line without a full stop is a heading."""
    if lines and _is_heading(lines[0]):
        found.paragraph(page, lines[0].strip("#* "), heading=True)
        lines = lines[1:]
    found.paragraph(page, " ".join(lines))


def _is_heading(line):
    line = line.strip()
    if line.startswith("#"):
        return True
    words = line.split()
    if not words or len(words) > 12 or line[-1] in ".,;:" or not re.search("[A-Za-z]", line):
        return False
    return line.isupper() or bool(
        re.match(r"(?:item |note |part )?\d{1,4}(?:\.\d{1,4}){0,6}[.)]?\s{1,9}[A-Z]", line, re.I)
    )


def _again(text):
    """What a cell over several rows says in the second one: its name, never its amount."""
    is_amount = any(c.isdigit() for c in text) and not any(c.isalpha() for c in text)
    return "" if is_amount and len(text) < ID_LENGTH else text


def _size(text):
    return min(int(text), ROWS) if text and text.isdecimal() and len(text) < 10 else 1


class _Html(HTMLParser):
    SKIP = {"script", "style", "template", "noscript", "head", "svg", "object", "iframe"}
    BLOCK = {"p", "div", "li", "br", "tr", "section", "article", "ul", "ol", "blockquote", "pre"}
    EMPTY = {"br", "img", "input", "meta", "link", "hr", "col", "area", "base", "wbr", "source"}
    HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}
    HIDDEN = re.compile(r"display\s{0,9}:\s{0,9}none|visibility\s{0,9}:\s{0,9}hidden", re.I)

    def __init__(self, found):
        super().__init__(convert_charrefs=True)
        self.found, self.words, self.tables, self.all = found, [], [], []
        self.hidden = []
        self.since = []
        self.count = 0

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        if self.hidden:
            if tag not in self.EMPTY:
                self.hidden.append(tag)
            return
        out_of_sight = "hidden" in given or self.HIDDEN.search(given.get("style") or "")
        if tag in self.SKIP or out_of_sight:
            if tag not in self.EMPTY:
                self.hidden.append(tag)
            return
        if tag == "table":
            self.flush()
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables:
            self.close_cell()
            if not self.tables[-1]:
                self.tables[-1].append([])
            self.tables[-1][-1].append(
                [[], _size(given.get("colspan")), _size(given.get("rowspan"))]
            )
        elif tag in self.BLOCK or tag in self.HEAD:
            self.flush()

    def handle_endtag(self, tag):
        if self.hidden:
            if tag in self.hidden:
                while self.hidden.pop() != tag:
                    pass
            return
        if tag == "table" and self.tables:
            self.end_table()
        elif tag in self.BLOCK or tag in self.HEAD:
            self.flush(tag in self.HEAD)

    def handle_data(self, data):
        if self.hidden:
            return
        cell = self.cell()
        (self.words if cell is None else cell).append(data)

    def cell(self):
        for table in reversed(self.tables[-1:]):
            if table and table[-1]:
                return table[-1][-1][0]
        return None

    def close_cell(self):
        cell = self.cell()
        if cell is not None:
            cell[:] = [" ".join("".join(cell).split())]

    def end_table(self):
        rows = [(n, cells) for n, cells in enumerate(self.grid(self.tables.pop()), 1)]
        self.all += ["  ".join(c for c in cells if c) for _, cells in rows]
        self.count += 1
        if len(rows) > ROWS:
            self.found.note("rows_cut")
        above, self.since = "\n".join(self.since), []
        self.found.table(1, f"table {self.count}", rows[:ROWS], above)

    @staticmethod
    def grid(rows):
        """Each cell in its own column. One that covers several rows takes its place in each."""
        below = {}
        for row in rows:
            cells = []

            def covered(cells=cells):
                while len(cells) in below:
                    column = len(cells)
                    left, text = below.pop(column)
                    cells.append(text)
                    if left > 1:
                        below[column] = (left - 1, text)

            for words, wide, high in row:
                covered()
                text = " ".join("".join(words).split())
                for i in range(min(wide, COLUMNS)):
                    if high > 1 and len(cells) < COLUMNS:
                        below[len(cells)] = (high - 1, "" if i else _again(text))
                    cells.append("" if i else text)
            covered()
            yield cells

    def flush(self, heading=False):
        if self.tables:
            return
        text = " ".join("".join(self.words).split())
        self.words = []
        if text:
            self.all.append(text)
            self.since.append(text)
            self.found.paragraph(1, text, heading)


def read_html(found, content, _):
    reader = _Html(found)
    reader.feed(content.decode("utf-8"))
    reader.close()
    while reader.tables:
        reader.end_table()
    reader.flush()
    found.page(1, "\n".join(reader.all))


# Workbooks


def read_xlsx(found, content, _):
    import openpyxl

    formulas = _look_into(content)
    try:
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        asked = openpyxl.load_workbook(io.BytesIO(content), read_only=True) if formulas else None
    except (KeyError, ValueError, zipfile.BadZipFile, SyntaxError) as error:
        raise Problem("broken") from error
    if len(book.worksheets) > SHEETS:
        raise Problem("big")
    left = ROWS
    for number, sheet in enumerate(book.worksheets, 1):
        if sheet.sheet_state != "visible":
            found.note("hidden_sheet")
        sheet.reset_dimensions()
        rows = []
        for n, cells in enumerate(sheet.iter_rows(max_col=COLUMNS), 1):
            if n > left:
                found.note("rows_cut")
                break
            values = [_shown(c) for c in cells]
            while values and not values[-1]:
                values.pop()
            rows.append((n, values))
        left -= len(rows)
        rows = _as_seen(found, content, sheet, rows)
        if asked:
            _uncounted(found, asked.worksheets[number - 1], rows)
        found.table(number, sheet.title, rows)


def _as_seen(found, content, sheet, rows):
    """Says what is hidden, and puts the text of merged cells into each of their rows."""
    from xml.etree import ElementTree

    from openpyxl.utils import range_boundaries

    held, merged, seen = dict(rows), [], 0
    for _, item in ElementTree.iterparse(io.BytesIO(_part(content, sheet))):
        tag = item.tag.rpartition("}")[2]
        hidden = item.get("hidden") in ("1", "true")
        if tag == "row":
            seen = int(item.get("r") or seen + 1)
            if hidden and any(held.get(seen, ())):
                found.note("hidden_rows")
            item.clear()
        elif tag == "col" and hidden:
            first, last = int(item.get("min")) - 1, int(item.get("max"))
            if any(any(cells[first:last]) for cells in held.values()):
                found.note("hidden_columns")
        elif tag == "mergeCell" and len(merged) < MERGES:
            merged.append(range_boundaries(item.get("ref")))
    for column, top, _, bottom in merged:
        first = held.get(top, [])
        text = _again(first[column - 1]) if len(first) >= column else ""
        for n in range(top + 1, min(bottom, top + len(rows)) + 1):
            if text and n in held:
                cells = held[n] + [""] * (column - len(held[n]))
                held[n] = [*cells[: column - 1], text, *cells[column:]]
    return sorted(held.items())


def _part(content, sheet):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return archive.read(sheet._worksheet_path.lstrip("/"))


def _look_into(content):
    """Refuses a bomb before anything is unpacked. True when a sheet has formulas."""
    formulas = False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            parts = archive.infolist()
            if len(parts) > ZIP_PARTS or sum(p.file_size for p in parts) > ZIP_BYTES:
                raise Problem("big")
            for part in parts:
                if not part.filename.endswith((".xml", ".rels")):
                    continue
                tail = b""
                with archive.open(part) as file:
                    while piece := file.read(2**20):
                        seen = tail + piece
                        if any(word in seen for word in _BANNED):
                            raise Problem("entities")
                        formulas = formulas or b"<f>" in seen or b"<f " in seen
                        tail = seen[-40:]
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as error:
        raise Problem("broken") from error
    return formulas


def _uncounted(found, sheet, rows):
    """A formula that no program has worked out yet has no value in the file."""
    sheet.reset_dimensions()
    known = dict(rows)
    for n, cells in enumerate(sheet.iter_rows(max_col=COLUMNS), 1):
        if n not in known:
            break
        for i, cell in enumerate(cells):
            is_formula = isinstance(cell.value, str) and cell.value.startswith("=")
            if is_formula and (i >= len(known[n]) or not known[n][i]):
                found.note("formula_without_value")
                return


def _shown(cell):
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        if "%" in (cell.number_format or ""):
            return f"{_plain(value * 100)}%"
        return _plain(value)
    if hasattr(value, "isoformat"):
        text = value.isoformat()
        return text.removesuffix("T00:00:00")
    return " ".join(str(value).split())


def _plain(value):
    """As Excel shows it: 15 digits, never 0.30000000000000004 or 1e+16."""
    if isinstance(value, int):
        return str(value)
    if value != value or value in (float("inf"), float("-inf")):
        return ""
    from decimal import Decimal

    return format(Decimal(f"{value:.15g}"), "f")


# PDF


def read_pdf(found, content, password):
    """The pages from `first` to `last`. The first box also says how many pages there are."""
    import pdf_inside

    first, last, most = map(int, sys.argv[2:5])
    try:
        if first < 0:
            pdf_inside.pictures(content, password, [int(n) for n in sys.argv[5:]])
            return
        if most:
            count, found.labels, found.outline = pdf_inside.about(content, password)
            found.count = count
            if count > PAGES and last - first >= PAGES:
                raise Problem("pages")
            if first > count:
                raise Problem("no_such_page")
        end = min(last, first + most - 1) if most else last
        pdf_inside.read(found, content, password, first, end)
    except pdf_inside.Locked as error:
        raise Problem("password_wrong" if password else "password") from error
    except pdf_inside.Broken as error:
        raise Problem("broken") from error


READERS = {
    "csv": read_csv, "text": read_text, "html": read_html, "xlsx": read_xlsx, "pdf": read_pdf,
}  # fmt: skip


def main():
    with open(IN + "file", "rb") as file:
        content = file.read()
    with open(IN + "password", encoding="utf-8") as file:
        password = file.read()
    found = Found()
    try:
        READERS[sys.argv[1]](found, content, password)
        result = vars(found)
    except Problem as problem:
        result = {"problem": str(problem), "count": found.count}
    with open("result.json", "w", encoding="utf-8", errors="replace") as file:
        json.dump(result, file, ensure_ascii=False)


main()

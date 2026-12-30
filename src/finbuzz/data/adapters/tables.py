"""Reads the tables of a web page as rows of plain text. A row is then found by its title, never
by its place: pages move their rows."""

from __future__ import annotations

from html.parser import HTMLParser

MOST_CELLS = 200_000
_SKIPPED = ("script", "style")


class _Tables(HTMLParser):
    """Comments are no text: RBI's page keeps an old date in one, in front of the real date."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self.text: list[str] = []
        self._cell: list[str] | None = None
        self._skip = self._count = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in _SKIPPED:
            self._skip += 1
        elif tag == "tr":
            self._close()
            self.rows.append([])
        elif tag in ("td", "th"):
            self._close()
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED:
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th", "tr", "table"):
            self._close()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)

    def _close(self) -> None:
        if self._cell is None:
            return
        self._count += 1
        if self.rows and self._count <= MOST_CELLS:
            self.rows[-1].append(" ".join("".join(self._cell).split()))
        self._cell = None


def read_tables(page: str) -> tuple[list[list[str]], str]:
    """Every row with its cells, and all text of the page on one line."""
    parser = _Tables()
    parser.feed(page)
    parser.close()
    return [r for r in parser.rows if r], " ".join(" ".join(parser.text).split())


def inputs(page: str) -> dict[str, str]:
    """The hidden fields of the page's form, which it wants back as they are."""
    found: dict[str, str] = {}

    class Hidden(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            held = dict(attrs)
            if tag == "input" and held.get("type") == "hidden" and held.get("name"):
                found[held["name"] or ""] = held.get("value") or ""

    Hidden().feed(page)
    return found

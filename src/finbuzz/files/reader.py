"""Reads a file in the closed box and gives back typed cells and paragraphs with their place.

What comes out is outside text. It is data, never an instruction.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import ValidationError

from finbuzz import sandbox
from finbuzz.core.db import storable
from finbuzz.files import kinds, parts, results_page, scan_rows, scans, tidy
from finbuzz.files.document import Cell, Document, Page, Paragraph, Table

__all__ = ["Cell", "Document", "Page", "Paragraph", "Table", "Unreadable", "read"]

_HERE = Path(__file__).parent
_FOR_PDF = tuple(
    f"{name}_inside.py" for name in ("pdf", "page", "charts", "grid", "letters")
)  # fmt: skip
_HOMEBREW = Path("/opt/homebrew")
_TESSERACT = _HOMEBREW / "bin/tesseract"
_SECOND = "script/Latin"
_OCR_LIMITS = sandbox.Limits(memory_mb=1500, output_mb=10)
_PROBLEMS = {
    "password": "the file has a password. Upload it again together with the password",
    "password_wrong": "the password does not open this file. Upload it again with the right one",
    "pages": f"the file has more than {parts.MOST:,} pages. Say which pages to read, such as "
    f"1-{parts.MOST}",
    "no_such_page": "the file has fewer pages than that",
    "big": "the workbook unpacks to more than Finbuzz accepts",
    "entities": "the workbook holds XML definitions that a normal workbook never has",
    "broken": "the file is damaged or not what its first bytes say",
}


class Unreadable(Exception):
    """The text is shown to the user. It holds nothing from the file."""


def read(
    content: bytes, password: str = "", *, timeout: float = 120, pages: str = "",
    said: parts.Said = lambda _: None,
) -> Document:  # fmt: skip
    """`pages`, such as 1-400, is for a PDF. `said` hears how far a long one is."""
    kind = kinds.find(content)
    if pages.strip() and kind != "pdf":
        raise Unreadable("only a PDF is read by its pages. Leave the pages empty")
    if kind == "image":
        return Document.model_validate(_picture(content, 1))
    if kind in ("csv", "text", "html"):
        content = (kinds.as_text(content) or "").replace("\0", "").encode("utf-8", "replace")
    held = {"file": content, "password": password.encode()}

    def box(given: Sequence[str]) -> tuple[dict, dict[str, bytes]]:
        return _box(kind, given, held, timeout)

    try:
        found = parts.read(box, pages, said) if kind == "pdf" else box([])[0]
    except parts.Range as error:
        raise Unreadable(str(error)) from None
    if "problem" in found:
        raise Unreadable(_PROBLEMS.get(str(found["problem"]), "the file could not be read"))
    try:
        document = Document.model_validate({"kind": kind, **found})
    except ValidationError as error:
        raise Unreadable("the file could not be read") from error
    if kind == "html":
        return results_page.read(document) or document
    if kind != "pdf":
        return document
    return _tidy(_with_pictures(document, box, said))


def _box(
    kind: str, given: Sequence[str], held: dict[str, bytes], timeout: float
) -> tuple[dict, dict[str, bytes]]:
    names = ["inside.py", *(_FOR_PDF if kind == "pdf" else ())]
    ran = sandbox.run(
        "inside.py", [kind, *given], {**{n: (_HERE / n).read_bytes() for n in names}, **held},
        timeout=timeout,
    )  # fmt: skip
    if not ran.ok:
        # What the program printed may hold text from the file, so it is not passed on.
        limit = ran.reason if ran.code is None or ran.code < 0 else ""
        raise Unreadable(limit or "the file could not be read")
    return _result(ran.files), {n: c for n, c in ran.files.items() if n.endswith(".png")}


def _result(files: dict[str, bytes]) -> dict:
    try:
        found = json.loads(files["result.json"])
    except (KeyError, ValueError) as error:
        raise Unreadable("the file could not be read") from error
    if not isinstance(found, dict):
        raise Unreadable("the file could not be read")
    return storable(found)  # type: ignore[return-value]


def _tidy(document: Document) -> Document:
    """Without running lines, with the numbers printed on the pages and the names of the parts."""
    lines = [(p.page, p.text) for p in document.paragraphs]
    edge = [(p.page, p.text) for p in document.paragraphs if p.edge]
    shown = tidy.printed(document.count, document.labels, edge)
    again = tidy.running(edge)
    texts = [
        (p.page, p.text, p.heading and tidy.is_heading(p.text)) for p in document.paragraphs
        if not (p.edge and tidy.shape(p.text) in again)
    ]  # fmt: skip
    seen: Counter[int] = Counter()
    places = []
    for page, _, _ in texts:
        places.append(seen[page])
        seen[page] += 1
    titles = tidy.page_titles([(page, text) for page, text, _ in texts], places)
    texts = [
        x for x, place in zip(texts, places, strict=True)
        if place > 2 or tidy.shape(x[1]) not in titles
    ]  # fmt: skip
    tables = [(t.page, [row for _, row in t.rows]) for t in document.tables]
    return document.model_copy(update={
        "paragraphs": [
            Paragraph(page=page, text=text, heading=heading)
            for page, text, heading in tidy.over_the_page(texts)
        ],
        "outline": tidy.outline(document.outline, lines, tables, shown, document.count),
        "printed": {n: x for n, x in shown.items() if x != str(n)}, "labels": [],
    })  # fmt: skip


# Pictures


def can_read_pictures() -> bool:
    return _TESSERACT.exists() and not sandbox.unavailable()


def _recogniser() -> sandbox.Program:
    """The program may read itself, its languages and the packages that Homebrew lists for it."""
    path = os.path.realpath(_TESSERACT)
    home = Path(path).parents[1]
    receipt = json.loads((home / "INSTALL_RECEIPT.json").read_text(encoding="utf-8"))
    needed = [str(d["full_name"]).split("/")[-1] for d in receipt["runtime_dependencies"]]
    cellar = home.parents[1]
    return sandbox.Program(path, (
        str(home), str(cellar / "tesseract-lang"), str(_HOMEBREW / "share/tessdata"),
        *(str(cellar / name) for name in needed),
    ), str(_HOMEBREW / "opt"))  # fmt: skip


def _picture(content: bytes, page: int) -> dict:
    text, codes = _words_in(content)
    return {
        "kind": "image", "pages": [{"number": page, "text": text}],
        "notes": [(code, page) for code in codes], **scan_rows.read(text, page),
    }  # fmt: skip


def _words_in(content: bytes) -> tuple[str, list[str]]:
    """Read twice with other letters, because a wrong figure looks like a right one."""
    if not can_read_pictures():
        raise Unreadable("this Mac has no program to read text in pictures (tesseract)")
    letters = ["eng", *([_SECOND] if _has_second() else [])]
    with ThreadPoolExecutor(2) as both:
        read = list(both.map(lambda known: _read_with(known, content), letters))
    text, gaps = scans.sure(read[0], read[-1])
    return text, ["ocr", *(["unsure"] if gaps else []), *(["read_once"] if len(read) < 2 else [])]


def _has_second() -> bool:
    return (_HOMEBREW / f"share/tessdata/{_SECOND}.traineddata").exists()


def _read_with(letters: str, content: bytes) -> str:
    ran = sandbox.run(
        "", [f"{sandbox.IN}/picture", "text", "-l", letters, "--psm", "6"], {"picture": content},
        timeout=60, limits=_OCR_LIMITS, program=_recogniser(),
    )  # fmt: skip
    if not ran.ok:
        raise Unreadable("the picture could not be read")
    return str(storable(ran.files.get("text.txt", b"").decode("utf-8", "replace"))).strip()


def words_with_places(content: bytes) -> bytes:
    """The words of a clean picture, one on each line with its place and size, as the program
    writes them (TSV)."""
    ran = sandbox.run(
        "", [f"{sandbox.IN}/picture", "text", "-l", "eng", "--psm", "6", "tsv"],
        {"picture": content}, timeout=60, limits=_OCR_LIMITS, program=_recogniser(),
    )  # fmt: skip
    if not ran.ok:
        raise Unreadable("the picture could not be read")
    return ran.files.get("text.tsv", b"")


def _with_pictures(document: Document, box: parts.Box, said: parts.Said) -> Document:
    """The text of the pages that are only a picture."""
    empty = [page for code, page in document.notes if code == "no_text"]
    if not empty or not can_read_pictures():
        return document
    texts: dict[int, dict] = {}
    since = time.monotonic()
    for some in parts.pictures(box, empty[: parts.SCANNED]):
        with ThreadPoolExecutor(2) as pool:
            read = pool.map(lambda n, some=some: (n, _picture(some[n], n)), some)
            texts.update(read)
        if len(empty) > parts.PICTURES:
            said(parts.told(len(texts), min(len(empty), parts.SCANNED), since, "scanned pages"))
    pages = [
        Page(**texts[p.number]["pages"][0]) if p.number in texts else p for p in document.pages
    ]
    more = [Paragraph(**p) for t in texts.values() for p in t["paragraphs"]]
    drawn = [Table(**x) for t in texts.values() for x in t["tables"]]
    notes = []
    for code, page in document.notes:
        notes += texts[page]["notes"] if code == "no_text" and page in texts else [(code, page)]
    paragraphs = sorted([*document.paragraphs, *more], key=lambda p: p.page)
    return document.model_copy(update={"pages": pages, "paragraphs": paragraphs, "notes": notes,
                                      "tables": sorted([*document.tables, *drawn],
                                                       key=lambda t: t.page)})  # fmt: skip

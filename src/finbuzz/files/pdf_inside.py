"""Reads some pages of a PDF. Runs in the closed box only, one box for each part of a long file."""

import io

import page_inside

BOOKMARKS = 5_000
FEW = 60
"""Letters. A page with fewer of them over a large picture is read as a picture."""


class Locked(Exception):
    """The file asks for a password, or the given one does not open it."""


class Broken(Exception):
    pass


def about(content, password):
    """How many pages the file has, what is printed on them and what its bookmarks say."""
    import pypdfium2

    try:
        book = pypdfium2.PdfDocument(content, password=password or None)
    except pypdfium2.PdfiumError as error:
        raise (Locked if "password" in str(error).lower() else Broken) from error
    count = len(book)
    labels = [_quiet(lambda n=n: book.get_page_label(n)) or "" for n in range(count)]
    if all(x == str(n) for n, x in enumerate(labels, 1)):
        labels = []
    return count, labels, _quiet(lambda: _bookmarks(book)) or []


def _quiet(ask):
    """Bookmarks and labels are a help. A file in which they are broken is still read."""
    try:
        return ask()
    except Exception:
        return None


def _bookmarks(book):
    made = []
    for mark in book.get_toc():
        target = mark.get_dest()
        page = target.get_index() if target else None
        title = " ".join((mark.get_title() or "").split())
        if title and page is not None:
            made.append([title[:300], mark.level, page + 1])
        if len(made) == BOOKMARKS:
            break
    return made


def read(found, content, password, first, last):
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        book = pdfplumber.open(io.BytesIO(content), password=password)
    except Exception as error:
        locked = isinstance(error, PDFPasswordIncorrect) or "Password" in repr(error)
        raise (Locked if locked else Broken) from error
    for page in book.pages[first - 1 : last]:
        _page(found, page)
        page.close()


def _page(found, page):
    number = page.page_number
    blocks, _ = page_inside.read(page)
    if not blocks or _is_picture(page, blocks):
        found.page(number, "")
        found.note("no_text", number)
        return
    said, above, count = [], [], 0
    for block in blocks:
        if block.cells is None:
            found.paragraph(number, block.text, block.heading, block.edge)
            said += block.lines
            above += block.lines
            continue
        count += 1
        rows = list(enumerate(block.cells, 1))
        found.table(number, f"table {count}", rows, "\n".join(above))
        said += ["  ".join(c for c in cells if c) for _, cells in rows]
        above = []
    found.page(number, "\n".join(said))


def _is_picture(page, blocks):
    """A scan on which only the number of the page was printed."""
    letters = sum(len(b.text) + sum(len(c) for row in b.cells or () for c in row) for b in blocks)
    whole = float(page.width) * float(page.height)
    return letters < FEW and any(
        (float(i["x1"]) - float(i["x0"])) * (float(i["bottom"]) - float(i["top"])) > 0.5 * whole
        for i in page.images
    )


def pictures(content, password, numbers):
    """The pages as pictures, for the program that reads letters in pictures."""
    import pdfplumber

    book = pdfplumber.open(io.BytesIO(content), password=password)
    for number in numbers:
        page = book.pages[number - 1]
        if page.images:
            page.to_image(resolution=300).original.convert("L").save(f"page-{number}.png")
        page.close()

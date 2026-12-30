"""What a long document says about itself: printed page numbers, its contents and running lines.

A line that comes back on every page is no text of the document, and "Limited" or "₹ in crore" in
large letters is no heading.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence

MOST_CONTENTS = 15
"""Pages at the front in which a table of contents may stand."""
_DOTTED = re.compile(
    r"(?:^|(?<=\d ))(\S.{2,199}?)(?=[\s.…·_-]*?(?:\.{4}|…{2}|(?:\. ){4}))[\s.…·_-]*+(\d{1,4})"
    r"(?=\s|$)"
)
_TITLE = re.compile(r"\b(?:contents|index|inside this report|inside the report)\b", re.I)
_UNIT = re.compile(
    r"^[\W\d]*+(?:(?:all\s++)?(?:amounts?|figures?)\s*+)?(?:are\s++)?(?:in\s++)?[(\[]*+(?:₹|`|"
    r"rs\.?|inr|rupees|usd|\$)?\s*+(?:in\s++)?(?:crores?|lakhs?|lacs?|millions?|billions?|"
    r"thousands?|mn|cr)\b.{0,45}$|^(?:\W*+(?:rs\.?|inr|amounts?|figures?)|[^\w₹`]*+[₹`])\W*+"
    r"(?:in\b.{0,60}|unless\b.{0,60})?$", re.I,
)  # fmt: skip
_EMPTY = frozenset({
    "limited", "ltd", "pvt", "private", "inc", "plc", "llp", "company", "note", "notes", "total",
    "crore", "crores", "lakh", "lakhs", "million", "description", "particulars", "continued",
    "contd", "page", "year", "ended", "applications", "overview",
})  # fmt: skip
_SIGNED = re.compile(
    r"\b(?:for and on behalf|chartered accountants?|membership no|firm registration|partner|DIN|"
    r"UDIN|as per our report|place:|date:|registered office|blank page)", re.I,
)  # fmt: skip
_STOP = re.compile(r"[.!?:;]['\"”’)\]]*$")
_SENTENCE = re.compile(r"[.!?]['\"”’)]*(?=\s+[A-Z“\"(])")


def shape(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def running(lines: Iterable[tuple[int, str]]) -> set[str]:
    """The shapes of the lines at the edge that stand on several pages."""
    count: dict[str, set[int]] = {}
    for page, text in lines:
        count.setdefault(shape(text), set()).add(page)
    return {s for s, pages in count.items() if len(pages) > 2 or s in ("#", "page #")}


def printed(
    count: int, labels: Sequence[str], lines: Sequence[tuple[int, str]]
) -> dict[int, str]:  # fmt: skip
    """The number a reader sees on each page. From the file itself, else from the edge lines."""
    if any(x.strip() for x in labels):
        return {n: x.strip() for n, x in enumerate(labels, 1) if x.strip()}
    apart: Counter[int] = Counter()
    for page, text in lines:
        for number in {int(x) for x in _ends(text)}:
            apart[page - number] += 1
    if not apart:
        return {}
    away, often = apart.most_common(1)[0]
    if often < 3 or often < 0.4 * len({p for p, _ in lines}):
        return _two_on_each(count, lines)
    return {n: str(n - away) for n in range(max(1, away + 1), count + 1)}


def _two_on_each(count: int, lines: Sequence[tuple[int, str]]) -> dict[int, str]:
    """A sheet with two pages beside each other, such as 80 and 81."""
    apart: Counter[int] = Counter()
    on: dict[int, set[int]] = {}
    for page, text in lines:
        on.setdefault(page, set()).update(int(x) for x in _ends(text))
    for page, numbers in on.items():
        for left in {n for n in numbers if n + 1 in numbers}:
            apart[2 * page - left] += 1
    if not apart:
        return {}
    away, often = apart.most_common(1)[0]
    if often < 3 or often < 0.4 * len(on):
        return {}
    first = away // 2 + 1
    return {n: f"{2 * n - away}-{2 * n - away + 1}" for n in range(first, count + 1)}


def _ends(text: str) -> list[str]:
    """A number at the beginning or the end of a line."""
    m = re.match(r"\A\W*+(?:page\s*)?(\d{1,4})\b(?![.,/%-]\d)", text, re.I)
    n = re.search(r"(?<![\d.,/-])(\d{1,4})\W*$", text)
    return [x[1] for x in (m, n) if x]


def is_heading(text: str) -> bool:
    """Whether a line in other letters says what follows it."""
    text = text.strip()
    if len(text) > 220 or text.endswith((",", "-", "/")) or _UNIT.match(text):
        return False
    if text[0].islower() and not re.match(r"[a-z]{1,5}[.)]", text):
        return False  # The second line of a sentence.
    words = [w.strip("’'-") for w in re.findall(r"[^\W\d_][^\W\d_’'-]*", text)]
    long = [w.lower() for w in words if len(w) > 2]
    if not long or all(w in _EMPTY for w in long) or _SIGNED.search(text):
        return False
    figures = sum(any(c.isdigit() for c in w) for w in text.split())
    if figures > 0.5 * len(text.split()) and figures > 1:
        return False
    return len(long) < 4 or max(Counter(long).values()) <= 0.5 * len(long)


def outline(
    marks: Sequence[tuple[str, int, int]], lines: Sequence[tuple[int, str]],
    tables: Sequence[tuple[int, Sequence[Sequence[str]]]], shown: dict[int, str], count: int,
) -> list[tuple[str, int, int]]:  # fmt: skip
    """Title, level and page of each part: from the bookmarks, else from the table of contents."""
    good = _useful([(clean(t), lv, page) for t, lv, page in marks if is_heading(clean(t))], count)
    if good:
        return good
    named = [(m[1], int(m[2])) for page, text in lines if page <= MOST_CONTENTS
             for m in _DOTTED.finditer(text)]  # fmt: skip
    if len(named) < 5:
        named = _in_tables(tables, lines)
    pages = {int(one): n for n, x in reversed(shown.items()) for one in x.split("-")
             if one.isdecimal()}  # fmt: skip
    made = []
    for title, number in named:
        page = pages.get(number, number if not pages else 0)
        if 0 < page <= count and is_heading(clean(title)):
            level = 0 if re.match(r"(?:section|chapter|part)\b", title, re.I) else 1
            made.append((clean(title), level, page))
    ordered = [m for n, m in enumerate(made) if not n or m[2] >= made[n - 1][2]]
    return ordered if len(ordered) >= 5 and len(ordered) > 0.8 * len(made) else []


def _useful(marks: list[tuple[str, int, int]], count: int) -> list[tuple[str, int, int]]:
    """Bookmarks made by hand. Those a program made out of bold lines name sentences and
    signatures, begin somewhere in the middle, or count the same name again and again."""
    marks = sorted(marks, key=lambda x: x[2])
    places = {page for _, _, page in marks}
    if len(places) < 4 or marks[0][2] > 0.35 * count:
        return []
    odd = sum(bool(re.search(r"\(\d\)$|\.$", t)) or len(t.split()) > 14 for t, _, _ in marks)
    return marks if odd < 0.2 * len(marks) else []


def _in_tables(
    tables: Sequence[tuple[int, Sequence[Sequence[str]]]], lines: Sequence[tuple[int, str]]
) -> list[tuple[str, int]]:
    titled = {page for page, text in lines if len(text) < 60 and _TITLE.search(text)}
    for page, rows in tables:
        if page > MOST_CONTENTS:
            break
        found = []
        for row in rows:
            cells = [c for c in row if c.strip()]
            if len(cells) >= 2 and re.fullmatch(r"\d{1,4}(?:\s?[-–]\s?\d{1,4})?", cells[-1]):
                found.append((max(cells[:-1], key=len), int(re.match(r"\d+", cells[-1])[0])))
        numbers = [n for _, n in found]
        head = " ".join(" ".join(r) for r in rows[:2])
        if len(found) >= 5 and numbers == sorted(numbers) and (
            page in titled or re.search(r"\bpage\b", head, re.I)
        ):  # fmt: skip
            return found
    return []


def clean(title: str) -> str:
    title = " ".join(title.replace("_", " ").split()).strip(" .-–—|")
    if not title.isupper() or len(title) < 13:
        return title
    small = {"of", "the", "and", "in", "for", "to", "on", "by", "or", "a", "from", "with"}
    said = [
        w if re.fullmatch(r"\A\W*+(?:[IVX]+|[A-Z]{1,2})\W*", w) and w.lower() not in small
        else w.lower() if n and w.lower() in small else w.capitalize()
        for n, w in enumerate(re.sub(r"([–—])(?=\w)", r"\1 ", title).split())
    ]  # fmt: skip
    return " ".join(said)


def page_titles(texts: Sequence[tuple[int, str]], places: Sequence[int]) -> set[str]:
    """The shapes of short lines that stand first on page after page, as on each page of the notes.
    `places` counts the texts of a page from its top."""
    count: dict[str, set[int]] = {}
    for (page, text), place in zip(texts, places, strict=True):
        if place < 3 and len(text.split()) <= 14 and not _UNIT.match(text):
            count.setdefault(shape(text), set()).add(page)
    return {s for s, pages in count.items() if len(pages) >= 4}


def over_the_page(texts: list[tuple[int, str, bool]]) -> list[tuple[int, str, bool]]:
    """A sentence that goes on overleaf belongs to the page on which it begins."""
    made: list[tuple[int, str, bool]] = []
    for page, text, heading in texts:
        last = made[-1] if made else None
        if (
            last and page == last[0] + 1 and not heading and not last[2]
            and not _STOP.search(last[1]) and re.match(r"[a-z(₹\d]", text) and len(last[1]) > 60
        ):  # fmt: skip
            end = _SENTENCE.search(text)
            whole, text = (text[: end.end()], text[end.end() :].strip()) if end else (text, "")
            if len(whole) <= 600:
                made[-1] = (last[0], f"{last[1]} {whole}", False)
                if text:
                    made.append((page, text, False))
                continue
            text = f"{whole} {text}".strip()
        made.append((page, text, heading))
    return made

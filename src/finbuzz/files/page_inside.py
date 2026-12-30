"""One PDF page in the order in which a person reads it. Runs in the closed box only.

Columns are found by the empty strips between them: a strip that no word crosses for some lines,
with text on both sides. What crosses it, such as a heading over both columns or a wide table,
ends the columns above it, and new ones may begin below. So two sentences never mix.
"""

import re
import statistics
from collections import Counter

import charts_inside as charts
import grid_inside as grid
from letters_inside import Page, rows

EDGE = 0.075
"""The part of the height at the top and the bottom where running lines stand."""
NARROW = 0.12
"""A column is at least this part of the width of the page."""
_STARTS = re.compile(
    r"^(?:[•▪●○■□➢✓–—*-]|\(?(?:[a-zA-Z]|[ivxIVX]{1,5}|\d{1,2})[.)]|\d{1,2}(?:\.\d{1,2}){1,3}\.?)$"
)
_STOP = re.compile(r"[.!?:;]['\"”’)\]]*$")

_LARGE = re.compile(
    r"^[~>≥+]?\s?(?:₹|`|rs\.?|inr|usd|us\$|\$|€)?\s?[-–(]?\d[\d,]*(?:\.\d+)?\)?\s?"
    r"(?:%|x|\+|bps|crores?|cr\.?|lakhs?|lacs?|mn|bn|millions?|billions?|k|[mgt]wh?|mt|kt|years?"
    r"|days?|nos\.?|\s){0,4}[*#^²³¹]?$", re.I,
)  # fmt: skip


FEW_LETTERS = 150


class Block:
    """A paragraph, a heading or a table, in the order of reading."""

    __slots__ = ("bold", "bottom", "card", "cells", "edge", "heading", "lines", "size", "text",
                 "top")  # fmt: skip

    def __init__(self, text="", *, heading=False, edge=False, cells=None, top=0.0, size=0.0):
        self.text, self.heading, self.edge, self.cells = text, heading, edge, cells
        self.top, self.size, self.bottom = top, size, top + size
        self.lines = [text]
        self.card = False
        """A large figure with its name, which is no part of a sentence."""


def read(page):
    """The blocks of the page, and the text that stands on its side at the border."""
    sheet = Page(page)
    if not sheet.words:
        return [], sheet.aside
    grids, words = grid.ruled(sheet)
    bars, words = charts.find(words, sheet.beside)
    grids += bars
    top = EDGE * sheet.height
    edge = _at_the_edge(words, sheet.height)
    held = {id(w) for w in edge}
    body = [w for w in words if id(w) not in held]
    usual = _usual(body)
    made = [Block(_text(r), edge=True, top=r[0].top) for r in rows(w for w in edge if w.top < top)]
    width = sheet.width if sheet.width < 1.3 * sheet.height else sheet.width / 2  # Two pages.
    for part in _ordered(body, grids, width):
        if not isinstance(part, grid.Grid):
            made += _blocks(part, usual)
        elif any(re.search("[A-Za-z]{2}", c) for row in part.cells for c in row):
            made.append(_as_block(part))  # Without a word it is the inside of a chart.
    made += [Block(_text(r), edge=True, top=r[0].top) for r in rows(w for w in edge if w.top > top)]
    return _over_the_break(_with_names(made, usual[0])), sheet.aside


def _at_the_edge(words, height):
    """Lines at the top and the bottom that stand apart from the text beside them."""
    made = []
    low = sorted((w for w in words if w.top > (1 - EDGE) * height), key=lambda w: w.top)
    high = sorted((w for w in words if w.bottom < EDGE * height), key=lambda w: -w.top)
    for side in (low, high):
        outside = {id(w) for w in side}
        for w in side:
            near = [v for v in words if id(v) not in outside and v.x0 < w.x1 and v.x1 > w.x0
                    and max(v.top - w.bottom, w.top - v.bottom) < 0.9 * w.size]  # fmt: skip
            if near:
                outside.discard(id(w))
        # One word of a line that belongs to the text takes the whole line with it.
        made += [w for row in rows(side) if all(id(v) in outside for v in row) for w in row]
    return made


def _text(row):
    return re.sub(r"(\d(?:st|nd|rd|th)) ,", r"\1,", " ".join(w.text for w in row))


def _as_block(found):
    return Block(cells=found.cells, top=found.top)


def _usual(words):
    """Size, colour and weight of the ordinary text of this page."""
    if not words:
        return 10.0, None, 0
    count = Counter()
    for w in words:
        count[(round(w.size * 2) / 2, w.colour, w.bold)] += len(w.text)
    whole = count.total()
    if whole < FEW_LETTERS:  # Beside a table a heading may be longer than the text.
        return min((k for k, n in count.items() if n >= whole / 4), key=lambda k: k[0],
                   default=count.most_common(1)[0][0])  # fmt: skip
    return count.most_common(1)[0][0]


# Columns


def _ordered(words, grids, width):
    """Pieces of the page one after the other: words of one column, or a table."""
    if not words:
        return sorted(grids, key=lambda g: g.top)
    cut = _best_strip(words, grids, width) if len(words) > 20 else None
    if cut is None:
        return _down_the_page(words, grids)
    x, top, bottom = cut
    above = _pick(words, grids, lambda i: i.middle < top)
    left = _pick(words, grids, lambda i: top <= i.middle <= bottom and (i.x0 + i.x1) / 2 < x)
    right = _pick(words, grids, lambda i: top <= i.middle <= bottom and (i.x0 + i.x1) / 2 >= x)
    below = _pick(words, grids, lambda i: i.middle > bottom)
    return [piece for part in (above, left, right, below) for piece in _ordered(*part, width)]


def _pick(words, grids, fits):
    return [w for w in words if fits(w)], [g for g in grids if fits(g)]


def _down_the_page(words, grids):
    made = []
    for one in sorted(grids, key=lambda g: g.top):
        before = [w for w in words if w.middle < one.middle]
        words = [w for w in words if w.middle >= one.middle]
        made += [before, one]
    return [m for m in [*made, words] if m]


def _best_strip(words, grids, width):
    """The place of the strip with the most text on both sides, and where it begins and ends."""
    size = statistics.median(w.size for w in words)
    room = max(7.0, 0.8 * size)
    best, most = None, 0.0
    for x in _starts(words, grids, room):
        cross = sorted(
            (i.top, i.bottom) for i in [*words, *grids] if i.x0 < x - 1.5 and i.x1 > x - room + 1
        )
        for top, bottom in _between(cross, words, grids):
            at = x - room / 2
            worth = _worth(words, grids, at, top, bottom, width, size)
            if worth > most:
                best, most = (at, top, bottom), worth
    if best:
        x, top, bottom = best
        best = (x, _below_picture(words, x, top, bottom),
                _without_heading(words, grids, x, top, bottom))  # fmt: skip
    return best


def _below_picture(words, x, top, bottom):
    """Text beside a picture comes before the columns that begin under both."""
    held = [w for w in words if top <= w.middle <= bottom]
    left = rows(w for w in held if (w.x0 + w.x1) / 2 < x)
    right = rows(w for w in held if (w.x0 + w.x1) / 2 >= x)
    if not left or len(right) < 6:
        return top
    begin = left[0][0]
    for before, line in zip(right[2:], right[3:], strict=False):
        apart = line[0].top - before[0].bottom > 0.9 * begin.size
        if apart and before[0].bottom < begin.top and abs(line[0].top - begin.top) < begin.size:
            return min(begin.top, line[0].top) - 0.5
    return top


def _starts(words, grids, room):
    """Where several lines begin at the same place after an empty strip."""
    count = Counter()
    for row in rows(words):
        for a, b in zip([None, *row], row, strict=False):
            if a is None or b.x0 - a.x1 >= room - 1.5:
                count[round(b.x0)] += 3 if _STARTS.match(b.text) else 1
    for one in grids:
        count[round(one.x0)] += 3
    made = []
    for x, _ in count.most_common(40):
        lines = sum(count[x + d] for d in (-2, -1, 0, 1, 2))
        if lines >= 3 and all(abs(x - k) > 2 for k in made):
            made.append(x)
    left = min(w.x0 for w in words)
    # A heading can hang a little to the left of the text of its column.
    made += [x for x in count if x not in made and any(2 < k - x < 25 for k in made)]
    return [min([w.x0 for w in words if abs(w.x0 - x) <= 3.6] or [x])
            for x in made if x > left + 20]  # fmt: skip


def _between(cross, words, grids):
    """The heights that nothing crosses."""
    items = [*words, *grids]
    top, bottom = min(i.top for i in items) - 1, max(i.bottom for i in items) + 1
    for a, b in cross:
        if a - top > 5:
            yield top, a
        top = max(top, b)
    if bottom - top > 5:
        yield top, bottom


def _without_heading(words, grids, x, top, bottom):
    """The heading of what stands below the columns looks like the last line of one of them."""
    below = min((i.top for i in [*words, *grids] if i.middle > bottom), default=None)
    if below is None:
        return bottom
    held = [w for w in words if top <= w.middle <= bottom]
    left = rows(w for w in held if (w.x0 + w.x1) / 2 < x)
    right = rows(w for w in held if (w.x0 + w.x1) / 2 >= x)
    for mine, other in ((left, right), (right, left)):
        if len(mine) < 2 or not other or mine[-1][0].top < other[-1][0].bottom:
            continue
        last, before = mine[-1][0], mine[-2][0]
        if last.top - before.bottom > max(below - last.bottom, 0) + 0.3 * last.size:
            return last.top - 0.5
    return bottom


def _worth(words, grids, x, top, bottom, width, size):
    left, right = [], []
    for w in words:
        if top <= w.middle <= bottom:
            (left if (w.x0 + w.x1) / 2 < x else right).append(w)
    tables = [g for g in grids if top <= g.middle <= bottom]
    sides = []
    for side, near in ((left, [g for g in tables if g.x1 <= x + 2]),
                       (right, [g for g in tables if g.x0 >= x - 2])):  # fmt: skip
        if not side and not near:
            return 0
        x0, x1 = min(i.x0 for i in [*side, *near]), max(i.x1 for i in [*side, *near])
        lines = rows(side)
        high = len(lines) + sum((g.bottom - g.top) / (1.3 * size) for g in near)
        if x1 - x0 < NARROW * width or high < 3:
            return 0
        sides.append((lines, high, near))
    (a, high_a, tables_a), (b, high_b, tables_b) = sides
    marks = [ln for ln in a if _STARTS.match(ln[-1].text) and x - ln[-1].x1 < 30]
    if any(len(ln) == 1 or ln[-1].x0 - ln[-2].x1 > 0.8 * size for ln in marks):
        return 0  # The mark in front of a line belongs to the text behind it.
    if not tables_a and not tables_b and (_figures(b) or _figures(a) or _pairs(a, b, size)):
        return 0
    return min(high_a, high_b) * (bottom - top)


def _figures(lines):
    """Mostly amounts: a column of a table and not a column of text."""
    words = [w for line in lines for w in line]
    amounts = sum(grid.is_figure(w.text) or bool(grid.EMPTY.match(w.text)) for w in words)
    return amounts > 0.4 * len(words)


def _pairs(left, right, size):
    """A name on the left with its text on the right is one row, also without ruled lines."""
    if len(left) > 0.6 * len(right) or len(left) < 2:
        return False
    tops = [line[0].bottom for line in right]
    blocks = [ln for n, ln in enumerate(left)
              if not n or ln[0].top - left[n - 1][0].bottom > 0.6 * size]  # fmt: skip
    begins = sum(any(abs(ln[0].bottom - t) < 0.25 * size for t in tops) for ln in blocks)
    return len(blocks) >= 3 and begins >= 0.8 * len(blocks) and len(blocks) > 0.3 * len(left)


# Paragraphs


def _blocks(words, usual):
    made, lines = [], []
    for line in rows(words):
        # Large figures side by side, each over or under its own name.
        if lines and (pairs := _side_by_side(lines[-1], line)):
            made += _blocks([w for row in lines[:-1] for w in row], usual) + pairs
            lines = []
        else:
            lines.append(line)
    at = 0
    for first, last, cells in grid.loose(lines):
        made += _paragraphs(lines[at:first], usual)
        made.append(Block(cells=cells, top=lines[first][0].top))
        at = last
    return made + _paragraphs(lines[at:], usual)


def _side_by_side(upper, lower):
    above, below = _phrases(upper), _phrases(lower)
    if len(above) != len(below) or len(above) < 2:
        return []
    if lower[0].top - upper[0].bottom > 1.2 * min(upper[0].size, lower[0].size):
        return []
    large = [all(_LARGE.match(_text(p)) for p in line) for line in (above, below)]
    if large[0] == large[1] or not all(_fits(a, b) for a, b in zip(above, below, strict=True)):
        return []
    names = below if large[0] else above
    if not all(re.search(r"[A-Za-z]{2}", _text(p)) for p in names):
        return []
    made = [Block(f"{_text(a)} {_text(b)}", top=a[0].top, size=b[0].size)
            for a, b in zip(above, below, strict=True)]  # fmt: skip
    for one in made:
        one.card = True
    return made


def _phrases(line):
    made = []
    for w in line:
        if made and w.x0 - made[-1][-1].x1 < 0.6 * max(w.size, made[-1][-1].size):
            made[-1].append(w)
        else:
            made.append([w])
    return made


def _fits(a, b):
    """One stands under the other: they begin at the same place or have the same middle."""
    size = 1.5 * max(a[0].size, b[0].size)
    middles = (a[0].x0 + a[-1].x1) / 2 - (b[0].x0 + b[-1].x1) / 2
    return abs(a[0].x0 - b[0].x0) < size or abs(middles) < size


def _paragraphs(lines, usual):
    if not lines:
        return []
    leading = _leading(lines)
    left = min(line[0].x0 for line in lines)
    right = max(line[-1].x1 for line in lines)
    made, block, before = [], [], None
    for line in lines:
        kind = _style(line, usual)
        if block and _parts(before, line, kind, leading, left, right):
            made.append(_paragraph(block))
            block = []
        block.append((line, kind))
        before = (line, kind)
    if block:
        made.append(_paragraph(block))
    return made


def _leading(lines):
    steps = [b[0].bottom - a[0].bottom for a, b in zip(lines, lines[1:], strict=False)]
    steps = [s for s in steps if s > 0]
    return statistics.median_low(steps) if steps else 0


def _style(line, usual):
    """The look of a heading, or None for ordinary text."""
    size, colour, bold = usual
    text = _text(line)
    if len(line) > 16 or not re.search(r"[A-Za-z]{2}", text) or text[-1] in ",;":
        return None
    own = statistics.median(w.size for w in line)
    if re.search(r"\.{5}", text):
        return None
    if own >= 1.13 * size:
        return ("size", round(own), all(w.bold > bold for w in line))
    if own < 0.9 * size or text[-1] == ".":
        return None
    if all(w.bold > bold for w in line):
        return ("bold", round(own))
    if (
        all(w.colour == line[0].colour for w in line)
        and line[0].colour != colour
        and (
            len(line) <= 10
            and not re.search(r"@|www|http|\w/\w+\.|[-/]$", text)
            and any(len(w.text) > 2 and w.text.isalpha() for w in line)
        )
    ):
        return ("colour", line[0].colour)
    return None


def _parts(before, line, kind, leading, left, right):
    last, other = before
    if any(grid.is_unit(_text(x)) for x in (line, last)):
        return True  # What the amounts below are counted in.
    if (
        other
        and other[0] == "bold"
        and kind is None
        and (min(w.bold for w in line) >= min(w.bold for w in last))
    ):
        return line[0].bottom - last[0].bottom > 1.5 * last[0].size  # Its last line, with a stop.
    if (kind is None) != (other is None) or kind != other:
        return True
    step = line[0].bottom - last[0].bottom
    size = max(line[0].size, last[0].size)
    if kind is not None:
        return step > 1.75 * size or bool(_STARTS.match(line[0].text))
    if step > max(1.25 * leading, 1.22 * size) and step > leading + 1.5:
        return True
    if "....." in _text(last):
        return True
    if _STARTS.match(line[0].text) and not (line[0].text[-1].isdigit()):
        return True
    ended = _STOP.search(last[-1].text) and last[-1].x1 < right - 0.12 * (right - left)
    return bool(ended) and line[0].text[:1].isupper()


def _paragraph(block):
    text = ""
    for line, _ in block:
        more = _text(line)
        if re.search(r"[a-z]-$", text) and more[:1].islower():
            text += more  # A word parted at the end of a line keeps its hyphen.
        else:
            text = f"{text} {more}" if text else more
    line, kind = block[0]
    made = Block(text, heading=kind is not None and len(text.split()) <= 40, top=line[0].top,
                 size=line[0].size)  # fmt: skip
    made.lines, made.bottom = [_text(row) for row, _ in block], block[-1][0][0].bottom
    return made


def _with_names(blocks, usual):
    """A large figure alone belongs to the few words below or above it, whichever is nearer."""
    made, at = [], 0
    while at < len(blocks):
        block = blocks[at]
        if block.cells is None and block.size >= 1.25 * usual and _LARGE.match(block.text):
            before = _near(made[-1] if made else None, block)
            after = _near(block, blocks[at + 1] if at + 1 < len(blocks) else None)
            if after < 99 and after <= before:
                made.append(_as_one(block, blocks[at + 1]))
                at += 2
                continue
            if before < 99:
                made.append(_as_one(made.pop(), block))
                at += 1
                continue
        made.append(block)
        at += 1
    return made


def _near(above, below):
    """The room between two blocks, 99 when they do not belong together."""
    if above is None or below is None or above.cells or below.cells or above.edge or below.edge:
        return 99
    room = below.top - above.bottom
    words = min(len(above.text.split()), len(below.text.split()))
    longest = max(len(above.text.split()), len(below.text.split()))
    small = min(above.size, below.size)
    return max(room, 0) if words and longest <= 24 and -small < room < 1.6 * small else 99


def _as_one(above, below):
    one = Block(f"{above.text} {below.text}", top=above.top, size=min(above.size, below.size))
    one.lines, one.bottom, one.card = above.lines + below.lines, below.bottom, True
    return one


def _over_the_break(blocks):
    """A sentence that goes on in the next column is one sentence."""
    made = []
    for block in blocks:
        last = made[-1] if made else None
        if (
            last and not (last.heading or block.heading or last.edge or block.edge)
            and not (last.card or block.card)
            and last.cells is None and block.cells is None
            and last.top > block.top and not _STOP.search(last.text)
            and re.match(r"[a-z(₹\d]", block.text)
        ):  # fmt: skip
            last.text = f"{last.text} {block.text}"
            last.lines += block.lines
        else:
            made.append(block)
    return made

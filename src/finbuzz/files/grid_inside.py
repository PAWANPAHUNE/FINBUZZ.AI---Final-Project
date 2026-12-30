"""Tables of a PDF page as rows and cells. Runs in the closed box only.

Indian reports rule their tables with lines across and seldom with lines down. So a table is found
by the lines that begin and end at the same place, or by rows whose figures stand under each other,
and its columns by the gaps that run through all of its rows.
"""

import re
from collections import Counter

from letters_inside import rows

FIGURE = re.compile(
    r"^[(\[+–−-]{0,2}(?:₹|Rs\.?|`|\$|€|US\$)?[(–−-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
    r"(?:%|x|X|/-)?[)\]]{0,2}[%*#^@$†‡⁰¹²³⁴⁵⁶⁷⁸⁹]*$"
)
EMPTY = re.compile(r"^(?:[-–—−]{1,2}|nil|n\.?a\.?|\[?[●•]\]?%?|\*|[-–]\*)$", re.I)
YEAR = re.compile(r"^(?:FY\s?)?(?:19|20)\d\d(?:-\d\d(?:\d\d)?)?[*#^]?$", re.I)
UNIT = re.compile(
    r"(?:₹|`|\brs\b\.?|\binr\b|\brupees\b|\$|\bamounts?\b|\bin\b).{0,30}"
    r"\b(?:crores?|lakhs?|lacs?|millions?|mn|cr|thousands?|billions?)\b|^\(?in %\)?$", re.I,
)  # fmt: skip
_MARKER = re.compile(r"^(?:[-•–▪*]|\(?[a-zA-Z]{1,4}[).]|\(?\d{1,2}(?:\.\d{1,2})?[).]?|[a-z]\))$")
_GOES_ON = re.compile(r"(?:[,&/(-]|\b(?:and|or|of|the|in|to|for|on|from|by|with|at|a|an))$", re.I)
_FIRST = re.compile(
    r"^(?:particulars?|categor(?:y|ies)|indicators?|companies|name of|nature of|sr\.? ?no|"
    r"s\.? ?no|sl\.? ?no|no\. [A-Z]|description)\b", re.I,
)  # fmt: skip
_DATES = re.compile(
    r"(?:as at|as on|(?:year|period|months?|quarter) ended|financial year|fiscal|\bFY)", re.I
)
SAME = 12
"""How far the ends of two lines of one table may differ, in points."""


def is_figure(text):
    return bool(FIGURE.match(text)) and not YEAR.match(text)


def is_unit(text):
    """The line that says what amounts are counted in, and not a sentence with an amount."""
    if len(text) >= 60 or not UNIT.search(text):
        return False
    return not re.search(r"\d", text) or (text[0] in "([" and text[-1] in ")]")


class Grid:
    """One table: its place and its rows of cells."""

    def __init__(self, x0, x1, top, bottom, cells):
        self.x0, self.x1, self.top, self.bottom, self.cells = x0, x1, top, bottom, cells

    @property
    def middle(self):
        return (self.top + self.bottom) / 2


def ruled(page):
    """The tables that lines enclose, and the words that are left."""
    found, words = [], page.words
    for x0, x1, bars in (part for frame in _frames(page) for part in _without_prose(page, frame)):
        held = [w for w in words if x0 - 4 <= (w.x0 + w.x1) / 2 <= x1 + 4
                and bars[0] - 1 <= w.middle <= bars[-1] + 1]  # fmt: skip
        if len(held) < 4:
            continue
        pieces = _pieces(rows(held))
        for n, lines in enumerate(pieces):
            part = [w for line in lines for w in line]
            inner = bars if len(pieces) == 1 else _bars_of(lines, bars)
            down = _down(page, x0, x1, inner)
            made = _table(part, inner, down)
            if made is None:
                continue
            if n == len(pieces) - 1:
                part, made = _further(words, part, made, inner, down, x1)
            taken = {id(w) for w in part}
            words = [w for w in words if id(w) not in taken]
            found.append(made)
    return found, words


def _pieces(lines):
    """One frame can hold several tables, each with its own headings and columns."""
    made, first, figures = [], 0, False
    for n, line in enumerate(lines):
        amounts = any(is_figure(w.text) or EMPTY.match(w.text) for w in line[1:])
        if amounts and not _is_dates(line):
            figures = True
        elif figures and (_begins(line) or [w.text for w in line[:3]] == [
            w.text for w in lines[first][:3]] and len(line) > 2):  # fmt: skip
            # The lines of one part above it are its title and stay outside.
            title = n
            while title > first and len(_split(lines[title - 1])) < 3 and not any(
                is_figure(w.text) or EMPTY.match(w.text) for w in lines[title - 1]
            ):  # fmt: skip
                title -= 1
            made.append(lines[first:title])
            first, figures = n, False
    made.append(lines[first:])
    return [m for m in made if len(m) > 1] or [lines]


def _begins(line):
    """Whether this line is the first heading of another table."""
    text = " ".join(w.text for w in line)
    if len(_split(line)) < 2 and not _DATES.search(text):
        return False
    return bool(_FIRST.match(text)) or len(_DATES.findall(text)) > 1


def _bars_of(lines, bars):
    top, bottom = lines[0][0].top, max(w.bottom for w in lines[-1])
    inside = [b for b in bars if top - 3 <= b <= bottom + 3]
    if not inside or inside[0] > lines[0][0].middle:
        inside.insert(0, top - 1)
    if inside[-1] < lines[-1][0].middle:
        inside.append(bottom + 1)
    return inside


def _down(page, x0, x1, bars):
    """Lines down inside the frame: place, and the part of its height they cover."""
    high = max(1.0, bars[-1] - bars[0])
    count = {}
    for a, b, at in page.down:
        part = min(b, bars[-1] + 2) - max(a, bars[0] - 2)
        if x0 - 3 <= at <= x1 + 3 and part > 0:
            near = next((k for k in count if abs(k - at) <= 3), at)
            count.setdefault(near, []).append((max(a, bars[0]), min(b, bars[-1])))
    return [(at, spans, sum(b - a for a, b in spans) / high) for at, spans in sorted(count.items())]


# Frames


def _frames(page):
    """Lines across that begin and end at the same place, from top to bottom."""
    open_, done = [], []
    wide = [(a, b, at) for a, b, at in page.across if b - a >= 60 and not _is_link(page, a, b, at)]
    for a, b, at in wide:
        frame = next(
            (f for f in reversed(open_) if abs(f[0] - a) <= SAME and abs(f[1] - b) <= SAME), None
        )
        if frame is None:
            open_.append([a, b, [at]])
            continue
        if _ends_between(page, frame, at):
            done.append(frame)
            open_.remove(frame)
            open_.append([a, b, [at]])
        elif at - frame[2][-1] > 1.2:
            frame[2].append(at)
            frame[0], frame[1] = min(frame[0], a), max(frame[1], b)
    frames = [f for f in [*done, *open_] if len(f[2]) > 1]
    frames.sort(key=lambda f: f[0] - f[1])
    kept = []
    for a, b, bars in frames:
        for wide_one in kept:
            c, d, more = wide_one
            if c - 5 <= a and b <= d + 5 and b - a > 0.7 * (d - c):
                # A cell over several rows breaks the lines beside it.
                more += [y for y in bars if more[0] < y < more[-1]
                         and all(abs(y - z) > 1.2 for z in more)]  # fmt: skip
                more.sort()
        # A line under half a heading belongs to the wider table around it.
        bars = [y for y in bars if not any(
            c - 5 <= a and b <= d + 5 and more[0] - 2 <= y <= more[-1] + 2 for c, d, more in kept
        )]  # fmt: skip
        if len(bars) > 1:
            kept.append((a, b, list(bars)))
    return sorted(kept, key=lambda f: f[2][0])


def _without_prose(page, frame):
    """The parts of a frame that are a table. A border around the page, or a coloured heading at
    its top, also encloses paragraphs: they have no lines down, and the table has."""
    x0, x1, bars = frame
    walls = [(a, b) for a, b, x in page.down if x0 + 12 < x < x1 - 12]
    bands = [_is_prose(page, x0, x1, a, b, walls) for a, b in zip(bars, bars[1:], strict=False)]
    if not walls or not any(bands):
        return [frame]
    made, first = [], 0
    for n, prose in enumerate([*bands, True]):
        if prose:
            if n > first and any(a < bars[n] - 2 and b > bars[first] + 2 for a, b in walls):
                made.append((x0, x1, bars[first : n + 1]))
            first = n + 1
    return made


def _is_prose(page, x0, x1, top, bottom, walls):
    if any(min(b, bottom) - max(a, top) > 0.5 * (bottom - top) for a, b in walls):
        return False
    lines = rows([w for w in page.words if x0 - 4 <= (w.x0 + w.x1) / 2 <= x1 + 4
                  and top < w.middle < bottom])  # fmt: skip
    long = sum(line[-1].x1 - line[0].x0 > 0.6 * (x1 - x0) and len(line) > 5 for line in lines)
    return long >= 2


def _is_link(page, a, b, at):
    """The line under a long address on the web is no line of a table."""
    return any(
        abs(w.x0 - a) < 4 and abs(w.x1 - b) < 4 and w.bottom - 3 < at < w.bottom + 3
        and re.search(r"[/.@]", w.text) for w in page.words
    )  # fmt: skip


def _ends_between(page, frame, at):
    """Whether one table ends at the last line and another begins at this one."""
    x0, x1, bars = frame
    held = rows([w for w in page.words if x0 - 4 <= (w.x0 + w.x1) / 2 <= x1 + 4
                 and bars[-1] < w.middle < at])  # fmt: skip
    if not held:
        return at - bars[-1] > 30
    if any(a <= bars[-1] + 2 and b >= at - 2 for a, b, x in page.down if x0 + 5 < x < x1 - 5):
        return False
    if len(bars) > 1 and _border(page, frame, bars[-2], bars[-1]):
        if _border(page, frame, bars[-1], at):
            return False
        # Only the coloured headings can have a border, so two closed rows are asked for.
        closed = len(bars) > 2 and _border(page, frame, bars[-3], bars[-2])
        if closed and all(len(_split(row)) == 1 for row in held):
            return True
    texts = [" ".join(w.text for w in row) for row in held]
    if len(bars) > 1 and not any(is_unit(t) for t in texts[-2:]):
        before = rows([w for w in page.words if x0 - 4 <= (w.x0 + w.x1) / 2 <= x1 + 4
                       and bars[-2] < w.middle < bars[-1]])  # fmt: skip
        if _same_strip(before, held):
            return False
    second = [parts[1][0].x0 for row in held if len(parts := _split(row)) > 1]
    if second and all(row[0].x1 < min(second) and (
        len(_split(row)) > 1 or row[-1].x1 < min(second) or row[0].x0 > min(second) - 3
    ) for row in held):  # fmt: skip
        return False  # A row whose cells hold several lines.
    apart = sum(len(_split(row)) > 1 for row in held)
    if len(bars) > 2 and apart < len(held) and any(is_unit(t) for t in texts[-2:]):
        return True
    if len(held) >= 4 and apart < 0.4 * len(held):
        return len(bars) < 3 or max(map(len, texts)) > 0.12 * (x1 - x0)
    # Prose or a heading over the full width between two tables.
    return not apart and len(held) > 1 and len(bars) > 2 and (
        max(map(len, texts)) > 0.12 * (x1 - x0)
    )  # fmt: skip


def _border(page, frame, top, bottom):
    """Whether lines down close the table on both sides between these heights."""
    held = [x for a, b, x in page.down if a <= top + 2 and b >= bottom - 2]
    return all(any(abs(x - side) <= 3 for x in held) for side in frame[:2])


def _same_strip(above, below):
    """Whether one empty strip runs through both rows, with words on both sides."""
    if len(above) + len(below) < 3 or not above or not below:
        return False
    a, b = (_strips(part) for part in (above, below))
    first = below[0]
    both = [q for q in b if first[0].x1 <= q[0] + 1 and first[-1].x0 >= q[1] - 1]
    return any(min(p[1], q[1]) - max(p[0], q[0]) > 3 for p in a for q in both)


def _strips(lines):
    held = sorted((w.x0, w.x1) for line in lines for w in line)
    found, end = [], held[0][1]
    for a, b in held[1:]:
        if a - end > 3:
            found.append((end, a))
        end = max(end, b)
    return found


def _split(row, wide=1.1):
    """The parts of a row that stand apart."""
    parts = [[row[0]]]
    for a, b in zip(row, row[1:], strict=False):
        if b.x0 - a.x1 > wide * max(a.size, b.size):
            parts.append([])
        parts[-1].append(b)
    return parts


# Rows and columns


def _table(held, bars, down):
    lines = rows(held)
    top = _header(lines, bars)
    body = lines[top:] or lines
    edges = _columns(lines, body, bars, down)
    finer = _finer(body, edges)
    whole_height = [(bars[0], bars[-1])]
    down = sorted([*down, *((e, whole_height, 1.0) for e in finer if e not in edges)])
    edges = finer
    if not edges:
        return None
    above = _head_edges(lines[:top], body, edges, down) if top else edges
    cells = [_cells(line, above if n < top else edges, down) for n, line in enumerate(lines)]
    figures = sum(any(is_figure(c) or EMPTY.match(c) for c in row[1:]) for row in cells[top:])
    whole = _covers(down)
    # A box around prose, or lines above and below two columns of text, is no table.
    if not figures and not whole and (len(bars) < 3 or top == 0 or top > 4):
        return None
    if not figures and whole and sum(sum(map(bool, r)) > 1 for r in cells) < 1:
        return None
    x0, x1 = min(w.x0 for w in held), max(w.x1 for w in held)
    made = _joined(lines, cells, bars, top, _closed(down, lines))
    return Grid(x0, x1, min(bars[0], lines[0][0].top), bars[-1], made) if made else None


def _covers(down):
    return sum(part > 0.6 for *_, part in down) >= 3


def _header(lines, bars):
    """How many lines stand above the first row with an amount, and above the first inner line."""
    first = next((n for n, line in enumerate(lines)
                  if any(is_figure(w.text) or EMPTY.match(w.text) for w in line[1:])
                  and not _is_dates(line)), len(lines))  # fmt: skip
    for bar in bars[1:-1]:
        above = sum(line[0].middle < bar for line in lines)
        if above and above <= 6:
            if first == len(lines) or above <= first:
                return above
            break
    return first if first < len(lines) and first <= 6 else 0


def _is_dates(line):
    text = " ".join(w.text for w in line)
    return bool(re.search(r"\b(?:march|september|december|june|20\d\d)\b", text, re.I)) and not any(
        "," in w.text and is_figure(w.text) and len(w.text) > 3 for w in line
    )


def _columns(lines, body, bars, down):
    """The places between the columns."""
    x0, x1 = min(w.x0 for line in lines for w in line), max(w.x1 for line in lines for w in line)
    if _covers(down):
        edges = [at for at, _, part in down if part > 0.45 and x0 + 4 < at < x1 - 4]
        return edges
    size = sorted(w.size for line in lines for w in line)[sum(map(len, lines)) // 2]
    with_figures = [ln for ln in body if any(is_figure(w.text) for w in ln[1:])]
    used = body
    if len(with_figures) >= 2:
        # A title inside the table may run over several columns.
        used = [ln for ln in body if len(_split(ln)) > 1 or is_figure(ln[-1].text)]
    room = 0.45 if len(used) >= 6 else 0.7 if len(used) >= 3 else 1.1
    may = int(0.05 * len(used)) + (len(used) >= 12)
    changes = sorted([(w.x0, 1) for ln in used for w in _runs(ln)]
                     + [(w.x1, -1) for ln in used for w in _runs(ln)])  # fmt: skip
    edges, deep, since = [], 0, None
    for at, step in changes:
        before, deep = deep, deep + step
        if before > may >= deep:
            since = at
        elif before <= may < deep and since is not None:
            if at - since >= room * size and since > x0:
                edges.append((since + at) / 2)
            since = None
    more = [at for at, _, part in down if part > 0.5 and x0 + 4 < at < x1 - 4]
    for at in more:
        crossing = sum(w.x0 + 2 < at < w.x1 - 2 for ln in used for w in ln)
        if crossing <= may and all(abs(at - e) > 6 for e in edges):
            left = [e for e in edges if e < at]
            right = [e for e in edges if e > at]
            a, b = (left[-1] if left else x0), (right[0] if right else x1)
            inside = [w for ln in used for w in ln if a < (w.x0 + w.x1) / 2 < b]
            if any(w.x1 <= at + 2 for w in inside) and any(w.x0 >= at - 2 for w in inside):
                edges.append(at)
    return sorted(edges)


def _finer(body, edges):
    """Parts a column in which most rows hold the same number of figures beside each other."""
    places = [float("-inf"), *edges, float("inf")]
    made = list(edges)
    for low, high in zip(places, places[1:], strict=False):
        held = []
        for line in body:
            words = [w for w in line if low < (w.x0 + w.x1) / 2 < high]
            marks = [w for w in words if is_figure(w.text) or EMPTY.match(w.text)]
            if low == float("-inf"):
                # In the first column the figures follow the name.
                marks = _behind_name(words)
            elif len(marks) != len(words):
                continue
            if marks:
                held.append(marks)
        if len(held) < 2:
            continue
        counts = Counter(len(m) for m in held)
        usual, often = counts.most_common(1)[0]
        if usual < 2 or often < 0.6 * len(held):
            continue
        same = [m for m in held if len(m) == usual]
        for i in range(usual - 1):
            left, right = max(m[i].x1 for m in same), min(m[i + 1].x0 for m in same)
            if right <= left:
                # Figures in the middle of their column: part them half way between the columns.
                left = sum((m[i].x0 + m[i].x1) / 2 for m in same) / len(same)
                right = sum((m[i + 1].x0 + m[i + 1].x1) / 2 for m in same) / len(same)
            made.append((left + right) / 2)
    return sorted(made)


def _behind_name(words):
    """The last word of a name and the figures that stand apart behind it."""
    for n, (a, b) in enumerate(zip(words, words[1:], strict=False)):
        figure = is_figure(b.text) or EMPTY.match(b.text)
        if figure and not is_figure(a.text) and b.x0 - a.x1 > 0.9 * b.size:
            tail = []
            for w in words[n + 1 :]:
                if not (is_figure(w.text) or EMPTY.match(w.text)):
                    break
                tail.append(w)
            return [a, *tail]
    return []


def _head_edges(head, body, edges, down):
    """Where the headings part. They are wider than the figures under them, so the middle of the
    gap between two columns of figures can lie inside a heading. A heading over several columns
    has no gap there: the border is then put behind it."""
    made = []
    places = [*edges, float("inf")]
    spans = []
    for n in range(len(places)):
        low = places[n - 1] if n else float("-inf")
        held = [w for ln in body for w in ln if low < (w.x0 + w.x1) / 2 < places[n]]
        spans.append((min(w.x0 for w in held), max(w.x1 for w in held)) if held else None)
    for n, edge in enumerate(edges):
        left, right = spans[n], spans[n + 1]
        if not left or not right:
            made.append(edge)
            continue
        low, high = min(edge, left[1]) - 45, max(edge, right[0]) + 5
        low = max(low, (left[0] + left[1]) / 2 if n else left[0], made[-1] + 4 if made else 0)
        walls = [at for at, *_ in down if low <= at <= high]
        clear = [at for at in walls if not _crossed(head, at)]
        if clear:
            made.append(min(clear, key=lambda at: abs(at - edge)))
            continue
        gaps = _gaps(head, low, high)
        made.append(min(gaps, key=lambda g: (-min(g[1] - g[0], 9), abs(sum(g) / 2 - edge)))
                    if gaps else edge)  # fmt: skip
        if gaps:
            made[-1] = sum(made[-1]) / 2
    return made


def _crossed(lines, at):
    return any(w.x0 + 1.5 < at < w.x1 - 1.5 for ln in lines for w in ln)


def _gaps(lines, low, high):
    """Room that runs through all lines, wider than between two words."""
    held = sorted((w.x0, w.x1) for ln in lines for w in ln)
    usual = sorted(b.x0 - a.x1 for ln in lines for a, b in zip(ln, ln[1:], strict=False))
    least = 1.0 if len(lines) > 1 else 1.4 * usual[len(usual) // 2] if usual else 1.0
    found, end = [], None
    for a, b in held:
        if end is not None and a - end >= least and a > low and end < high:
            found.append((max(end, low), min(a, high)))
        end = b if end is None else max(end, b)
    return found


def _runs(line):
    """Words that belong together, so that the room between two words is no column."""
    made = []
    for w in line:
        if made and w.x0 - made[-1].x1 <= 0.36 * w.size and not is_figure(w.text):
            made[-1] = _Run(made[-1].x0, w.x1)
        else:
            made.append(_Run(w.x0, w.x1))
    return made


class _Run:
    __slots__ = ("x0", "x1")

    def __init__(self, x0, x1):
        self.x0, self.x1 = x0, x1


def _cells(line, edges, down):
    """Each word in its column. Words that run on over a border stay together in the first one."""
    made = [[] for _ in range(len(edges) + 1)]
    walls = [at for at, spans, _ in down if any(a - 2 <= line[0].middle <= b + 2 for a, b in spans)]
    if _covers(down):
        return _between_walls(line, edges, walls)
    part, last = 0, None
    for w in line:
        at = sum(e < (w.x0 + w.x1) / 2 for e in edges)
        if last is not None and at != part:
            gap = w.x0 - last.x1
            wall = any(last.x1 - 3 <= x <= w.x0 + 3 for x in walls)
            figure = is_figure(w.text) or EMPTY.match(w.text) or is_figure(last.text)
            if gap <= 0.36 * w.size and not wall and not figure and at > part:
                at = part
        made[at].append(w.text)
        part, last = at, w
    return [" ".join(x) for x in _spread(made)]


def _spread(cells):
    """ "For the year ended For the year ended" over two columns is the heading of each."""
    for at, words in enumerate(cells):
        end = next((n for n in range(at + 1, len(cells)) if cells[n]), len(cells))
        for times in range(end - at, 1, -1):
            size = len(words) // times
            if size > 1 and words == words[:size] * times:
                cells[at : at + times] = [words[:size] for _ in range(times)]
                break
    return cells


def _between_walls(line, edges, walls):
    """In a table with all its lines a cell ends at a line and nowhere else."""
    made, at, last = [[] for _ in range(len(edges) + 1)], 0, None
    closed = any(x <= line[0].x0 + 1 for x in walls) and any(x >= line[-1].x1 - 1 for x in walls)
    for w in line:
        wall = last is not None and any(last.x1 - 3 <= x <= w.x0 + 3 for x in walls)
        if last is None or wall or (not closed and w.x0 - last.x1 > 1.6 * w.size):
            column = sum(e < (w.x0 + w.x1) / 2 for e in edges)
            left = max((x for x in walls if x <= w.x0 + 3), default=0)
            first = sum(e <= left + 4 for e in edges)
            # A cell over several columns stands in the first of them.
            at = min(column, first) if wall and not made[min(column, first)] else column
        made[at].append(w.text)
        last = w
    return [" ".join(x) for x in _spread(made)]


def _closed(down, lines):
    """Lines around every cell, so that all the text between two lines across is one row."""
    x0, x1 = min(ln[0].x0 for ln in lines), max(ln[-1].x1 for ln in lines)
    whole = [at for at, _, part in down if part > 0.9]
    return len(whole) > 2 and whole[0] <= x0 + 1 and whole[-1] >= x1 - 1


def _joined(lines, cells, bars, top, closed=False):
    """Lines of text that make one row of the table."""
    made, block, last = [], [], None
    for n, line in enumerate(lines):
        band = sum(b < line[0].middle for b in bars)
        if block and (band != last or n == top):
            made += _rows_of(block, len(made) == 0 and n <= top and not closed)
            block = []
        block.append(cells[n])
        last = band
    made += _rows_of(block, not made and top >= len(lines) and not closed)
    return _without_markers([r for r in made if any(r)])


def _rows_of(block, header):
    if len(block) == 1:
        return block
    if header:
        # A heading over several columns stands in the first of them, so its line stays alone.
        filled = [sum(map(bool, r[1:])) for r in block]
        over = max((n for n, count in enumerate(filled[:-1])
                    if count < max(filled[n + 1 :])), default=-1)  # fmt: skip
        return [*block[: over + 1], _together(block[over + 1 :])]
    amounts = [sum(bool(is_figure(c) or EMPTY.match(c)) for c in r[1:]) for r in block]
    if sum(bool(a) for a in amounts) <= 1:
        return [_together(block)]
    made = []
    for row, count in zip(block, amounts, strict=True):
        text = next((c for c in row if c), "")
        only = sum(map(bool, row)) == 1 and bool(row[0]) and not count
        fits = made and (text[:1].islower() or _GOES_ON.search(made[-1][0]))
        if fits and (only or _waits(made[-1])):
            made[-1] = _together([made[-1], row])
        else:
            made.append(row)
    return made


def _waits(row):
    return bool(row[0]) and not any(row[1:])


def _together(block):
    width = max(map(len, block))
    return [" ".join(r[i] for r in block if i < len(r) and r[i]) for i in range(width)]


def _without_markers(cells):
    """ "a)" and "-" in front of a name are part of it, unless they have a heading of their own."""
    while cells and len(cells[0]) > 2:
        lead = [r for r in cells if r[0]]
        marks = sum(bool(_MARKER.match(r[0])) for r in lead)
        fits = all(_MARKER.match(r[0]) or not r[1] for r in lead)
        if lead and (cells[0][0] or not marks or not fits or any(is_figure(r[1]) for r in cells)):
            break
        cells = [[" ".join(x for x in r[:2] if x), *r[2:]] for r in cells]
    empty = [i for i in range(max(map(len, cells), default=0)) if not any(r[i] for r in cells)]
    return [[c for i, c in enumerate(r) if i not in empty] for r in cells]


# Below and above the lines


def _further(words, held, made, bars, down, x1):
    """The last rows can stand below the last line, and the heading above the first one."""
    if _covers(down):
        return held, made
    x0 = min(w.x0 for w in held)
    lines = rows(held)
    size = lines[-1][0].size
    right = [w for line in lines for w in line if is_figure(w.text)]
    if len(right) < 2:
        return held, made
    below = rows([w for w in words if w.middle > bars[-1] and w.x0 >= x0 - 6 and w.x1 <= x1 + 6])
    more, last = [], bars[-1]
    for line in below[:3]:
        fits = [w for w in line if is_figure(w.text)
                and any(min(w.x1, r.x1) - max(w.x0, r.x0) > 0 for r in right)]  # fmt: skip
        parts = _split(line)
        if line[0].top - last > 0.9 * size or not fits or len(fits) < len(parts) - 1:
            break
        more += line
        last = line[0].bottom
    if not more:
        return held, made
    again = _table([*held, *more], [*bars, last + 1], down)
    return ([*held, *more], again) if again else (held, made)


# Without lines


def loose(lines):
    """Rows of a text column whose figures stand under each other: (first, last, cells)."""
    found, at = [], 0
    while at < len(lines):
        end = at
        misses = 0
        for n in range(at, len(lines)):
            if _amounts(lines[n]):
                end, misses = n + 1, 0
            elif n == at or misses == 2 or len(lines[n]) > 9:
                break
            else:
                misses += 1
        block = lines[at:end]
        if sum(_amounts(line) for line in block) >= 3 and _aligned(block):
            first = at
            while first > (found[-1][1] if found else 0) and _is_head(lines[first - 1], block):
                first -= 1
            block = lines[first:end]
            top = at - first
            edges = _columns(block, block[top:], [], [])
            if edges:
                cells = [_cells(line, edges, []) for line in block]
                bars = [block[0][0].top - 1, block[-1][0].bottom + 1]
                if made := _joined(block, cells, bars, top):
                    found.append((first, end, made))
        at = max(end, at + 1)
    return found


def _amounts(line):
    parts = _split(line, 0.9)
    return len(parts) > 1 and all(
        any(is_figure(w.text) or EMPTY.match(w.text) for w in p) and len(p) <= 3 for p in parts[1:]
    ) and any(is_figure(w.text) for w in line[1:])  # fmt: skip


def _aligned(block):
    ends = sorted(line[-1].x1 for line in block if _amounts(line))
    near = max(sum(abs(e - x) <= 4 for e in ends) for x in ends)
    return near >= 0.6 * len(ends)


def _is_head(line, block):
    parts = _split(line, 0.9)
    first = block[0][-1]
    text = " ".join(w.text for w in line)
    return len(line) <= 16 and abs(line[-1].x1 - first.x1) < 40 and len(parts) > 1 and (
        bool(re.search(r"20\d\d|\bFY|march|particulars|quarter|year|note|%", text, re.I))
    )  # fmt: skip

"""Letters of a PDF page as words with their place. Runs in the closed box only.

A page can stand on its side, a letter can be printed twice to look bold, and the mark of a
footnote stands high beside a figure. A figure is never changed: a small raised digit behind it
becomes the sign ² and not one more digit.
"""

import re
from bisect import bisect_left
from collections import Counter

RUPEE = "₹"
THIN = 0.1
"""Of the size of the letters. A real space is about a quarter."""
_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_WEIGHTS = (
    (3, re.compile(r"(?<!semi)(?<!demi)bold|bld\b|black|heavy|[-,]bd\b", re.I)),
    (2, re.compile(r"semi|demi", re.I)), (1, re.compile(r"medium|-md\b", re.I)),
)  # fmt: skip
"""How heavy the letters are. A heading is heavier than the text of its page, whatever that is."""
_ENDINGS = ("st", "nd", "rd", "th")
_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


class Word:
    __slots__ = ("bold", "bottom", "colour", "size", "text", "top", "x0", "x1")

    def __init__(self, text, x0, x1, top, bottom, size, bold=0, colour=None):
        self.text, self.x0, self.x1, self.top, self.bottom = text, x0, x1, top, bottom
        self.size, self.bold, self.colour = size, bold, colour

    @property
    def middle(self):
        return (self.top + self.bottom) / 2


class Page:
    """Words and ruled lines, as a person sees them who turns the sheet upright."""

    def __init__(self, page):
        chars = [_upright(c) for c in page.chars]
        self.width, self.height = float(page.width), float(page.height)
        self.way = _main_way(chars)
        marks = [*page.lines, *page.rects, *page.curves]
        self.aside, self.beside = [], []
        if self.way:
            other = [c for c in chars if _way(c) != self.way]
            chars = [self._turned(c) for c in chars if _way(c) == self.way]
            marks = [self._turned(m) for m in marks]
            self.width, self.height = self.height, self.width
        else:
            other = [c for c in chars if _way(c)]
            chars = [c for c in chars if not _way(c)]
        self.words = words(chars)
        for way in ("up", "down"):
            if side := [c for c in other if _way(c) == way]:
                turned = words([_turn(c, way, page.width, page.height) for c in side])
                self.aside += [" ".join(w.text for w in row) for row in rows(turned)]
                if not self.way:
                    self.beside += [_back(w, way, self.width, self.height) for w in turned]
        self.across, self.down = _rules(marks, self.width, self.height)

    def _turned(self, thing):
        return _turn(thing, self.way, self.width, self.height)


def _way(char):
    """ "" for upright, else where the text runs: up or down the sheet."""
    a, b, c, d = char["matrix"][:4]
    if abs(a) + abs(d) >= abs(b) + abs(c):
        return ""
    return "up" if b > 0 else "down"


def _upright(char):
    """The box of a slanted letter is wider than its place in the line, so words would run on."""
    a, b, c = char["matrix"][:3]
    if not b and a > 0 and c > 0:
        lean = c / a * (float(char["bottom"]) - float(char["top"]))
        if 0 < lean < float(char["x1"]) - float(char["x0"]):
            return {**char, "x1": float(char["x1"]) - lean}
    return char


def _main_way(chars):
    count = Counter(_way(c) for c in chars if not c["text"].isspace())
    return count.most_common(1)[0][0] if count else ""


def _turn(thing, way, width, height):
    x0, x1, top, bottom = (float(thing[k]) for k in ("x0", "x1", "top", "bottom"))
    if way == "down":
        place = {"x0": top, "x1": bottom, "top": float(width) - x1, "bottom": float(width) - x0}
    else:
        place = {"x0": float(height) - bottom, "x1": float(height) - top, "top": x0, "bottom": x1}
    # For letters on their side the library gives the width of the letter as the size.
    return {**thing, **place, "size": place["bottom"] - place["top"]}


def _back(word, way, width, height):
    """Where a word on its side stands on the sheet, as the figure beside the bar of a chart."""
    if way == "up":
        place = (word.top, word.bottom, height - word.x1, height - word.x0)
    else:
        place = (width - word.bottom, width - word.top, word.x0, word.x1)
    return Word(word.text, *place, word.size, word.bold, word.colour)


# Words


def words(chars):
    glyphs, spaces, seen = [], [], set()
    for c in chars:
        text = c["text"]
        size = float(c["size"]) or float(c["bottom"]) - float(c["top"])
        if text.isspace():
            # A hair space only moves two letters or two digits a little apart.
            if float(c["x1"]) - float(c["x0"]) >= THIN * size:
                spaces.append(c)
            continue
        if size < 1.5 or text.startswith("(cid:"):
            continue
        # The same letter in the same place again is a trick to print it bold.
        at = (text, round(c["x0"]), round(c["top"]))
        if at in seen:
            continue
        seen.add(at)
        font = c.get("fontname") or ""
        text = "".join(_LIGATURES.get(x, x) for x in text)
        if "rupee" in font.lower() and len(text) == 1 and (text.isalpha() or text in "`$"):
            text = RUPEE
        glyphs.append(Word(text, float(c["x0"]), float(c["x1"]), float(c["top"]),
                           float(c["bottom"]), size, _weight(font),
                           _colour(c)))  # fmt: skip
    made = []
    for line in _on_one_line(glyphs):
        made += _cut(line, spaces)
    return _with_raised(made)


def _weight(font):
    return next((n for n, fits in _WEIGHTS if fits.search(font)), 0)


def _colour(char):
    colour = char.get("non_stroking_color")
    if isinstance(colour, (tuple, list)):
        return tuple(round(float(x), 2) for x in colour if isinstance(x, (int, float)))
    return (round(float(colour), 2),) if isinstance(colour, (int, float)) else None


def _on_one_line(glyphs):
    """Letters with one foot line. Raised ones are a line of their own at first."""
    lines = []
    for g in sorted(glyphs, key=lambda g: (g.bottom, g.x0)):
        for line in reversed(lines[-6:]):
            if abs(line[-1].bottom - g.bottom) <= 0.12 * max(g.size, line[-1].size) and (
                0.8 < g.size / line[-1].size < 1.25
            ):
                line.append(g)
                break
        else:
            lines.append([g])
    return lines


def _cut(line, spaces):
    line.sort(key=lambda g: g.x0)
    top, bottom = min(g.top for g in line), max(g.bottom for g in line)
    # Only the spaces of this line: those of small print below a large figure stand under it.
    blanks = sorted(
        (float(s["x0"]), float(s["x1"])) for s in spaces
        if top < (float(s["top"]) + float(s["bottom"])) / 2 < bottom
        and abs(float(s["bottom"]) - bottom) < 0.35 * (bottom - top)
    )  # fmt: skip
    made, at = [], 0
    for g in line:
        last = made[-1] if made else None
        gap = g.x0 - last.x1 if last else 0
        while at < len(blanks) and blanks[at][1] <= (last.x1 if last else g.x0) - 0.05 * g.size:
            at += 1
        # A space that lies under a letter is no space: "T he" is "The".
        spaced = last and any(
            last.x1 - 0.12 * g.size <= a <= g.x0 - 0.02 * g.size for a, _ in blanks[at : at + 4]
        )
        if last and not (gap > 0.27 * g.size or spaced):
            last.text += g.text
            last.x1, last.top = max(last.x1, g.x1), min(last.top, g.top)
            last.bottom, last.bold = max(last.bottom, g.bottom), min(last.bold, g.bold)
        else:
            made.append(Word(g.text, g.x0, g.x1, g.top, g.bottom, g.size, g.bold, g.colour))
    return _drawn_apart(made)


def _drawn_apart(line):
    """ "A T  A  G L A N C E" is a title with room between its letters."""
    lone = sum(len(w.text) == 1 and w.text.isalpha() for w in line)
    if len(line) < 5 or lone < 0.8 * len(line):
        return line
    gaps = sorted(b.x0 - a.x1 for a, b in zip(line, line[1:], strict=False))
    usual = gaps[len(gaps) // 2]
    made = [line[0]]
    for w in line[1:]:
        if w.x0 - made[-1].x1 <= usual * 1.6 + 0.3:
            made[-1].text += w.text
            made[-1].x1 = w.x1
        else:
            made.append(w)
    return made


def _with_raised(found):
    """ "31" and a small "st" are one word. A small 2 behind a figure becomes ²."""
    by_end = sorted(found, key=lambda w: w.x1)
    ends = [w.x1 for w in by_end]  # As they were, because a word grows when a mark joins it.
    gone = set()
    for w in found:
        if len(w.text) > 6:
            continue
        for at in range(bisect_left(ends, w.x0 - 0.3 * w.size), len(ends)):
            v = by_end[at]
            if ends[at] > w.x0 + 0.35 * w.size:
                break
            if (
                v is not w
                and id(v) not in gone
                and w.size <= 0.82 * v.size
                and (v.top - 0.35 * v.size <= w.middle <= v.bottom)
            ):
                v.text += _raised(w.text, v.text)
                v.x1 = max(v.x1, w.x1)
                gone.add(id(w))
                break
    return [w for w in found if id(w) not in gone]


def _raised(mark, before):
    if mark.lower() in _ENDINGS and before[-1:].isdigit():
        return mark
    if mark.isdigit():
        return mark.translate(_RAISED)
    return mark if mark in "*#^®™@$†‡" else f" {mark}"


def rows(found):
    """Words side by side, from top to bottom, each row from left to right."""
    made = []
    for w in sorted(found, key=lambda w: (w.middle, w.x0)):
        for row in reversed(made[-3:]):
            low = min(w.bottom - w.top, row[1] - row[0])
            if min(w.bottom, row[1]) - max(w.top, row[0]) > 0.5 * low:
                row[2].append(w)
                if len(row[2]) < 4:
                    row[0], row[1] = min(row[0], w.top), max(row[1], w.bottom)
                break
        else:
            made.append([w.top, w.bottom, [w]])
    made.sort(key=lambda r: r[0])
    return [sorted(r[2], key=lambda w: w.x0) for r in made]


# Ruled lines


def _rules(marks, width, height):
    """Lines across and down, also those drawn as thin boxes and as the edges of coloured cells."""
    across, down = [], []
    for m in marks:
        x0, x1 = max(0.0, float(m["x0"])), min(width, float(m["x1"]))
        top, bottom = float(m["top"]), float(m["bottom"])
        wide, high = x1 - x0, bottom - top
        if wide < 0 or high < 0 or (wide > 0.97 * width and high > 0.5 * height):
            continue
        if high <= 2.5:
            across += [(x0, x1, (top + bottom) / 2)] if wide > 3 else []
        elif wide <= 2.5:
            down.append((top, bottom, (x0 + x1) / 2))
        elif m.get("object_type") == "rect" and high < 0.7 * height and not _white(m):
            across += [(x0, x1, top), (x0, x1, bottom)]
            down += [(top, bottom, x0), (top, bottom, x1)]
    return _joined(across), _joined(down)


def _white(mark):
    if mark.get("stroke"):
        return False
    colour = mark.get("non_stroking_color")
    values = colour if isinstance(colour, (tuple, list)) else (colour,)
    numbers = [v for v in values if isinstance(v, (int, float))]
    return bool(numbers) and (
        all(v == 0 for v in numbers) if len(numbers) == 4 else all(v >= 0.99 for v in numbers)
    )


def _joined(lines, near=1.6, gap=8.0):
    """Pieces of one line as one."""
    made = []
    for a, b, at in sorted(lines, key=lambda x: (round(x[2] / near), x[0])):
        if made and abs(made[-1][2] - at) <= near and a <= made[-1][1] + gap:
            made[-1][1] = max(made[-1][1], b)
        else:
            made.append([a, b, at])
    return sorted(((a, b, at) for a, b, at in made), key=lambda x: x[2])

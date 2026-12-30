"""The figures of a bar chart as a small table. Runs in the closed box only.

Below the bars stand the years, and beside or above each bar stands its figure. A chart is read
only when each year has exactly one figure. With two there is no telling which bar is which.
"""

import re

import grid_inside as grid
from letters_inside import rows

HIGH = 190
"""Points between the years and the title of a chart, at most."""
_YEAR = re.compile(
    r"^(?:(?:FY|CY)\s?['’]?\d{2,4}(?:\s?[-–]\s?\d{2,4})?|(?:19|20)\d\d(?:\s?[-–]\s?\d{2,4})?"
    r"|Q[1-4]\s?(?:FY)?\s?['’]?\d{2,4})$"
)

_UNITS = re.compile(
    r"\b(?:in|usd|inr|rs|mn|cr|crores?|lakhs?|lacs?|millions?|billions?|thousands?|nos|mt|kt|tpa)\b",
    re.I,
)


def find(words, beside):
    """The charts as tables, and the words that are not in them."""
    figures = [w for w in [*words, *beside] if _figure(w)]
    made, used = [], set()
    if len(figures) < 3:
        return made, words
    lines = rows(words)
    for line in lines:
        for years in _years(line):
            if (chart := _chart(years, lines, figures)) is not None:
                table, held = chart
                made.append(table)
                used |= held | {id(w) for year in years for w in year[1]}
    return made, [w for w in words if id(w) not in used]


def _figure(word):
    text = word.text.strip("*#^")
    return bool(grid.is_figure(text) and not _YEAR.match(text) and re.search(r"\d", text))


def _years(line):
    """Runs of at least three years with the same room between them."""
    texts = []
    for w in line:
        if texts and w.x0 - texts[-1][1][-1].x1 < 0.45 * w.size:
            texts[-1][0] += f" {w.text}"
            texts[-1][1].append(w)
        else:
            texts.append([w.text, [w]])
    run = []
    for one in [*texts, ["", []]]:
        if _YEAR.match(one[0]) and (not run or _goes_on(run, one)):
            run.append(one)
            continue
        if len(run) >= 3:
            yield run
        run = [one] if _YEAR.match(one[0]) else []


def _goes_on(run, one):
    if any(one[0] == text for text, _ in run):
        return False
    if len(run) == 1:
        return _middle(one[1]) - _middle(run[0][1]) > 1.2 * one[1][0].size
    step = _middle(run[1][1]) - _middle(run[0][1])
    return abs(_middle(one[1]) - _middle(run[-1][1]) - step) < 0.25 * step


def _middle(words):
    return (words[0].x0 + words[-1].x1) / 2


def _chart(years, lines, figures):
    foot = min(w.top for _, held in years for w in held)
    step = _middle(years[1][1]) - _middle(years[0][1])
    left, right = _middle(years[0][1]) - step / 2, _middle(years[-1][1]) + step / 2
    over = [
        held for line in lines
        if (held := [w for w in line if left - step / 2 <= (w.x0 + w.x1) / 2 <= right])
        and held[0].bottom <= foot and foot - held[0].bottom < HIGH
        and any(re.search(r"[A-Za-z%₹]", w.text) and not _figure(w) for w in held)
    ]  # fmt: skip
    if not over:
        return None
    top = max(held[0].bottom for held in over)
    found = []
    for _, held in years:
        near = [f for f in figures if top - 1 <= f.top and f.bottom <= foot + 1
                and abs((f.x0 + f.x1) / 2 - _middle(held)) < step / 2]  # fmt: skip
        if len(near) != 1:
            return None
        found.append(near[0])
    if len({id(f) for f in found}) < len(years):
        return None
    title = _title(over)
    cells = [["", *(text for text, _ in years)], [title, *(f.text for f in found)]]
    words = [*found, *(w for _, held in years for w in held)]
    table = grid.Grid(
        min(w.x0 for w in words), max(w.x1 for w in words),
        min(w.top for w in words), max(w.bottom for w in words), cells,
    )  # fmt: skip
    return table, {id(f) for f in found}


def _title(over):
    """The nearest line above that is more than the unit."""
    for held in reversed(over):
        text = " ".join(w.text for w in held)
        if re.search(r"[A-Za-z]{2}", _UNITS.sub("", text)):
            return text if len(held) <= 10 else "Chart"
    return "Chart"

"""Measures a picture of a price chart. Runs in the closed box only: the picture may be hostile.

`prepare` cuts out both edges, where a price axis stands, large and in black on white.
`measure` takes the words found there with their places, turns heights into prices, and finds the
candles or the line by shape and colour. What it is not sure of it leaves out and says so.
"""

import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

IN = Path("../in")
MOST_PIXELS = 25_000_000
LEAST = (240, 160)
EDGE = 0.13
ZOOM = 4
LEAST_MARKS = 4
LEAST_CANDLES = 10
MOST_EMPTY = 0.04
_NUMBER = re.compile(r"^[₹$€£]?(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d+)?$")


class Problem(Exception):
    """A code that the program outside turns into words."""


def opened():
    Image.MAX_IMAGE_PIXELS = MOST_PIXELS
    try:
        picture = Image.open(IN / "picture", formats=("PNG", "JPEG", "TIFF"))
        if picture.width * picture.height > MOST_PIXELS:
            raise Problem("too_large")
        if picture.width < LEAST[0] or picture.height < LEAST[1]:
            raise Problem("too_small")
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            picture = picture.convert("RGBA")
            paper = Image.new("RGBA", picture.size, "white")
            picture = Image.alpha_composite(paper, picture)
        return np.asarray(picture.convert("RGB")).astype(np.int16)
    except Problem:
        raise
    except Image.DecompressionBombError:
        raise Problem("too_large") from None
    except Exception:
        raise Problem("broken") from None


def paper_of(pixels):
    """The commonest colour."""
    packed = (pixels[..., 0] // 4 << 12) + (pixels[..., 1] // 4 << 6) + pixels[..., 2] // 4
    values, counts = np.unique(packed, return_counts=True)
    best = packed == values[counts.argmax()]
    return np.median(pixels[best], axis=0)


def distance(pixels, colour):
    return np.abs(pixels - colour).max(axis=2)


# The price axis


def edges(width):
    each = max(int(width * EDGE), 60)
    return {"left": (0, each), "right": (width - each, width)}


def prepare():
    pixels = opened()
    paper = paper_of(pixels)
    grey = np.ptp(pixels, axis=2) <= 40
    for side, (start, end) in edges(pixels.shape[1]).items():
        ink = distance(pixels, paper) * grey
        strip = ink[:, start:end].astype(float)
        dark = np.percentile(strip[strip > 30], 90) if (strip > 30).any() else 255
        shown = 255 - np.clip(strip / dark, 0, 1) * 255
        made = Image.fromarray(shown.astype(np.uint8))
        made = made.resize((made.width * ZOOM, made.height * ZOOM), Image.Resampling.LANCZOS)
        made.save(f"{side}.png", dpi=(300, 300))


def number(text):
    """The price in a word, or None. 1.450,00 and 14,50 are refused, not guessed."""
    if not (m := _NUMBER.match(text.strip("|'` "))):
        return None
    whole = m[1]
    if len(m[2] or "") == 4 and len(whole) < 4:  # 1.250 may be 1,250.
        return None
    first, *between, last = whole.split(",") if "," in whole else (whole, "000")
    west = all(len(part) == 3 for part in between)
    india = len(first) < 3 and all(len(part) == 2 for part in between)
    if len(last) != 3 or not (west or india):
        return None
    return float(whole.replace(",", "") + (m[2] or ""))


def marks(side):
    """Prices at the edge with their height in the picture."""
    found = []
    path = IN / f"{side}.tsv"
    if not path.exists():
        return found
    for line in path.read_text("utf-8", "replace").splitlines()[1:]:
        cells = line.split("\t")
        if len(cells) < 12 or not cells[11].strip():
            continue
        left, top, wide, high = (int(c) / ZOOM for c in cells[6:10])
        value = number(cells[11])
        if value:
            found.append((top + high / 2, value, left, left + wide, high))
    return found


def fit(found, height):
    """The straight line, plain or logarithmic, that most marks lie on. A misread mark falls out."""
    best = None
    for kind in ("plain", "log"):
        y = np.array([f[0] for f in found])
        v = np.array([f[1] for f in found])
        v = np.log(v) if kind == "log" else v
        for i in range(len(found)):
            for j in range(i + 1, len(found)):
                if abs(y[i] - y[j]) < height * 0.05 or v[i] == v[j]:
                    continue
                slope = (v[j] - v[i]) / (y[j] - y[i])
                if slope >= 0:
                    continue
                off = np.abs(y - (y[i] + (v - v[i]) / slope))
                on = off < max(1.6, height * 0.0025)
                score = (int(on.sum()), -float(off[on].sum()))
                if best is None or score > (best[0][0] + (kind == "log"), best[0][1]):
                    best = (score, kind, on)
    if best is None or best[0][0] < LEAST_MARKS:
        return None
    _, kind, on = best
    y = np.array([f[0] for f in found])[on]
    v = np.array([f[1] for f in found])[on]
    kept = [f for f, o in zip(found, on, strict=True) if o]
    slope, start = np.polyfit(y, np.log(v) if kind == "log" else v, 1)
    return {
        "kind": kind, "slope": float(slope), "start": float(start), "marks": int(on.sum()),
        "seen": len(found),
        "x": (float(np.median([f[2] for f in kept])), float(np.median([f[3] for f in kept]))),
    }  # fmt: skip


def price(axis, y):
    value = axis["slope"] * y + axis["start"]
    return float(np.exp(value) if axis["kind"] == "log" else value)


# Candles and lines


def inks(field, paper):
    """The main colours, each with its strength in every dot: 0 is paper, 1 the full colour. Once
    for the dots that fit this colour best, once for all that nearly fit it, for the thin lines.

    A thin line that was drawn between two dots, or a picture that was made smaller, has pale dots.
    They keep the direction of their colour, seen from the paper, and so are not lost.
    """
    away = field - paper
    size = np.sqrt((away**2).sum(axis=2))
    seen = size > 24
    packed = (field[..., 0] // 16 << 8) + (field[..., 1] // 16 << 4) + field[..., 2] // 16
    values, counts = np.unique(packed[seen], return_counts=True)
    # Grey or black is always one of them: letters, and candles that are only an outline.
    neutral = np.ones(3) * (-1 if paper.mean() > 127 else 1) / np.sqrt(3)
    held = [[neutral, 0.0]]  # [direction, length of the full colour]
    for i in counts.argsort()[::-1][:80]:
        if counts[i] < max(40, field.shape[1] * 0.08):  # A line has a dot or two in each column.
            break
        colour = np.median(field[seen & (packed == values[i])], axis=0) - paper
        length = float(np.sqrt((colour**2).sum()))
        near = [h for h in held if colour @ h[0] / length > (0.985 if h is held[0] else 0.955)]
        if near:
            near[0][1] = max(near[0][1], length)
        elif len(held) < 8 and length > 45:
            held.append([colour / length, length])
    held[0][1] = held[0][1] or float(np.sqrt(3) * 255)
    along = np.stack([away @ h[0] for h in held])
    alike = along / np.maximum(size, 1)
    best = alike.argmax(axis=0)
    made = []
    for n, h in enumerate(held):
        strength = np.where(seen, np.clip(along[n] / h[1], 0, 1), 0).astype(np.float32)
        made.append((np.where((best == n) & (alike[n] > 0.8), strength, 0),
                     np.where(alike[n] > 0.93, strength, 0)))  # fmt: skip
    return made


def shapes(mask):
    """Connected pieces as (left, top, right, bottom)."""
    named, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    return [(s[1].start, s[0].start, s[1].stop - 1, s[0].stop - 1)
            for s in ndimage.find_objects(named)]  # fmt: skip


def single_candles(ink, any_ink):
    """Pieces of the commonest width, that width, and which part of all pieces they are."""
    solid = ink >= 0.5
    # An average that runs over a candle cuts it in two. The cut is closed where something is drawn.
    joined = solid | (ndimage.binary_closing(solid, np.ones((9, 1))) & any_ink)
    pieces = [p for p in shapes(joined) if p[3] - p[1] >= 1 and p[2] > p[0]]
    if len(pieces) < 4:
        return [], 0, 0.0
    widths = np.array([p[2] - p[0] + 1 for p in pieces])
    values = np.unique(widths)
    usual = int(values[np.argmax([(np.abs(widths - v) <= 1).sum() for v in values])])
    fits = [p for p, w in zip(pieces, widths, strict=True) if abs(w - usual) <= 1]
    foot, times = np.unique([p[3] for p in fits], return_counts=True)
    if times.max() >= max(5, 0.25 * len(fits)):  # The bars of the volume stand on one line.
        fits = [p for p in fits if abs(p[3] - foot[times.argmax()]) > 1]
    return fits, usual, len(fits) / len(pieces)


def steps_of(centres, usual):
    """The distance between candles and where the first one stands. It is seldom a whole number of
    dots. The right distance is the largest that puts nearly all of them in step."""
    x = np.sort(np.array(centres))
    apart = np.diff(x)
    apart = apart[apart > max(usual * 0.8, 1.5)]
    if len(apart) < 5:
        return None
    least, most = max((usual - 1) * 0.95, 2.0), float(np.median(apart)) * 2.2
    if most <= least:
        return None
    tried = np.geomspace(least, most, 9000)
    turns = np.zeros(len(tried), dtype=complex)
    for part in np.array_split(x, max(len(x) // 50, 1)):
        turns += np.exp(2j * np.pi * part[:, None] / tried).sum(axis=0)
    size = np.abs(turns) / len(x)
    good = tried[size >= max(0.85 * size.max(), 0.6)]
    if not len(good):
        return None
    near = np.abs(tried / good[-1] - 1) < 0.02
    place = np.flatnonzero(near)[size[near].argmax()]
    pitch = float(tried[place])
    return pitch, float(np.angle(turns[place]) / (2 * np.pi) * pitch)


def candles_of(field, paper):
    """The candles from left to right with their place, how many places are empty, all inks, and
    the distance from candle to candle."""
    held = inks(field, paper)
    any_ink = distance(field, paper) > 45
    found = [(n, *single_candles(ink, any_ink)) for n, (ink, _) in enumerate(held)]
    found = [f for f in found if len(f[1]) >= 4]
    if not found:
        return [], 0, held, 0.0
    # The candles hold more ink than the letters do.
    first = max(found, key=lambda f: float(held[f[0]][0].sum()) * f[3])
    alike = [f for f in found if f[3] >= 0.4 and abs(f[2] - first[2]) <= 1]
    usual = first[2]
    steps = steps_of([(p[0] + p[2]) / 2 for f in alike for p in f[1]], usual)
    if steps is None:
        return [], 0, held, 0.0
    pitch, start = steps
    count = int((field.shape[1] - start) / pitch) + 1
    cells = {}
    for n, *_ in alike:
        ink, nearly = held[n]
        lines = rows_of_lines(nearly, pitch, start, usual)
        for k in range(count):
            for c in in_cell(ink, nearly, any_ink, lines, start + k * pitch, pitch, usual):
                cells.setdefault(k, []).append(c | {"colour": n})
    row, empty = in_a_row(cells, field.shape[0])
    return row, empty, held, pitch


def rows_of_lines(ink, pitch, start, usual):
    """Rows in which something runs through the gaps between the candles, as the line of the last
    price does. There a candle cannot be told from the line."""
    x = np.arange(ink.shape[1])
    off = np.abs((x - start + pitch / 2) % pitch - pitch / 2)
    gaps = off > usual / 2 + 0.8
    if gaps.sum() < ink.shape[1] * 0.05:
        return np.zeros(ink.shape[0], dtype=bool)
    return (ink[:, gaps] >= 0.3).mean(axis=1) >= 0.3


def in_cell(ink, nearly, any_ink, lines, centre, pitch, usual):
    """What could be a candle in the columns of one place."""
    left = max(int(np.ceil(centre - pitch / 2)), 0)
    right = min(int(np.ceil(centre + pitch / 2)), ink.shape[1])
    if right - left < 2:
        return []
    solid, part = ink[:, left:right] >= 0.5, nearly[:, left:right]
    columns = np.arange(right - left)
    first = np.where(solid.any(axis=1), solid.argmax(axis=1), 0)
    last = np.where(solid.any(axis=1), columns[-1] - solid[:, ::-1].argmax(axis=1), -1)
    body = (last - first + 1 >= max(usual * 0.7, 2)) & ~lines
    # It reaches to both sides. A wick with the edge of a neighbour does not.
    body &= (left + first <= centre - usual * 0.2) & (left + last >= centre + usual * 0.2)
    body |= flat(part, usual) & ~lines
    # A wick stands in the middle. At the side it is the neighbour that reaches over.
    inside = np.abs(np.arange(left, right) - centre) <= max(usual * 0.25, 1.01)
    wick = (part[:, inside].sum(axis=1) >= 0.45) & (
        (part >= 0.2).sum(axis=1) <= max(usual * 0.6, 3)
    )
    drawn = (body | wick) & ~lines
    if not body.any():
        return []
    # Through what covers it: an average, or the line of the last price. Not through paper.
    middle = any_ink[:, left:right].any(axis=1) | lines
    closed = drawn | (ndimage.binary_closing(drawn, np.ones(9)) & middle)
    named, many = ndimage.label(closed)
    made = []
    for n in range(1, many + 1):
        rows = np.flatnonzero(named == n)
        full = np.flatnonzero(body & (named == n))
        if not len(full):
            continue
        top, foot = int(full[0]), int(full[-1])
        # The middle third, because a border that lies between two dots colours both.
        a, b = int(first[full].min()), int(last[full].max())
        third = max((b - a + 1) * 0.3, 1)
        inner = part[top + 1 : foot, int(np.ceil(a + third)) : int(b - third) + 1]
        made.append({
            "x": centre, "top": int(rows[0]), "bottom": int(rows[-1]) + 1, "body_top": top,
            "body_bottom": foot + 1,
            "hollow": bool(inner.mean() < 0.5) if inner.size >= 3 else None,
        })  # fmt: skip
    return made


def flat(part, usual):
    """A body without height that lies between two rows of dots, so that both are pale."""
    pale = (part >= 0.2).sum(axis=1) >= max(usual * 0.7, 2)
    both = np.zeros(len(part), dtype=bool)
    pair = (part[:-1] + part[1:] >= 0.6).sum(axis=1) >= max(usual * 0.7, 2)
    for i in np.flatnonzero(pair):
        around = pale[max(i - 1, 0) : i + 3]
        if around.sum() <= 2:
            both[i + int(part[i + 1].sum() > part[i].sum())] = True
    return both


def in_a_row(cells, height):
    """One candle for each place, and how many places in between are empty."""
    feet = np.array([c["bottom"] for held in cells.values() for c in held])
    if not len(feet):
        return [], 0
    foot, times = np.unique(feet, return_counts=True)
    if times.max() >= max(5, 0.25 * len(cells)):  # The bars of the volume again.
        base = foot[times.argmax()]
        cells = {k: [c for c in held if abs(c["bottom"] - base) > 1] for k, held in cells.items()}
    cells = {k: held for k, held in cells.items() if held}
    # The dotted line of the last price leaves a dash of one height in many places.
    rows = [c["top"] for held in cells.values() for c in held if c["bottom"] - c["top"] <= 2]
    line = {y for y in rows if sum(abs(y - other) <= 1 for other in rows) >= 4}
    cells = {k: [c for c in held if c["bottom"] - c["top"] > 2 or c["top"] not in line]
             for k, held in cells.items()}  # fmt: skip
    cells = {k: held for k, held in cells.items() if held}
    # Any other flat dash can be a candle without a move, or a piece of some other line.
    dash = {k for k, held in cells.items() if all(c["bottom"] - c["top"] <= 2 for c in held)}
    cells = {k: [c for c in held if k in dash or c["bottom"] - c["top"] > 2]
             for k, held in cells.items()}  # fmt: skip
    known = {k: (v[0]["top"] + v[0]["bottom"]) / 2
             for k, v in cells.items() if len(v) == 1 and k not in dash}  # fmt: skip
    steps = np.abs(np.diff([known[k] for k in sorted(known)]))
    far = max(25 * float(np.median(steps)), 0.2 * height) if len(steps) else np.inf
    chosen = {k: cells[k][0] for k in known}
    open_ = sorted(set(cells) - set(chosen))
    while open_:  # From the certain ones outward: what is nearest to its neighbours.
        k = min(open_, key=lambda k: min((abs(j - k) for j in known), default=0))
        open_.remove(k)
        near = [known[j] for j in sorted(known, key=lambda j: abs(j - k))[:3]]
        middle = float(np.median(near)) if near else 0
        chosen[k] = min(cells[k], key=lambda c: abs((c["top"] + c["bottom"]) / 2 - middle))
        known[k] = (chosen[k]["top"] + chosen[k]["bottom"]) / 2
    for k in list(chosen):  # A letter of a title stands far from all candles around it.
        near = [known[j] for j in sorted(known, key=lambda j: abs(j - k))[1:8]]
        away = abs(known[k] - float(np.median(near))) if near else 0
        if away > (far / 4 if k in dash else far):
            del chosen[k]
    if len(chosen) < LEAST_CANDLES:
        return [], 0
    places = sorted(chosen)
    empty = places[-1] - places[0] + 1 - len(places)
    if empty > max(1, len(places) * MOST_EMPTY):
        return [], empty
    return [chosen[k] | {"place": k - places[0]} for k in places], empty


def way(candles):
    """For each candle whether it rose, and how sure that is.

    An empty body rose where empty and full bodies are used. Else a colour decides: a share opens
    near its last close, so with the right colour for a rise the steps between candles are small.
    """
    known = [c["hollow"] for c in candles if c["hollow"] is not None]
    empty = bool(known) and 0.1 < sum(known) / len(known) < 0.95
    names = sorted({c["colour"] for c in candles})
    up = [c["hollow"] if empty else None for c in candles]
    if not empty and len(names) >= 2:
        steps = {n: jump(candles, [c["colour"] == n for c in candles]) for n in names}
        best = min(steps, key=steps.get)
        sure = min(v for n, v in steps.items() if n != best) / max(steps[best], 0.5)
        return [c["colour"] == best for c in candles], float(sure)
    if not empty:
        return None, 0.0
    for i, c in enumerate(candles):  # Bodies too flat to see inside: what fits the one before.
        if up[i] is None:
            last = candles[i - 1] if i else None
            close = None if last is None else last["body_top" if up[i - 1] else "body_bottom"]
            up[i] = close is None or abs(c["body_bottom"] - close) <= abs(c["body_top"] - close)
    right, wrong = jump(candles, up), jump(candles, [not u for u in up])
    return up, float(wrong / max(right, 0.5))


def jump(candles, up):
    close = [c["body_top"] if u else c["body_bottom"] for c, u in zip(candles, up, strict=True)]
    opened = [c["body_bottom"] if u else c["body_top"] for c, u in zip(candles, up, strict=True)]
    return float(np.mean(np.abs(np.array(opened[1:]) - np.array(close[:-1]))))


def measure():
    pixels = opened()
    paper = paper_of(pixels)
    height, width = pixels.shape[:2]
    axes = {side: fit(marks(side), height) for side in ("left", "right")}
    side = max(axes, key=lambda s: axes[s]["marks"] if axes[s] else 0)
    axis = axes[side]
    if axis is None:
        raise Problem("no_axis")
    start = edges(width)[side][0]
    if side == "right":
        field = pixels[:, : int(start + axis["x"][0]) - 2]
    else:
        field = pixels[:, int(axis["x"][1]) + 2 :]
    row, empty, held, pitch = candles_of(field, paper)
    middle = price(axis, height / 2)
    out = {
        "marks": axis["marks"], "seen": axis["seen"], "scale": axis["kind"],
        "dot": abs(price(axis, height / 2 + 1) - middle) / middle * 100,
    }  # fmt: skip
    if len(row) >= LEAST_CANDLES and row[-1]["x"] - row[0]["x"] > field.shape[1] * 0.3:
        out |= as_candles(row, axis) | {"empty": empty, "apart": pitch}
    else:
        try:
            line = the_line([ink >= 0.5 for ink, _ in held])
        except Problem as problem:
            raise Problem("not_apart" if empty else str(problem)) from None
        out |= as_line(line, axis) | {"empty": 0, "apart": 1.0}
    Path("result.json").write_text(json.dumps(out), "utf-8")


def as_candles(found, axis):
    up, sure = way(found)
    rows = []
    for i, c in enumerate(found):
        top, foot = price(axis, c["body_top"]), price(axis, c["body_bottom"])
        rows.append({
            "place": c["place"], "high": price(axis, c["top"]), "low": price(axis, c["bottom"]),
            "open": None if up is None else foot if up[i] else top,
            "close": None if up is None else top if up[i] else foot,
        })  # fmt: skip
    return {"kind": "candles", "rows": rows, "sure": sure}


def the_line(masks):
    """The one line of the picture. An average beside it looks the same, so then nothing is read.

    The same goes for anything else drawn around the line: candles too close to be told apart, with
    an average through them, must not come out as the average.
    """
    lines = sorted(filter(None, map(line_in, masks)), key=lambda x: -x["dots"])
    if not lines:
        raise Problem("no_candles")
    first = lines[0]
    if any(apart(first, other) for other in lines[1:]):
        raise Problem("many_lines")
    others = np.any(masks, axis=0) & ~ndimage.binary_dilation(first["mask"], iterations=3)
    # Not the lines behind the chart. They are thin; candles packed together are not.
    full = others.mean(axis=1) > 0.3
    others[full & ~ndimage.binary_opening(full, np.ones(4))] = False
    high = others.shape[0]
    y = np.arange(high)[:, None]
    middle = np.full(others.shape[1], -high, dtype=float)
    middle[first["x"]] = (first["top"] + first["foot"]) / 2
    if (others & (np.abs(y - middle) < high * 0.08)).any(axis=0).mean() > 0.25:
        raise Problem("many_lines")
    return first


def heights(mask):
    """For each column the first dot, the one after the last, and how many there are."""
    return mask.argmax(axis=0), mask.shape[0] - mask[::-1].argmax(axis=0), mask.sum(axis=0)


def apart(one, other):
    """Two lines, and not the pale edge of the same one."""
    x = np.intersect1d(one["x"], other["x"])
    middles = [(line["top"] + line["foot"])[np.searchsorted(line["x"], x)] / 2
               for line in (one, other)]  # fmt: skip
    return len(x) == 0 or np.median(np.abs(middles[0] - middles[1])) > 3


def line_in(mask):
    """One height for each column, when the dots are one thin line across the picture. Another line
    may cut it."""
    named, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    long = [
        n
        for n, s in enumerate(ndimage.find_objects(named), 1)
        if s[1].stop - s[1].start >= mask.shape[1] * 0.03
    ]  # Not the letters of a title.
    mask = np.isin(named, long)
    x = np.flatnonzero(mask.any(axis=0))
    if len(x) < mask.shape[1] * 0.5:
        return None
    first, last, count = heights(mask[:, x])
    thin = np.median(count) <= mask.shape[0] * 0.03
    whole = np.median(last - first) <= 1.5 * np.median(count) + 2  # Else the lines behind a chart.
    if not thin or not whole or last.max() - first.min() < mask.shape[0] * 0.03:
        return None
    return {"x": x, "top": first, "foot": last, "thick": float(np.percentile(count, 10)),
            "dots": int(mask.sum()), "mask": mask}  # fmt: skip


def as_line(line, axis):
    """The line has a thickness, so its highest price lies half of that below its upper edge."""
    rows = []
    for x, t, f in zip(line["x"], line["top"], line["foot"], strict=True):
        middle, half = (t + f) / 2, min(line["thick"], f - t) / 2
        rows.append({"place": int(x - line["x"][0]), "high": price(axis, t + half),
                     "low": price(axis, f - half), "open": None,
                     "close": price(axis, middle)})  # fmt: skip
    return {"kind": "line", "rows": rows, "sure": 1.0}


if __name__ == "__main__":
    try:
        {"prepare": prepare, "measure": measure}[sys.argv[1]]()
    except Problem as problem:
        Path("result.json").write_text(json.dumps({"problem": str(problem)}), "utf-8")

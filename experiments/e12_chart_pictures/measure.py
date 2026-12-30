"""How often is a chart read rightly from its picture? No network, no model.

    PYTHONPATH=src:. python experiments/e12_chart_pictures/measure.py <folder of saved prices> \
        <seed> <pictures> [part of] [parts]

Draws real saved prices of Nifty 50 members in random styles, lengths, sizes and picture formats,
reads each drawing as Finbuzz does and holds every value against the price that was drawn. Prints
numbers only, never a price. The rules of the reader were made on other drawings of made-up prices
(tests/app/drawn_charts.py, all styles, 90 and 110 candles).
"""

from __future__ import annotations

import io
import json
import random
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

from PIL import Image

from finbuzz.files import pictures
from tests.app.drawn_charts import STYLES, draw

sys.path.insert(0, str(Path(__file__).parents[1] / "e11_originals"))
from compare import saved  # noqa: E402


def picture(by: random.Random, rows: list, name: str) -> tuple[bytes, dict]:
    """A drawing as a person would have it: another size, another sharpness, perhaps a JPEG."""
    base = STYLES[name]
    wide = by.choice((900, 1100, 1280, 1600, 1920))
    style = replace(base, size=(wide, int(wide * by.uniform(0.45, 0.7))),
                    letters=max(9, round(wide / 1280 * by.choice((10, 11, 13)))),
                    digits=by.choice((0, 1, 2)), title="A share, prices as of a day")
    made = draw(rows, style)
    how = {"wide": wide, "scaled": 1.0, "jpeg": 0}
    kind = by.choice(("png", "png", "jpeg", "scaled", "scaled jpeg"))
    if kind == "png":
        return made, how
    held = Image.open(io.BytesIO(made)).convert("RGB")
    if "scaled" in kind:  # A window on a sharp screen, saved smaller or larger.
        how["scaled"] = round(by.choice((0.7, 0.85, 1.25, 1.5)), 2)
        held = held.resize([round(n * how["scaled"]) for n in held.size], Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if "jpeg" in kind:
        how["jpeg"] = by.choice((70, 85, 95))
        held.save(out, "JPEG", quality=how["jpeg"])
    else:
        held.save(out, "PNG")
    return out.getvalue(), how


def one(by: random.Random, prices: dict[str, list]) -> dict:
    name = by.choice(sorted(STYLES))
    symbol = by.choice(sorted(prices))
    n = by.choice((30, 60, 90, 130, 180, 250))
    held = prices[symbol]
    end = by.randrange(n, len(held) + 1)
    rows = held[end - n : end]
    content, how = picture(by, rows, name)
    about = {"style": name, "candles": n, **how}
    start = time.perf_counter()
    try:
        found = pictures.read(content)
    except pictures.Unreadable as error:
        return about | {"refused": str(error)[:60], "seconds": time.perf_counter() - start}
    about["seconds"] = time.perf_counter() - start
    line = bool(STYLES[name].line)
    if line != (found.kind == "line"):
        return about | {"wrong_kind": found.kind}
    if line:
        dots = [round(i * (len(found.rows) - 1) / (n - 1)) for i in range(n)]
        pairs = []
        for d, r in zip(dots, rows, strict=True):  # How far the line passes by, as in Finbuzz.
            near = found.rows[max(d - 1, 0) : d + 2]
            low, high = min(n.low for n in near), max(n.high for n in near)
            pairs.append((min(max(r[3], low), high), r[3]))
        high = max(r.high for r in found.rows) / max(r[3] for r in rows)
        low = min(r.low for r in found.rows) / min(r[3] for r in rows)
    else:
        places = found.rows[-1].place + 1
        about |= {"empty": found.empty, "found": places, "sure": round(found.sure, 1)}
        if places != n:
            return about | {"wrong_count": places}
        pairs = []
        for r in found.rows:
            o, h, x, c, _ = rows[r.place]
            pairs += [(r.high, h), (r.low, x)]
            pairs += [(r.open, o), (r.close, c)] if r.close is not None else []
        high = max(r.high for r in found.rows) / max(r[1] for r in rows)
        low = min(r.low for r in found.rows) / min(r[2] for r in rows)
    off = [abs(a / b - 1) * 100 for a, b in pairs]
    last = found.rows[-1].close
    return about | {
        "values": len(off), "away": sum(o > 0.5 for o in off), "middle": statistics.median(off),
        "largest": max(off), "no_close": last is None, "dot": found.dot,
        "highest": abs(high - 1) * 100, "lowest": abs(low - 1) * 100,
        "last": None if last is None else abs(last / rows[-1][3] - 1) * 100,
    }


def main(folder: str, seed: str, many: str, part: str = "0", parts: str = "1") -> None:
    prices = {name: [r[1:] for r in rows] for name, rows in saved(Path(folder))[0].items()}
    out = []
    for i in range(int(many)):
        if i % int(parts) != int(part):
            continue
        out.append(one(random.Random(f"{seed}:{i}"), prices) | {"picture": i})
        print(json.dumps(out[-1]), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])

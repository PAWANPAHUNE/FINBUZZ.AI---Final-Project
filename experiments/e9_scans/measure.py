"""How well are scanned filings read: once, twice with a check of each figure, and by Apple?

Usage: python experiments/e9_scans/measure.py FOLDER [APPLE.json]
FOLDER comes from scans.py, APPLE.json from apple.py (run in an environment with `ocrmac`).
Counted is what matters for a filing: each figure, whole and right, and each row of a table that
still holds its name and both its figures in order. A wrong figure is worse than a missing one.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from finbuzz.files import reader

FIGURE = re.compile(r"\(?\d[\d,]*(?:\.\d+)?\)?%?")


def figures(text: str) -> Counter:
    return Counter(f.strip("()%").rstrip(",") for f in FIGURE.findall(text) if len(f) > 1)


def lines_of(boxes: list) -> str:
    """Boxes of text as lines. A box has its lower left corner, width and height in parts of 1."""
    rows: list[list] = []
    for text, _, (x, y, w, h) in sorted(boxes, key=lambda b: -b[2][1]):
        middle = y + h / 2
        if rows and abs(rows[-1][0] - middle) < 0.6 * h:
            rows[-1][1].append((x, text))
        else:
            rows.append([middle, [(x, text)]])
    return "\n".join(" ".join(t for _, t in sorted(cells)) for _, cells in rows)


def judged(text: str, truth: dict) -> dict:
    wanted = figures("\n".join([*truth["words"], *(" ".join(r) for r in truth["rows"])]))
    got = figures(text)
    lines = [" ".join(line.split()) for line in text.split("\n")]
    whole = sum(any(" ".join(row) in line for line in lines) for row in truth["rows"][1:])
    minus = [r for r in truth["rows"][1:] if r[1].startswith("(")]
    lost = sum(not any(all(c in line for c in r[1:]) for line in lines) for r in minus)
    return {
        "figures": wanted.total(), "right": (wanted & got).total(),
        "wrong": (got - wanted).total(), "rows": len(truth["rows"]) - 1, "whole": whole,
        "minus": len(minus), "minus_lost": lost, "odd": sorted((got - wanted).elements())[:6],
    }  # fmt: skip


def main(folder: Path, apple: Path | None) -> None:
    truth = json.loads((folder / "truth.json").read_text())
    theirs = json.loads(apple.read_text()) if apple else {}

    def both(name: str) -> dict[str, str]:
        picture = (folder / name).read_bytes()
        return {"once": reader._read_with("eng", picture), "twice": reader.read(picture).page_text(1)}

    with ThreadPoolExecutor(2) as pool:
        read = dict(zip(truth, pool.map(both, truth), strict=True))
    for name, found in theirs.items():
        read[name]["apple"] = lines_of(found["found"])
    made = {
        name: {"fault": truth[name]["fault"], **{w: judged(t, truth[name]) for w, t in ways.items()}}
        for name, ways in read.items()
    }
    for who in ("once", "twice", "apple"):
        for bad in (False, True):
            rows = [m[who] for m in made.values() if who in m and (m["fault"] == "all") == bad]
            if rows:
                total = {k: sum(r[k] for r in rows) for k in ("figures", "right", "wrong", "rows",
                         "whole", "minus", "minus_lost")}  # fmt: skip
                print(who, "all faults" if bad else "one fault or none", len(rows), "pages", total)
    (folder / "results.json").write_text(json.dumps(made, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)

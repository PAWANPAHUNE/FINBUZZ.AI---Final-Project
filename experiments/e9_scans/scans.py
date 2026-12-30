"""Twenty made-up scanned pages of filings, with the text that stands on each.

Usage: python experiments/e9_scans/scans.py FOLDER [SEED]
Every company and figure is made up. The faults are those of an office scanner: a page put in at a
slant, blur, grain, grey paper, a coarse copy and strong compression.
"""

from __future__ import annotations

import io
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = "/System/Library/Fonts/Supplemental"
FACES = ("Arial Unicode.ttf", "Times New Roman.ttf", "Arial.ttf", "Georgia.ttf", "Verdana.ttf")
SIGNS = ("Supplemental/Arial Unicode.ttf", "HelveticaNeue.ttc", "Supplemental/Georgia.ttf",
         "Kohinoor.ttc", "NewYork.ttf")  # fmt: skip
"""Where the rupee sign of a page comes from."""
WIDE, HIGH = 1240, 1754
"""A page of A4 at 150 dots to the inch."""
NAMES = ("Sahyadri Cements", "Kaveri Bank", "Malabar Foods", "Nilgiri Software", "Ganga Pharma",
         "Aravali Motors", "Konkan Shipyards", "Deccan Logistics", "Vindhya Power",
         "Coromandel Pipes")  # fmt: skip
LINES = ("Revenue from operations", "Other income", "Cost of materials consumed",
         "Employee benefits expense", "Finance costs", "Depreciation and amortisation",
         "Profit before tax", "Tax expense", "Profit for the year", "Trade receivables")  # fmt: skip


def rupees(number: int) -> str:
    """12,34,567 as in India."""
    text = str(number)
    head, tail = text[:-3], text[-3:]
    while head:
        tail, head = f"{head[-2:]},{tail}", head[:-2]
    return tail


def page(rng: random.Random, n: int) -> dict:
    name = NAMES[n % len(NAMES)]
    a, b = rng.randint(1_000, 99_999), rng.randint(1_000, 99_999)
    words = [
        f"{name} Limited",
        f"Annual report 2024-25, page {rng.randint(20, 280)}",
        f"Revenue for the year was ₹{rupees(a)} crore against ₹{rupees(b)} crore last year.",
        f"The operating margin was {rng.randint(8, 30)}.{rng.randint(1, 9)}% of revenue. The board "
        f"proposes",
        f"a final dividend of ₹{rng.randint(1, 40)}.{rng.randint(10, 99)} for each share of face "
        f"value ₹{rng.choice((1, 2, 5, 10))}.",
        f"The promoters hold {rng.randint(26, 74)}.{rng.randint(10, 99)}% of the shares and have "
        f"pledged {rng.randint(1, 9)}.{rng.randint(1, 9)}%.",
    ]
    rows = [["Particulars", "31 March 2025", "31 March 2024"]]
    for line in rng.sample(LINES, 7):
        minus = rng.random() < 0.2
        cells = [f"{rupees(rng.randint(100, 9_99_999))}.{rng.randint(0, 99):02}" for _ in "ab"]
        rows.append([line, *(f"({c})" if minus else c for c in cells)])
    return {"words": words, "rows": rows}


def drawn(held: dict, face: str, sign_of: str, size: int) -> Image.Image:
    made = Image.new("L", (WIDE, HIGH), 255)
    pen = ImageDraw.Draw(made)
    font = ImageFont.truetype(f"{FONTS}/{face}", size)
    # These faces have no sign for the rupee, so a page sets it in another one, as real ones do.
    other = ImageFont.truetype(f"/System/Library/Fonts/{sign_of}", size)

    def write(x: float, y: float, text: str) -> None:
        for sign in text:
            used = other if sign == "₹" else font
            pen.text((x, y), sign, font=used, fill=20)
            x += pen.textlength(sign, font=used)

    y = 120
    for text in held["words"]:
        write(100, y, text)
        y += size * 1.9
    y += size
    for row in held["rows"]:
        for x, cell in zip((100, 640, 920), row, strict=True):
            write(x, y, cell)
        y += size * 1.8
    return made


def scanned(clean: Image.Image, rng: random.Random, fault: str) -> Image.Image:
    made = clean
    if fault in ("slant", "all"):
        turn = rng.choice((-1, 1)) * rng.uniform(0.6, 1.6)
        made = made.rotate(turn, resample=Image.BICUBIC, fillcolor=255)
    if fault in ("coarse", "all"):
        made = made.resize((WIDE * 2 // 3, HIGH * 2 // 3), Image.BILINEAR)
    if fault in ("blur", "all"):
        made = made.filter(ImageFilter.GaussianBlur(0.9))
    if fault in ("grey", "all"):
        made = made.point(lambda v: 70 + v * 150 // 255)
    if fault in ("grain", "all"):
        noise = Image.effect_noise(made.size, 28)
        made = Image.blend(made, noise, 0.18)
    held = io.BytesIO()
    made.convert("RGB").save(held, "JPEG", quality=45 if fault in ("packed", "all") else 85)
    return Image.open(held)


FIRST = 20261225
FAULTS = ("none", "slant", "coarse", "blur", "grey", "grain", "packed", "all", "all", "none")


def main(folder: Path, seed: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    rng, truth = random.Random(seed), {}
    for n in range(20):
        held, fault = page(rng, n), FAULTS[n % len(FAULTS)]
        size = rng.choice((21, 23, 25))
        # The first set, on which the rules were made, has one rupee sign. Later sets have five.
        sign_of = SIGNS[0] if seed == FIRST else SIGNS[(n // 2) % len(SIGNS)]
        made = scanned(drawn(held, FACES[n % len(FACES)], sign_of, size), rng, fault)
        made.save(folder / f"scan-{n:02}.png")
        truth[f"scan-{n:02}.png"] = {**held, "fault": fault, "face": FACES[n % len(FACES)]}
    (folder / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else FIRST)

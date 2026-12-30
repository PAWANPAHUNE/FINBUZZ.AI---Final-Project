"""Reads the candles or the line of a price chart from a picture, in the closed box.

Code does this, no model. A program reads the prices written at the edge; the rest is measured in
dots of the picture. What comes out are numbers only: no word of the picture gets through.
How often it is right: experiments/e12_chart_pictures/README.md.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from finbuzz import sandbox
from finbuzz.files import kinds, reader
from finbuzz.files.reader import Unreadable

_INSIDE = Path(__file__).with_name("picture_inside.py")
_LIMITS = sandbox.Limits(memory_mb=1500, output_mb=40)
_SIDES = ("left", "right")
_PROBLEMS = {
    "too_large": "the picture has more than 25 million dots. Save a smaller one",
    "too_small": "the picture is too small to measure. Save it larger",
    "broken": "the picture is damaged or not what its first bytes say",
    "no_axis": "no price scale was found at the left or right edge. At least four prices must "
    "stand there, one under the other. Cut the picture so that the scale is at its edge",
    "no_candles": "no candles and no line were found in the picture. Candles must stand apart; "
    "bars with ticks at their sides are not read",
    "not_apart": "too many candles in the picture could not be told apart. Show fewer days, or "
    "make the picture larger",
    "many_lines": "the picture has several lines, or other things close around the line, and "
    "which one is the price cannot be seen. Leave only the price in the chart",
}

CLEAR = 1.5
Price = Annotated[float, Field(gt=0, lt=1e9, allow_inf_nan=False)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Drawn(_Part):
    """One candle, or one dot of a line."""

    place: int = Field(ge=0, lt=20_000)
    """Counted from the first candle. A place without a candle could not be read."""
    open: Price | None
    high: Price
    low: Price
    close: Price | None


class Picture(_Part):
    kind: Literal["candles", "line"]
    rows: list[Drawn] = Field(min_length=10, max_length=20_000)
    empty: int = Field(ge=0)
    """Candles that must be there, by the distance between the others, but could not be read."""
    sure: float = Field(ge=0)
    """How much worse the other choice of rising and falling colour fits. 1 means no difference.
    Below `CLEAR` no open and close are given, because they could be the wrong way round."""
    apart: float = Field(gt=0)
    """Dots from one candle to the next."""
    marks: int
    seen: int
    scale: Literal["plain", "log"]
    dot: float = Field(gt=0)
    """What one dot of the picture is worth, in percent of the price in its middle."""

    @model_validator(mode="after")
    def _in_order(self) -> Picture:
        places = [r.place for r in self.rows]
        if places != sorted(set(places)) or any(r.high < r.low for r in self.rows):
            raise ValueError("not in order")
        return self


def read(content: bytes) -> Picture:
    if kinds.find(content) != "image":
        raise Unreadable("this file is not a picture. Save the chart as PNG or JPEG")
    if not reader.can_read_pictures():
        raise Unreadable("this Mac has no program to read text in pictures (tesseract)")
    ran = _measure("prepare", {"picture": content})
    edges = {side: ran[f"{side}.png"] for side in _SIDES if f"{side}.png" in ran}
    with ThreadPoolExecutor(2) as both:
        words = dict(zip(edges, both.map(reader.words_with_places, edges.values()), strict=True))
    made = _measure("measure", {"picture": content} | {f"{s}.tsv": w for s, w in words.items()})
    try:
        found = Picture.model_validate(json.loads(made["result.json"]))
    except (KeyError, ValueError, ValidationError) as error:
        raise Unreadable("the picture could not be measured") from error
    if found.kind == "line" or found.sure >= CLEAR:
        return found
    unclear = [r.model_copy(update={"open": None, "close": None}) for r in found.rows]
    return found.model_copy(update={"rows": unclear})


def _measure(what: str, files: dict[str, bytes]) -> dict[str, bytes]:
    ran = sandbox.run(
        "picture_inside.py", [what], {"picture_inside.py": _INSIDE.read_bytes(), **files},
        timeout=60, limits=_LIMITS,
    )  # fmt: skip
    if not ran.ok:  # What the program printed may hold text of the picture, so it is not shown.
        raise Unreadable("the picture could not be measured")
    problem = _problem(ran.files.get("result.json", b"{}"))
    if problem:
        raise Unreadable(_PROBLEMS.get(problem, "the picture could not be measured"))
    return ran.files


def _problem(result: bytes) -> str:
    try:
        found = json.loads(result)
    except ValueError:
        return "broken"
    return str(found.get("problem", "")) if isinstance(found, dict) else "broken"

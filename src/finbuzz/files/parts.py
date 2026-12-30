"""A long PDF is read in parts, some of them at the same time, each in its own closed box.

So no box needs more memory or time than for a short file, and the user sees how far it is.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor

PART = 40
BESIDE = 3
"""Boxes at the same time. This Mac has 8 GB of memory."""
MOST = 1_000
SCANNED = 200
"""Pages that are only a picture. Each takes about five seconds."""
PICTURES = 6
"""Pages in one box, because a page as a picture has some megabytes."""

Box = Callable[[Sequence[str]], tuple[dict, dict[str, bytes]]]
"""Runs one box with these arguments: what it found, and its pictures."""
Said = Callable[[str], None]


class Range(Exception):
    """The text is shown to the user."""


def wanted(pages: str) -> tuple[int, int]:
    """ "1-400", "12" or nothing for all pages."""
    if not pages.strip():
        return 1, MOST + 1
    m = re.fullmatch(r"(\d{1,5})(?:\s*(?:-|–|to)\s*(\d{1,5}))?", pages.strip())
    if m is None:
        raise Range("the pages are not clear. Write them like 1-400")
    first, last = int(m[1]), int(m[2] or m[1])
    if not 1 <= first <= last:
        raise Range("the pages are not clear. Write them like 1-400")
    if last - first >= MOST:
        raise Range(f"at most {MOST:,} pages can be read at once")
    return first, last


def told(done: int, whole: int, since: float, what: str = "pages") -> str:
    """How far it is, and how long the rest takes at the pace so far."""
    text = f"Read {done} of {whole} {what}"
    left = (time.monotonic() - since) * (whole - done) / done
    if done >= whole or left < 5:
        return text
    return f"{text}, about {f'{left / 60:.0f} minutes' if left > 100 else f'{left:.0f} s'} left"


def read(box: Box, pages: str = "", said: Said = lambda _: None) -> dict:
    """What all the boxes found, in the order of the pages. A problem ends it."""
    first, last = wanted(pages)
    since = time.monotonic()
    found, _ = box([str(first), str(last), str(PART)])
    if "problem" in found:
        return found
    last = min(last, found["count"])
    whole = last - first + 1
    said(told(min(PART, whole), whole, since))
    starts = range(first + PART, last + 1, PART)
    done = PART
    with ThreadPoolExecutor(BESIDE) as pool:
        later = [pool.submit(box, [str(n), str(min(n + PART - 1, last)), "0"]) for n in starts]
        try:
            for start, waiting in zip(starts, later, strict=True):
                part, _ = waiting.result()
                if "problem" in part:
                    return part
                for name in ("pages", "tables", "paragraphs", "notes"):
                    found[name] += part[name]
                done += min(PART, last - start + 1)
                said(told(done, whole, since))
        finally:
            for waiting in later:
                waiting.cancel()
    return found


def pictures(box: Box, numbers: Sequence[int]) -> Iterator[dict[int, bytes]]:
    """The scanned pages as pictures, a few at a time."""
    for at in range(0, len(numbers), PICTURES):
        some = numbers[at : at + PICTURES]
        _, files = box(["-1", "0", "0", *map(str, some)])
        yield {
            int(name[5:-4]): content for name, content in files.items()
            if re.fullmatch(r"page-\d{1,6}\.png", name)
        }  # fmt: skip

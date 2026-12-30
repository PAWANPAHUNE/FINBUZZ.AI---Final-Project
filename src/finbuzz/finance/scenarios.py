"""Three courses after an event, and what they mean for Indian sectors. All from a fixed table."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import NamedTuple

import yaml

SIGNS = {"++": 2, "+": 1, "0": 0, "-": -1, "--": -2}
ORDERS = {1: "at once", 2: "through others", 3: "slow and wide", 0: "other investments"}
USUAL_RANGE = (50, 65)
"""The original's range for the usual course, in percent."""
LEAST_BAD = 15
TITLE = "Three ways it can go"
_DENIED = re.compile(
    r"\b(?:no|not|never|won't|rules? out|ruled out|unlikely|den(?:y|ies|ied)|unchanged|"
    r"keeps?|kept|holds?|held|delays? (?:rate|tariff)|pauses?|paused)\b", re.IGNORECASE,
)  # fmt: skip
OTHER_COURSES = (
    ("The state or RBI steps in", "A tax cut, a new rule or money for one sector turns the usual "
                                  "course around"),
    ("Something else becomes more important", "An event abroad covers this one within weeks"),
    ("It was known before", "Prices had moved already, so little happens or they turn back"),
)  # fmt: skip


class Row(NamedTuple):
    name: str
    order: int
    usual: str
    good: str
    bad: str
    why: str


class Event(NamedTuple):
    name: str
    kind: str
    words: re.Pattern[str]
    usual: str
    good: str
    bad: str
    watch: tuple[str, ...]
    sectors: tuple[Row, ...]


@cache
def events() -> Mapping[str, Event]:
    held = yaml.safe_load(Path(__file__).with_name("events.yaml").read_text(encoding="utf-8"))
    return {
        key: Event(
            e["name"], e["kind"], re.compile(e["words"], re.IGNORECASE), e["usual"], e["good"],
            e["bad"], tuple(e["watch"]), tuple(Row(*r) for r in e["sectors"]),
        )
        for key, e in held.items()
    }  # fmt: skip


def fitting(headline: str) -> list[str]:
    """The events whose words the headline holds. A headline that denies something fits none."""
    if _DENIED.search(headline):
        return []
    return [key for key, event in events().items() if event.words.search(headline)]


def chances(row: Row, shares: Sequence[int]) -> tuple[int, int]:
    """In how many of a hundred cases the sector gains, and in how many it loses."""
    signs = [SIGNS[s] for s in (row.usual, row.good, row.bad)]
    gain = sum(p for p, s in zip(shares, signs, strict=True) if s > 0)
    loss = sum(p for p, s in zip(shares, signs, strict=True) if s < 0)
    return gain, loss


def not_covered(event: Event) -> list[str]:
    """Sectors that other events name and this one does not."""
    mine = {r.name for r in event.sectors}
    others = (r.name for e in events().values() for r in e.sectors)
    return [name for name in dict.fromkeys(others) if name not in mine]


def review(event: Event, shares: Sequence[int]) -> list[tuple[str, str]]:
    """[(what is wrong, what to do)] by the checks of the original reviewer."""
    usual, good, bad = shares
    low, high = USUAL_RANGE
    found = []
    if usual > high:
        found.append((f"The usual course has {usual}%. That is too sure of today going on",
                      f"Keep it between {low}% and {high}% unless you know why"))  # fmt: skip
    if usual < low:
        found.append((f"The usual course has only {usual}%, so it is hardly the usual one",
                      "Check whether another course is the likely one"))  # fmt: skip
    if good == bad:
        found.append(("The good and the bad course have the same chance",
                      "Say which side is more likely, and why"))  # fmt: skip
    elif good > bad or bad < LEAST_BAD:
        found.append((f"The good course has {good}% and the bad one {bad}%. That may be too rosy",
                      "Name what would have to go right"))  # fmt: skip
    elif bad >= usual:
        found.append((f"The bad course has {bad}%. That may be too dark",
                      "Name what usually softens such an event"))  # fmt: skip
    signs = {SIGNS[r.usual] > 0 for r in event.sectors if SIGNS[r.usual]}
    if len(signs) == 1:
        found.append(("All sectors move the same way in the usual course",
                      "Look for the ones on the other side"))  # fmt: skip
    if missed := not_covered(event):
        found.append((f"Not looked at: {', '.join(missed)}",
                      "Check whether one of them deals with a sector in the table"))  # fmt: skip
    return found

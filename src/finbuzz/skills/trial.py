"""Does a skill help? The same tasks with it and without it, three times each, marked by code."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from finbuzz.improve.gate import TRIES, Decision, Try, decide

FEWEST = 6
"""With fewer tasks even a skill that wins every one of them could be luck (improve/gate.py)."""
MOST = 12


@dataclass(frozen=True)
class Case:
    ask: str
    needs: tuple[str, ...]
    """What a right answer has to contain: figures or words."""


def seen_before(cases: Sequence[Case], text: str) -> list[str]:
    """Tasks that stand in the skill itself. They would test its memory and not its use."""
    held = _plain(text)
    return [c.ask for c in cases if _plain(c.ask) in held]


def marks(cases: Sequence[Case], answers: Sequence[str], tokens: int) -> Try:
    right, perfect = 0, set()
    for n, case in enumerate(cases):
        given = answers[n] if n < len(answers) else ""
        hit = sum(holds(given, need) for need in case.needs)
        right += hit
        if hit == len(case.needs):
            perfect.add(case.ask)
    return Try(right, sum(len(c.needs) for c in cases), tokens, perfect)


def holds(answer: str, need: str) -> bool:
    """A figure must stand alone: 5 is not in 15. Commas and rupee signs do not matter."""
    text, wanted = _plain(answer), _plain(need)
    return bool(wanted) and bool(re.search(rf"(?<![\w.]){re.escape(wanted)}(?!\w|\.\d)", text))


def verdict(without: Sequence[Try], with_it: Sequence[Try]) -> Decision:
    return decide(without, with_it, critical=())


def _plain(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d)", "", text.casefold())
    return re.sub(r"\s+", " ", re.sub(r"[₹*_`]|\brs\.?\s*", "", text)).strip()


__all__ = ["FEWEST", "MOST", "TRIES", "Case", "holds", "marks", "seen_before", "verdict"]

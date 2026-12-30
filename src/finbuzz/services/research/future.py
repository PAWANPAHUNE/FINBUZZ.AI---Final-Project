"""Where a long filing says what the company will do, the clearest places first.

A third of an annual report has a "will" or a "shall" somewhere: how to vote, how a profit is
counted, what a law asks for. A model must read the other places, and it cannot read them all.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from finbuzz.harness import proof_text
from finbuzz.services.research import targets

_FORMAL = re.compile(
    r"notes? to (?:the )?(?:consolidated |standalone )?(?:financial|accounts)|\bnotice\b|auditor|"
    r"corporate governance|shareholder information|definitions|abbreviations|accounting polic|"
    r"issue (?:procedure|structure)|terms of the (?:issue|offer)|articles of association|"
    r"e-?voting|instructions?\b|remuneration|statutory|policy on|related part|secretarial", re.I,
)  # fmt: skip
"""Parts that are laid down by law and hold no undertaking about the business."""
_AROUND = re.compile(r"responsib|sustainab|natural capital|social|safety|carbon", re.I)
"""What a company does for nature and people. It counts, but after its business."""
_OWN = re.compile(r"\b(?:we|our|company|management|group|bank|division|board)\b", re.I)
_STRONG = re.compile(
    r"\b(?:targets?|targeting|aims?|aiming|plans? to|planned|intends?|expects? to|expecting|"
    r"guidance|on track|going to|will be able|will (?:add|open|reach|grow|launch|invest|spend|"
    r"reduce|double|complete|start|commission|repay|maintain|see))\b", re.I,
)  # fmt: skip
_BY = re.compile(
    r"\bby (?:the end|fy|q[1-4]|h[12]|march|20\d\d|financial year)|\bnext (?:year|quarter|"
    r"\w+ (?:years|quarters|months))|\bover the (?:next|coming)|\bFY\s?'?\d\d", re.I,
)  # fmt: skip
_AMOUNT = re.compile(
    r"\d\s?%|₹|\b(?:inr|rs\.?)\s?\d|\d\s?(?:crores?|lakhs?|mw|stores|tonnes)", re.I
)


def places(pieces: Sequence[dict]) -> tuple[list[dict], int]:
    """The pieces that speak of the future, the clearest first, and how many formal ones are not
    read. When only formal ones speak of it, those are given."""
    speaks = [p for p in pieces if targets.FUTURE.search(p["text"])]
    open_ = [p for p in speaks if not _FORMAL.search(p["section"] or "")]
    kept = open_ or speaks

    def order(piece: dict) -> tuple:
        beside = 2 if _AROUND.search(piece["section"] or "") else 0
        return beside - _clear(piece["text"]), piece["number"]

    return sorted(kept, key=order), len(speaks) - len(kept)


def _clear(text: str) -> float:
    """How clearly its best sentence undertakes something."""
    best = 0.0
    for _, sentence in proof_text.whole(text.replace("\n", " ")):
        if targets.FUTURE.search(sentence):
            best = max(best, sum(
                worth for worth, mark in ((2, _STRONG), (1.5, _BY), (1.5, _AMOUNT), (1, _OWN))
                if mark.search(sentence)
            ))  # fmt: skip
    return best

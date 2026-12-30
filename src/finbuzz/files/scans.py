"""Figures read from a picture count only when two readings agree and they are written like figures.

One program reads the page twice, with two sets of learned letters. Its usual fault in Indian
filings is the rupee sign, which it takes for a digit: ₹52,611 becomes 152,611. A wrong figure looks
like a right one, so a doubtful one is left out and the gap is shown.
How often this helps: experiments/e9_scans/README.md.
"""

from __future__ import annotations

import re
from collections import Counter

GAP = "[figure not sure]"
_FIGURE = re.compile(r"(?<![\d,.])(\d[\d,.]*\d|\d)([)%\]]?)")
_INDIAN = re.compile(
    r"(?<![\d,])\d{1,2}(?:,\d\d)+,\d{3}(?![\d,])|\b(?:crores?|lakhs?|lacs?)\b", re.I
)
_THREES = re.compile(r"\d{3}(?:,\d{3})+(?:\.\d+)?")
_BROKEN = re.compile(r",\d{0,1}(?:\.|,|$)|,\d\d(?:\.|$)|,\d{4,}|\.\d*[.,]")
"""Groups of the wrong length, or a second point: 1,73,851,82 and 3,94.309 and 5.12.3."""
_DATE = re.compile(r"(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d\d")
_SIGNS = frozenset("[](){}LlDOCI|•%&")
"""What the program writes for a rupee sign when it does not take it for a digit."""
_LEFT_OVER = re.compile(rf"[\[\](|]{{1,2}}(?={re.escape(GAP)}(?![)\]]))")


def sure(text: str, second: str) -> tuple[str, int]:
    """The first reading with a gap in the place of each doubtful figure, and how many there are."""
    agreed = Counter(m[1] for m in _FIGURE.finditer(second))
    indian = bool(_INDIAN.search(text))
    gaps = 0

    def look(m: re.Match) -> str:
        nonlocal gaps
        figure, after = m.groups()
        before = text[max(m.start() - 1, 0) : m.start()].strip()
        fits = agreed[figure] > 0 and (
            bool(_DATE.fullmatch(figure)) or not _odd(figure, before, after, indian)
        )
        agreed[figure] -= 1
        if fits:
            return m[0]
        gaps += 1
        return GAP + after

    return _LEFT_OVER.sub("", _FIGURE.sub(look, text)), gaps


def _odd(figure: str, before: str, after: str, indian: bool) -> bool:
    if _BROKEN.search(figure) or re.match(r"0\d", figure):
        return True
    if indian and _THREES.fullmatch(figure):  # 152,611 stands for 1,52,611 or for ₹52,611.
        return True
    return before in _SIGNS and not (before in "([" and after and after in ")]")

"""Makes a text even without moving a letter, and cuts it into sentences."""

from __future__ import annotations

import re

_LONGEST = 1_000
_ABBREVIATION = re.compile(
    r"\b(?:Rs|Ltd|Inc|Co|Corp|No|p|pp|vs|approx|Mr|Ms|Dr|St|e\.g|i\.e)\.$", re.I
)
_CRORE = "(?:करोड़|करोड़|करोड)"
# Each one is written with the same number of letters or fewer, and filled up with spaces.
_EVEN = [
    (re.compile(rf"लाख\s?{_CRORE}"), "trillion"),
    (re.compile(r"\b(?:lakhs|lacs?)\s(?:crores?|cr)\b", re.I), "trillion"),
    (re.compile(_CRORE), "cr"), (re.compile("लाख"), "lac"), (re.compile("(?:हज़ार|हज़ार|हजार)"), "k"),
    (re.compile("अरब"), "bn"), (re.compile("(?:प्रतिशत|फ़ीसदी|फ़ीसदी|फीसदी)"), "%"),
    (re.compile("(?:रुपये|रुपए|रुपया|रुपयों)"), "inr"), (re.compile(r"रु\."), "Rs."),
    (re.compile("रु(?![\u0900-\u097F])"), "Rs"), (re.compile("।"), "."),
]  # fmt: skip
_DIGITS = {0x966 + i: str(i) for i in range(10)}


def even(text: str) -> str:
    """Hindi digits and units as the rules know them. Every place in the text stays the same."""
    text = text.translate(_DIGITS)
    for pattern, put in _EVEN:
        text = pattern.sub(
            lambda m, put=put: put.ljust(len(m[0])) if len(put) <= len(m[0]) else m[0], text
        )
    return text


def sentences(text: str) -> list[tuple[int, str, bool]]:
    """The place where each one starts, its text, and whether it was so long that it was cut."""
    found = []
    for start, sentence in whole(text):
        long = len(sentence) > _LONGEST
        while len(sentence) > _LONGEST:
            cut = sentence.rfind(" ", 1, _LONGEST) + 1 or _LONGEST
            found.append((start, sentence[:cut], long))
            start, sentence = start + cut, sentence[cut:]
        found.append((start, sentence, long))
    return found


def whole(text: str) -> list[tuple[int, str]]:
    """The place where each sentence starts, and its text."""
    found, start = [], 0
    ends = r"(?<=[.!?।])[\"”)]?\s{1,9}(?=[A-Z\"“(\u0900-\u097F])|\n\s{0,99}\n|\n(?=\s{0,99}[-*#|])"
    for m in re.finditer(ends, text):
        so_far = text[start : m.end()]
        in_quote = so_far.count('"') % 2 or so_far.count("“") > so_far.count("”")
        # "... by 5% (p. 4)" and "Rs. 5" go on.
        if (
            in_quote
            or _ABBREVIATION.search(text, max(start, m.start() - 9), m.start())
            or text[m.end() : m.end() + 2].lower() == "(p"
        ):
            continue
        found.append((start, text[start : m.end()]))
        start = m.end()
    return [*found, (start, text[start:])]

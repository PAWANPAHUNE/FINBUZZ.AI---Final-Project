"""Slips of the finger: which known word was meant."""

from __future__ import annotations

import re

SHORT, MIDDLE, LONG = 4, 6, 9
"""Letters of a word from which on two swapped letters, one slip, two slips are put right."""


def closest(raw: str, known: dict[str, str]) -> str:
    """The one known word that this one is a slip of, or nothing. `known`: word -> what it means."""
    if len(raw) < SHORT or not raw.isalpha():
        return ""
    most = 2 if len(raw) >= LONG else 1
    near = {}
    for word, means in known.items():
        if word[0] != raw[0] or abs(len(word) - len(raw)) > most:
            continue
        slips = _slips(raw, word)
        swapped = len(raw) == len(word) and sorted(raw) == sorted(word)
        alike = _sound(raw) == _sound(word)
        if slips <= most and (max(len(raw), len(word)) >= MIDDLE or swapped or alike):
            near[word] = (slips, means)
    if not near:
        return ""
    best = min(slips for slips, _ in near.values())
    found = {means: word for word, (slips, means) in near.items() if slips == best}
    return next(iter(found.values())) if len(found) == 1 else ""


def _sound(word: str) -> str:
    """The same for "duty", "dutty" and "duti": one letter for two, and one for each sound."""
    return re.sub(r"(.)\1", r"\1", word).translate(str.maketrans("ywz", "ivs"))


def _slips(a: str, b: str) -> int:
    """Letters missing, added, changed or swapped with the next one."""
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]

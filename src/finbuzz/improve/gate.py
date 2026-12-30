"""Decides by rule whether a change is kept (Full-Plan section 9). No model has a say here."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from statistics import mean

from scipy.stats import binomtest

TRIES = 3
CHEAPER = 0.85
LUCK = 0.05
"""A gain this likely to be chance is not a gain."""


@dataclass(frozen=True)
class Try:
    """One run over the same cases."""

    right: int
    of: int
    tokens: int
    perfect: frozenset[str] | set[str]
    """Cases with every field right."""

    @property
    def score(self) -> float:
        return self.right / self.of


@dataclass(frozen=True)
class Decision:
    kept: bool
    why: str


def promising(old: Try, new: Try) -> bool:
    """One try is only a filter: is it worth two more?"""
    return new.right > old.right or (
        new.right == old.right and new.tokens < CHEAPER * old.tokens
    )  # fmt: skip


def decide(old: Sequence[Try], new: Sequence[Try], critical: Collection[str]) -> Decision:
    was, now = mean(t.score for t in old), mean(t.score for t in new)
    seen = f"{was:.1%} before, {now:.1%} after"
    worse = [c for c in sorted(critical) if _times(c, new) < _times(c, old)]
    if worse:
        return Decision(False, f"Refused: a critical case got worse ({worse[0]}). {seen}")
    variation = max(_spread(old), _spread(new))
    better, worse_off = _moved(old, new)
    if now - was > variation and not _by_chance(better, worse_off):
        return Decision(
            True,
            f"Kept: {seen}, more than the {variation:.1%} difference between repeats, with "
            f"{better} cases better and {worse_off} worse",
        )
    before, after = mean(t.tokens for t in old), mean(t.tokens for t in new)
    if now >= was and after < CHEAPER * before:
        return Decision(True, f"Kept: as good and {1 - after / before:.0%} fewer tokens. {seen}")
    if now - was > variation:
        return Decision(
            False,
            f"Refused: {seen}, but only {better} cases better and {worse_off} worse. "
            "That can be chance",
        )
    return Decision(
        False,
        f"Refused: {seen}. That is not more than the {variation:.1%} difference between repeats, "
        "and it does not save enough tokens",
    )


def _moved(old: Sequence[Try], new: Sequence[Try]) -> tuple[int, int]:
    """In how many cases the change did better, and in how many worse."""
    cases = {c for t in (*old, *new) for c in t.perfect}
    change = [_times(c, new) - _times(c, old) for c in cases]
    return sum(c > 0 for c in change), sum(c < 0 for c in change)


def _by_chance(better: int, worse: int) -> bool:
    """A model that answers steadily shows almost no variation between repeats, so that rule alone
    keeps about every third useless change. Counting cases does not have that weakness."""
    moved = better + worse
    return not moved or binomtest(better, moved, alternative="greater").pvalue > LUCK


def _times(case: str, tries: Sequence[Try]) -> int:
    return sum(case in t.perfect for t in tries)


def _spread(tries: Sequence[Try]) -> float:
    scores = [t.score for t in tries]
    return max(scores) - min(scores)

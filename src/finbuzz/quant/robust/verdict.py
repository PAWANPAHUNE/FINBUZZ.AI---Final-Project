"""One word for a tested strategy, by fixed rules. No model takes part, and nothing is weighed.

The words, from the first that fits:

1. `not_enough`: fewer than 30 finished trades (LEAST_TRADES), less than 2 years between the first
   and the last day (LEAST_YEARS), or a chance of luck that cannot be worked out. Whatever else was
   found: with so little nobody can know.
2. `chance`: the rules lost money, or the chance of luck is above 20% (MOST_LUCK).
3. `weak`: the chance of luck is above 5% (FIRM_LUCK), or one of the checks below was not passed or
   could not be made.
4. `holds`: none of all this.

The checks. A gain of its "own" is what is left of the account when the part that goes along with
the average share is taken out (`robust.beyond`).

- costs: with charges and slippage doubled the rules still gain, and some of it is their own.
- numbers: none of the moved numbers turns the gain into a loss, and at least three of four of them
  (MOST_KEPT) keep half of the yearly gain (HALF). A strategy without a number has nothing to move
  and passes. One with more numbers than can be moved cannot be checked: it is the one that is
  easiest to fit to any past.
- first day: at most 2 of 12 later starts (LATE_LOSSES, as a part) lost money.
- later days: over the parts of the walk that were not learned from, the rules gained, some of
  it their own, and kept half of the Sharpe ratio of the days before.
- markets: a gain of their own in at least two of the three kinds of market. With only one kind
  there for long enough the check cannot be made.
- data: every company that belonged to the test was in it (`data.panel` says PASS).
- unseen days: only when somebody has looked at them. In a first look the rules had a gain of
  their own there, and the account changed by no less than the tested days made likely. When the
  days were known before, also to an earlier version, the check can no longer be made: whoever has
  seen a look fail and moves one number has not passed it.

`holds` is no promise and no advice. It says that this test found nothing against the strategy.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Literal, NamedTuple

LEAST_TRADES = 30
LEAST_YEARS = 2.0
MOST_LUCK, FIRM_LUCK = 0.20, 0.05
HALF, MOST_KEPT, LATE_LOSSES = 0.5, 0.75, 1 / 6
WEEK = 7 / 365
"""A test begins and ends on trading days, so two calendar years can be some days shorter."""

Mark = Literal["holds", "weak", "chance", "not_enough"]
WORDS: dict[Mark, str] = {
    "holds": "Holds", "weak": "Weak", "chance": "Chance", "not_enough": "Not enough",
}  # fmt: skip
MEANS: dict[Mark, str] = {
    "holds": "this test found nothing against the rules",
    "weak": "something speaks for the rules, but not every check was passed",
    "chance": "luck explains this result as well as the rules do",
    "not_enough": "there is too little to say anything, whatever the figures look like",
}


class Found(NamedTuple):
    """One check. `passed` is None when it could not be made."""

    name: str
    passed: bool | None
    why: str
    """Fixed words. The figures stand in the tables."""


@dataclass(frozen=True)
class Parts:
    """What the parts of the check found, as plain numbers, so that they can be kept and judged
    again when more was tried."""

    trades: int
    years: float
    change: float
    yearly: float
    chance: float | None
    """The chance of luck, 0 to 1."""
    doubled: tuple[float, float | None] | None = None
    """The change with doubled costs, and how much of it is its own."""
    nudged: Sequence[tuple[float, float]] = ()
    """For each moved number the change and the yearly change."""
    later: Sequence[float] = ()
    """The change from each later start on."""
    walked: tuple[float, float | None, float | None, float | None] | None = None
    """Over the parts not learned from: the change, its own part, the Sharpe ratio there and the
    usual one before."""
    regimes: Sequence[float | None] = ()
    """Its own part in each kind of market. None: too few such days, or the index is missing."""
    unmoved: int = 0
    """Numbers in the rules that could not be moved, because there are too many."""
    panel: str = "PASS"
    picked: bool = False
    """The person named the shares, knowing how they did."""
    unseen: tuple[bool, float | None, bool | None] | None = None
    """Whether it was the first look, its own part, and whether the change was at least the lower
    end of what the tested days made likely."""

    def plain(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Verdict:
    mark: Mark
    reasons: list[str]
    """Why it is not better, the plainest first. For `holds` empty."""
    checks: list[Found] = field(default_factory=list)

    @property
    def word(self) -> str:
        return WORDS[self.mark]


def judge(parts: Parts) -> Verdict:
    checks = [_costs(parts), _numbers(parts), _first_day(parts), _walk(parts), _markets(parts),
              _data(parts), *_unseen(parts)]  # fmt: skip
    if little := _too_little(parts):
        return Verdict("not_enough", little, checks)
    not_passed = [c.why for c in checks if not c.passed]
    if parts.change <= 0:
        return Verdict("chance", ["The rules lost money in this test.", *not_passed], checks)
    if parts.chance > MOST_LUCK:
        return Verdict("chance", ["After everything that was tried, luck alone could well have "
                                  "given this result.", *not_passed], checks)  # fmt: skip
    if parts.chance > FIRM_LUCK:
        not_passed.insert(0, "Luck is not ruled out: its chance is above "
                             f"{100 * FIRM_LUCK:g}%.")  # fmt: skip
    return Verdict("weak" if not_passed else "holds", not_passed, checks)


def _too_little(parts: Parts) -> list[str]:
    made = []
    if parts.trades < LEAST_TRADES:
        made.append(f"Fewer than {LEAST_TRADES} trades were finished. So few can all be luck.")
    if parts.years < LEAST_YEARS - WEEK:
        made.append(f"The test is shorter than {LEAST_YEARS:g} years. So little says "
                    "nothing about other times.")  # fmt: skip
    if parts.chance is None:
        made.append("The chance of luck cannot be worked out from so few days on which the account "
                    "moved.")  # fmt: skip
    return made


def _gains(value: float | None) -> bool:
    return value is not None and value > 0


def _costs(parts: Parts) -> Found:
    if parts.doubled is None:
        return Found("Twice the costs", None, "Doubled costs were not checked.")
    change, ahead = parts.doubled
    if change <= 0:
        return Found("Twice the costs", False, "With twice the costs the gain is gone.")
    if ahead is None:
        return Found("Twice the costs", None, "Nobody can say whether a gain of their own is left "
                     "with twice the costs: the average share is not known.")  # fmt: skip
    if ahead <= 0:
        return Found("Twice the costs", False, "With twice the costs the rules have no gain of "
                     "their own.")  # fmt: skip
    return Found("Twice the costs", True, "With twice the costs the rules still gain, and some of "
                 "it is their own.")  # fmt: skip


def _numbers(parts: Parts) -> Found:
    name = "Other numbers"
    if parts.unmoved and all(change > 0 for change, _ in parts.nudged):
        return Found(name, None, "The rules hold more numbers than can be moved one by one. So "
                     "many can be fitted to any past.")  # fmt: skip
    if not parts.nudged:
        return Found(name, True, "The rules hold no number that could be moved.")
    if any(change <= 0 for change, _ in parts.nudged):
        return Found(name, False, "A small change of one number turns the gain into a loss.")
    kept = sum(yearly >= HALF * parts.yearly for _, yearly in parts.nudged)
    if kept < MOST_KEPT * len(parts.nudged):
        return Found(name, False, "The gain hangs on the exact numbers: with others near them more "
                     "than half of it is often gone.")  # fmt: skip
    return Found(name, True, "Other numbers near these gain as well.")


def _first_day(parts: Parts) -> Found:
    name = "Another first day"
    if not parts.later:
        return Found(name, None, "Other first days were not checked.")
    lost = sum(change <= 0 for change in parts.later)
    if lost > LATE_LOSSES * len(parts.later):
        return Found(name, False, "Begun on other days, the same rules often lost money.")
    return Found(name, True, "Begun on other days, the rules gained as well.")


def _walk(parts: Parts) -> Found:
    name = "Days not learned from"
    if parts.walked is None:
        return Found(name, None, "Days that were not learned from were not checked.")
    change, ahead, after, before = parts.walked
    if change <= 0:
        return Found(name, False, "On days that the choice of numbers had not seen, the rules "
                     "lost money.")  # fmt: skip
    if ahead is None or after is None:
        return Found(name, None, "Nobody can say whether the rules had a gain of their own on "
                     "days that the choice of numbers had not seen.")  # fmt: skip
    if ahead <= 0:
        return Found(name, False, "On days that the choice of numbers had not seen, the rules had "
                     "no gain of their own.")  # fmt: skip
    if parts.unmoved:
        return Found(name, None, "The rules hold more numbers than can be chosen again on earlier "
                     "days, so all these days were seen when they were chosen.")  # fmt: skip
    if before is not None and after < HALF * before:
        return Found(name, False, "On days that the choice of numbers had not seen, less than half "
                     "of the usual ratio was left.")  # fmt: skip
    return Found(name, True, "The rules also gained on days that the choice of numbers had not "
                 "seen.")  # fmt: skip


def _markets(parts: Parts) -> Found:
    name = "Kinds of market"
    known = [r for r in parts.regimes if r is not None]
    if not known:
        return Found(name, None, "Nobody can say how the rules did in different kinds of market.")
    if len(known) < 2:
        return Found(name, None, "The test saw only one kind of market for long enough.")
    if sum(_gains(r) for r in known) < 2:
        return Found(name, False, "The rules had a gain of their own in one kind of market at "
                     "most.")  # fmt: skip
    return Found(name, True, "The rules had a gain of their own in more than one kind of "
                 "market.")  # fmt: skip


def _data(parts: Parts) -> Found:
    if parts.panel == "PASS" and parts.picked:
        return Found("The data", True, "All shares you named were in it. Nobody can say which ones "
                     "you left out because they failed.")  # fmt: skip
    if parts.panel == "PASS":
        return Found("The data", True, "Every company that belonged to the test was in it.")
    return Found("The data", False, "Some companies or prices are missing, and those that are "
                 "missing are often the ones that failed.")  # fmt: skip


def _unseen(parts: Parts) -> list[Found]:
    """Nothing to say before the look."""
    return [] if parts.unseen is None else [Found("The unseen days", *of_look(*parts.unseen))]


def of_look(
    is_first: bool, ahead: float | None, as_promised: bool | None
) -> tuple[bool | None, str]:  # fmt: skip
    """What a look at the unseen days says. Every page takes it from here, so none says more."""
    if not is_first:
        return None, ("These days were known already when these rules were run on them or changed, "
                      "so they can check nothing any more.")  # fmt: skip
    if as_promised is False:
        return False, ("On the unseen days the rules did worse than the tested days had made "
                       "likely.")  # fmt: skip
    if ahead is None:
        return None, ("Nobody can say whether the rules had a gain of their own on the unseen "
                      "days.")  # fmt: skip
    if ahead <= 0:
        return False, "On the unseen days the rules had no gain of their own."
    return True, "On the unseen days the rules had a gain of their own."

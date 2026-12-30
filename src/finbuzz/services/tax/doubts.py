"""What only the person knows and nobody told. No answer is assumed: every possible one is worked
out, the dearest result is shown, and the reader is told what it rests on and how to settle it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import product
from math import prod

MOST = 64
"""Every mix of answers is tried up to here. With more doubts, one answer is changed at a time."""
WORSE = "the worse case"


@dataclass(frozen=True)
class Doubt:
    about: str
    """The security, or what else the question is about."""
    says: tuple[tuple[str, str], ...]
    """Each answer with its words, as in "counts ABC as a share that is not listed"."""
    ask: str
    """How to settle it."""

    @property
    def answers(self) -> tuple[str, ...]:
        return tuple(answer for answer, _ in self.says)

    def words(self, answer: str) -> str:
        return dict(self.says)[answer]


@dataclass
class Answers:
    """Given to the sum. It remembers each doubt that the sum really came to."""

    tried: dict[Doubt, str] = field(default_factory=dict)
    met: dict[Doubt, str] = field(default_factory=dict)

    def __call__(self, doubt: Doubt) -> str:
        self.met[doubt] = self.tried.get(doubt, doubt.answers[0])
        return self.met[doubt]


def worst[R](run: Callable[[Answers], R], cost: Callable[[R], tuple]) -> tuple[R, dict[Doubt, str]]:
    """The dearest result and the answers it rests on. A doubt that changes nothing is left out."""
    seen: dict[frozenset, tuple[R, Answers]] = {}

    def attempt(tried: dict[Doubt, str]) -> tuple[R, Answers]:
        key = frozenset(tried.items())
        if key not in seen:
            answers = Answers(tried)
            seen[key] = run(answers), answers
        return seen[key]

    chosen: dict[Doubt, str] = {}
    best, answers = attempt(chosen)
    for _ in range(MOST):
        better = _better(attempt, cost, best, answers)
        if better is None:
            break
        best, answers = better
    chosen = dict(answers.met)
    matter = {
        doubt: said for doubt, said in chosen.items()
        if any(cost(attempt({**chosen, doubt: other})[0]) != cost(best)
               for other in doubt.answers)
    }  # fmt: skip
    return best, matter


def _better(attempt, cost, best, answers: Answers):  # noqa: ANN001, ANN202
    now = dict(answers.met)
    if prod(len(d.answers) for d in now) <= MOST:
        ways = [dict(zip(now, mix, strict=True)) for mix in product(*(d.answers for d in now))]
    else:
        ways = [{**now, doubt: other} for doubt in now for other in doubt.answers]
    found = max((attempt(way) for way in ways), key=lambda pair: cost(pair[0]), default=None)
    return found if found and cost(found[0]) > cost(best) else None


# The doubts of the tax page


def listed(symbol: str) -> Doubt:
    return Doubt(
        symbol,
        (("no", f"{symbol} as a share that is not listed"),
         ("yes", f"{symbol} as a share sold on a stock exchange")),
        f"write under Securities: {symbol}, share, listed: yes (or no)",
    )  # fmt: skip


SORTS = {
    "debt_fund": "a debt fund", "equity_fund": "a fund of Indian shares",
    "gold_fund": "a gold fund", "mixed_fund": "a mixed fund",
}  # fmt: skip


def sort_of_fund(symbol: str) -> Doubt:
    return Doubt(
        symbol, tuple((kind, f"{symbol} as {name}") for kind, name in SORTS.items()),
        f"write under Securities what {symbol} is, as: {symbol}, equity_fund",
    )  # fmt: skip


def whole_life(symbol: str) -> Doubt:
    return Doubt(
        symbol,
        (("no", f"{symbol} as bought later than at issue, or not kept to its end"),
         ("yes", f"{symbol} as bought at issue and kept to its end")),
        f"write under Securities: {symbol}, gold_bond, bought_at_issue: yes (or no), and add "
        "kept_to_end: yes (or no) to the line that says it was redeemed",
    )  # fmt: skip


def bonus_rule(symbol: str) -> Doubt:
    return Doubt(
        symbol,
        (("lost", f"the loss on {symbol} as lost, because it was bought shortly before a bonus"),
         ("counts", f"the loss on {symbol} in full, although it was bought shortly before a "
                    "bonus")),
        f"ask your tax adviser whether the loss on {symbol} counts. The law that we read has the "
        "rule for shares from 1 April 2026; other pages say it holds since 1 April 2022, and no "
        "official text of that time could be read",
    )  # fmt: skip


FILED = Doubt(
    "losses",
    (("no", "the losses of earlier years as lost, because a loss may only be used later when that "
            "year's return was filed in time"),
     ("yes", "the losses of earlier years as declared in returns that were filed in time")),
    "say under Filed in time whether those returns were filed in time",
)  # fmt: skip

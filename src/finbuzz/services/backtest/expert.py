"""The score of the upstream skill "backtest-expert", filled in from a finished backtest.

Its eight figures give up to 100 points in five parts, with the same limits as the original
(`scripts/evaluate_backtest.py`, tested against it). Nobody types them here: they come from the
test, so none can be a wish.

The original asks nothing about days the rules never saw, companies that are missing, figures from
the future, or higher costs (defect UD-01). These four are asked beside the score, and without
them no score is called good. Its words "Deploy" and "Abandon" are not used: a score is no leave
to trade.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import NamedTuple

from pydantic import Field

from finbuzz.quant import measures
from finbuzz.quant.engine import Tested
from finbuzz.quant.robust import luck, stress, unseen
from finbuzz.quant.robust.numbers import dials
from finbuzz.quant.robust.verdict import WEEK, of_look
from finbuzz.quant.spec import Strategy
from finbuzz.services.backtest import again, robust, shown
from finbuzz.services.backtest import robust_shown as page
from finbuzz.services.backtest.robust import Judged
from finbuzz.services.backtest.robust_shown import SAYS
from finbuzz.services.kit import Answer, Context, Fact, Table, capability

LEAST_TRADES, LEAST_YEARS, WORST_FALL = 30, 5, 50
GOOD, FAIR = 70, 40
PARTS = ("Number of trades", "Gain of a usual trade", "Falls", "Length and numbers", "Real costs")

DECISIONS = {
    "NOT_EVALUABLE": "Cannot be judged", "REJECT": "Rejected",
    "RISK_LIMIT_EXCEEDED": "Falls further than you accept",
    "VALIDATION_REQUIRED": "Needs more checks", "GOOD": "Good score", "FAIR": "Needs work",
    "POOR": "Poor score",
}  # fmt: skip
WHY = {
    "profit_factor_overflow": "Its losses are too small to compare the gains with them.",
    "small_sample": "Fewer than 30 trades were finished.",
    "negative_expectancy": "The usual trade lost money.",
    "zero_expectancy": "The usual trade gained nothing.",
    "excessive_drawdown": "The account once fell by half or more.",
    "risk_limit_exceeded": "The worst fall is deeper than you said you accept.",
    "no_slippage_test": "No slippage was counted: every order was filled at the exact price.",
    "short_test_period": "Fewer than 5 whole years were tested, so some kinds of market are "
                         "missing.",
    "too_good": "It looks too good: more than 90% of the trades won and it hardly ever fell. Look "
                "for figures from the future or wrong prices.",
    "over_optimized": "It has 7 numbers or more. So many can be fitted to any past.",
}  # fmt: skip


OPEN, NO = "Not answered", "Not passed"
NOTHING = "Nothing in these figures speaks against it."


class Eight(NamedTuple):
    """What the original asks a person for."""

    trades: int
    won_percent: float
    average_win: float
    """In percent of what was paid for the shares, after charges."""
    average_loss: float
    """The same, as a positive figure."""
    worst_fall: float
    years: int
    numbers: int
    has_slippage: bool


@dataclass(frozen=True)
class Score:
    points: tuple[int, int, int, int, int]
    decision: str
    """A key of DECISIONS."""
    blocks: list[str]
    """Why the score alone does not decide. Keys of WHY."""
    flags: list[str]
    expectancy: float
    """Of a usual trade, in percent."""
    profit_factor: float | None
    """All gains by all losses. None without a loss."""

    @property
    def total(self) -> int:
        return max(0, min(100, sum(self.points)))


def score(of: Eight, most_fall: float = WORST_FALL) -> Score:
    gain, loss = _exact(of)
    sign = (gain > loss) - (gain < loss)
    expectancy = float((gain - loss) / 100)
    factor = _ratio(gain, loss)
    points = (
        _of_trades(of.trades), _of_gain(sign, expectancy), _of_falls(of.worst_fall, sign, factor),
        _of_length(of.years, of.numbers), 20 if of.has_slippage else 0,
    )  # fmt: skip
    too_good = of.won_percent > 90 and of.worst_fall < 5
    blocks = [name for name, holds in (
        ("profit_factor_overflow", loss > 0 and math.isinf(factor)),
        ("small_sample", of.trades < LEAST_TRADES),
        ("negative_expectancy", sign < 0), ("zero_expectancy", sign == 0),
        ("excessive_drawdown", of.worst_fall >= WORST_FALL),
        ("risk_limit_exceeded", most_fall < WORST_FALL and of.worst_fall > most_fall),
        ("no_slippage_test", not of.has_slippage),
        ("short_test_period", of.years < LEAST_YEARS), ("too_good", too_good),
    ) if holds]  # fmt: skip
    flags = [name for name, holds in (
        ("small_sample", of.trades < LEAST_TRADES), ("no_slippage_test", not of.has_slippage),
        ("excessive_drawdown", of.worst_fall >= WORST_FALL), ("over_optimized", of.numbers >= 7),
        ("short_test_period", of.years < LEAST_YEARS), ("negative_expectancy", sign < 0),
        ("too_good", too_good),
    ) if holds]  # fmt: skip
    total = max(0, min(100, sum(points)))
    return Score(points, _decision(blocks, total), blocks, flags, expectancy,
                 factor if loss > 0 and math.isfinite(factor) else None)  # fmt: skip


def _decision(blocks: list[str], total: int) -> str:
    """The first that fits, as in the original."""
    for decision, reasons in (
        ("NOT_EVALUABLE", ("small_sample", "profit_factor_overflow")),
        ("REJECT", ("negative_expectancy", "zero_expectancy", "excessive_drawdown")),
        ("RISK_LIMIT_EXCEEDED", ("risk_limit_exceeded",)),
        ("VALIDATION_REQUIRED", ("no_slippage_test", "short_test_period", "too_good")),
    ):
        if any(r in blocks for r in reasons):
            return decision
    return "GOOD" if total >= GOOD else "FAIR" if total >= FAIR else "POOR"


def _exact(of: Eight) -> tuple[Decimal, Decimal]:
    """Share of wins x average win, and the same of the losses, x 100. In exact decimals, because
    a rounding error must not turn a trade that gains nothing into one that gains."""
    won, win, loss = (Decimal(repr(float(v))) for v in of[1:4])
    with localcontext() as exact:
        exact.prec = 100
        return won * win, (100 - won) * loss


def _ratio(gain: Decimal, loss: Decimal) -> float:
    if loss == 0:
        return math.inf if gain > 0 else 0.0
    with localcontext() as exact:
        exact.prec = 100
        return float(gain / loss)


def _of_trades(count: int) -> int:
    if count < 30:
        return 0
    if count < 100:
        return 8 + int((count - 30) / 70 * 7)
    return 15 + int((count - 100) / 100 * 5) if count < 200 else 20


def _of_gain(sign: int, percent: float) -> int:
    if sign <= 0:
        return 0
    if percent < 0.5:
        return 5 + int(percent / 0.5 * 5)
    return 10 + int((percent - 0.5) / 1.0 * 8) if percent < 1.5 else 20


def _of_falls(worst: float, sign: int, factor: float) -> int:
    if worst >= WORST_FALL:
        return 0
    calm = 12 if worst < 20 else int(12 * (50 - worst) / 30)
    gains = 0 if sign <= 0 else 8 if factor >= 3 else int((factor - 1) / 2 * 8)
    return min(20, calm + gains)


def _of_length(years: int, numbers: int) -> int:
    long = 0 if years < 5 else 15 if years >= 10 else 5 + int((years - 5) / 5 * 10)
    few = 5 if numbers <= 4 else 3 if numbers <= 6 else 1 if numbers == 7 else 0
    return min(20, long + few)


# From a test


def eight(strategy: Strategy, tested: Tested, years: float) -> Eight:
    """Years are whole ones that are over. Five calendar years count as five, although the first
    and the last trading day may lie some days inside them."""
    changes, held = _trades(tested), dials(strategy)
    wins, losses = [c for c in changes if c > 0], [-c for c in changes if c <= 0]
    worst = measures.summary(tested)["worst_fall"]
    return Eight(
        trades=len(changes), won_percent=100 * len(wins) / len(changes) if changes else 0.0,
        average_win=_mean(wins), average_loss=_mean(losses), worst_fall=100 * abs(worst),
        years=math.floor(years + WEEK), numbers=len(held.held) + held.unnamed,
        has_slippage=strategy.costs.slippage_bps > 0,
    )  # fmt: skip


def _mean(values: list[Fraction]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def _trades(tested: Tested) -> list[Fraction]:
    """What each finished purchase brought after charges, in percent of what was paid for it. One
    that was sold in parts is one, as in quant.measures. Without its dividends, as there."""
    held = {(p.symbol, p.opened) for p in tested.held}
    made: dict[tuple, list[Fraction]] = {}
    for t in tested.trades:
        both = made.setdefault((t.symbol, t.opened.day), [Fraction(0), Fraction(0)])
        both[0] += Fraction(t.net)
        both[1] += Fraction(t.opened.price) * Fraction(t.quantity)
    return [100 * net / paid for key, (net, paid) in made.items() if key not in held]


# The service


class ExpertInput(again.Which):
    most_fall: float = Field(
        WORST_FALL, ge=0, le=100,
        description="The deepest fall of the account that you accept, in percent. Below 50 it "
                    "can only make the answer stricter",
    )  # fmt: skip


@capability(
    id="backtest.expert", service=shown.SERVICE, title="Score a backtest",
    does="Gives a finished backtest up to 100 points by eight figures from the test itself, and "
         "asks the four questions that this score leaves out",
    items=("skill:backtest-expert",), feature="backtest", slow=True,
    example={"strategy": "Above the 200-day average"},
)  # fmt: skip
def expert(ctx: Context, given: ExpertInput) -> Answer:
    test = again.chosen(ctx, given)
    now = again.tested(ctx, test)
    figures = eight(test.strategy, now.tested, test.years)
    found = score(figures, given.most_fall)
    ctx.progress("Testing with twice the costs")
    doubled = stress.doubled_costs(now.bench).change
    with ctx.space() as conn:
        tries = luck.counted(conn, own=test.family)
        judged = robust.judged(conn, test.strategy_id, test.version_id, test.strategy, tries)
        spent = unseen.spent(conn, test.strategy_id, test.version_id, test.strategy)
    mine = next((j for j in judged if j.try_id == test.try_id), None)
    asked = left_out(now.prices.panel.status, doubled, mine, spent,
                     picked=bool(test.strategy.universe.symbols))  # fmt: skip
    decision = "VALIDATION_REQUIRED" if found.decision == "GOOD" and not all(
        passed for _, passed, _ in asked) else found.decision  # fmt: skip
    return Answer(
        headline=f"{test.title}: {found.total} of 100 points. {DECISIONS[decision]}",
        facts=[
            Fact(label="Points", value=found.total, how="of 100, by the limits of the original"),
            Fact(label="Decision", value=DECISIONS[decision],
                 how="the first reason below that fits, not the points alone"),
            *_figures(figures, found, test.years),
        ],
        tables=[
            Table(title="Points", columns=["Part", "Points", "Of"],
                  rows=[[name, n, 20] for name, n in zip(PARTS, found.points, strict=True)]),
            Table(title="Why", columns=["Reason"],
                  rows=[*([WHY[k]] for k in dict.fromkeys([*found.blocks, *found.flags])),
                        *([f"{OPEN if passed is None else NO}: {name}."]
                          for name, passed, _ in asked if not passed)] or [[NOTHING]]),
            Table(title="What this score leaves out", columns=["Question", "Result", "Why"],
                  rows=[[name, SAYS[passed], why] for name, passed, why in asked]),
        ],
        notes=[*([now.changed] if now.changed else []), page.PROMISE,
               "The score comes from an open project of trading methods. Its limits are rules of "
               "thumb, and nobody has shown that they tell good rules from bad ones."],
        data={"try_id": test.try_id, "points": list(found.points), "total": found.total,
              "decision": decision, "of_the_score": found.decision, "blocks": found.blocks,
              "flags": found.flags, "figures": figures._asdict(),
              "left_out": {name: passed for name, passed, _ in asked}},
        output_class="calculation", as_of=test.end, market=test.strategy.market,
    )  # fmt: skip


def _figures(of: Eight, found: Score, years: float) -> list[Fact]:
    paid = "in percent of what was paid for the shares, after charges, without dividends"
    return [
        Fact(label="Finished trades", value=of.trades),
        Fact(label="Trades that won", value=page.two(of.won_percent), unit="%"),
        Fact(label="Average win", value=page.two(of.average_win), unit="%", how=paid),
        Fact(label="Average loss", value=page.two(of.average_loss), unit="%", how=paid),
        Fact(label="Gain of a usual trade", value=round(found.expectancy, 3), unit="%",
             how="share of wins x average win - share of losses x average loss"),
        Fact(label="Profit factor", value=page.two(found.profit_factor), unit="x",
             how="all gains / all losses"),
        Fact(label="Worst fall", value=page.two(of.worst_fall), unit="%"),
        Fact(label="Whole years", value=of.years, how="only years that are over count"),
        Fact(label="Years", value=round(years, 2)),
        Fact(label="Numbers in the rules", value=of.numbers,
             how="each one that somebody chose"),
        Fact(label="Slippage counted", value=of.has_slippage),
    ]  # fmt: skip


def left_out(
    panel: str, doubled: float, judged: Judged | None,
    spent: tuple[bool, float | None, bool | None] | None = None, *, picked: bool = False,
) -> list[tuple[str, bool | None, str]]:  # fmt: skip
    """The four checks that UD-01 misses in the original. None: nobody can say. `judged`: the
    check of this very test. `spent`: what `robust.unseen.spent` says of the unseen days. Only a
    first look answers whether the rules hold on days they never saw. The walk can answer no, but
    not yes: whoever wrote the rules may have seen its days."""
    walked = next((c for c in judged.verdict.checks if c.name == "Days not learned from"),
                  None) if judged else None  # fmt: skip
    never_saw = of_look(*spent) if spent else (None, (
        "Nobody has looked at the unseen days yet. That can be done once."))  # fmt: skip
    if walked and walked.passed is False and never_saw[0] is not False:
        never_saw = False, walked.why
    if panel != "PASS":
        failed = False, "Some companies or prices are missing, and those are often the ones that "\
                        "failed."  # fmt: skip
    elif picked:
        failed = None, "You chose these shares today, knowing how they did. Nobody can say which "\
                       "ones are missing because they failed."  # fmt: skip
    else:
        failed = True, "Every company that belonged to the index on each day was in it."
    return [
        ("Days the rules never saw", *never_saw),
        ("Companies that failed are in it", *failed),
        ("Nothing from the future", True,
         "The rules gave the same answers on prices that end on the evening of the decision."),
        ("Still a gain with twice the costs", doubled > 0,
         "With charges and slippage doubled the rules still gain." if doubled > 0 else
         "With charges and slippage doubled the gain is gone."),
    ]  # fmt: skip

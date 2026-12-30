"""The five steps of the Kanchi method on one share, by the rules of `kanchi-dividend-sop`.

Nothing that a person has to read (one-time gains, a merger under way) is assumed to be fine.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from finbuzz.finance import dividends as dv
from finbuzz.services.income.judge import LATELY, NO_BALANCE, payout, per_share
from finbuzz.services.income.paper import Paper

FLOORS = {"income now": 4.0, "balanced": 3.0, "growth first": 1.5}
CLOSE = 0.20
"""So near the floor a new dividend changes the result."""
CLEAN, CAUTION, CLOSER, AGAIN, FAILS = (
    "passes", "passes with caution", "look closer", "check the dividend first", "fails",
)  # fmt: skip
ORDER = (CLEAN, CAUTION, CLOSER, AGAIN, FAILS)
MOST_OF_PROFIT, SOME_OF_PROFIT = 85, 70
MOST_OF_CASH, SOME_OF_CASH = 100, 80
PARTS = (40, 30, 30)
SAME_SECTOR = 4
ONE_TIME = {
    "not checked": "read in the annual report whether one-time gains made the profit",
    "some": "work out the profit without the one-time gains",
}
EVENTS = {
    "not checked": "look for a merger, a split-off, new shares or a change of owner",
    "large": "wait until the large event is over",
}


@dataclass
class Result:
    paper: Paper
    income: str = ""
    safety: str = ""
    verdict: str = AGAIN
    why: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    """What a person has to look up before the first purchase."""
    current: float | None = None
    usual: float | None = None
    months: int = 0
    target: float | None = None
    earnings: float | None = None
    book: float | None = None
    of_profit: float | None = None
    of_cash: float | None = None


def judge(paper: Paper, floor: float, above_usual: float, one_time: str, events: str) -> Result:
    made = Result(paper)
    if paper.paid is None:
        made.why = made.open = ["its dividends are not known"]
        return made
    yearly = dv.yearly_rate(paper.paid, paper.day)
    made.current = float(yearly) / paper.price * 100
    made.usual, made.months = dv.usual_yield(paper.paid, paper.closes, paper.day)
    if made.usual and yearly:
        made.target = float(yearly) / ((made.usual + above_usual) / 100)
    made.income = _income(made, floor)
    made.safety = _safety(made)
    _valuation(made)
    made.verdict = _together(made, one_time, events)
    return made


def _income(made: Result, floor: float) -> str:
    """Step 1: the yield of ordinary dividends, and what the company did with them."""
    paper, yearly = made.paper, list(made.paper.by_year().values())[-5:]
    if not made.current:
        made.why.append("no dividend in the last year: not paid, or the data misses it")
        return AGAIN if paper.paid else FAILS
    if (state := paper.lately()) != "fine":
        made.why.append(LATELY[state])
        if state == "cut":
            return FAILS
        made.open.append("look up the last dividends the company announced")
        return AGAIN
    if paper.odd:
        made.open.append("say whether the payments that look special are special")
    if empty := paper.empty_years():
        made.why.append(f"no dividend in {empty}: not paid, or the data misses it")
        return AGAIN
    if len(yearly) >= 3 and (dv.swing(yearly) or 0) > dv.MOST_SWING:
        made.why.append("the dividend swings from year to year, so it is no steady income")
        return FAILS
    if len(yearly) >= 2 and dv.fell(yearly[-2], yearly[-1], dv.CUT):
        made.why.append("the dividend was cut by more than 5% in the last whole year")
        return FAILS
    if len(yearly) < 3 or paper.odd:
        made.why.append("the dividend of three whole years is not clear")
        return AGAIN
    if abs(made.current - floor) <= CLOSE + 1e-9:
        made.why.append(f"the yield is so near {floor:g}% that the newest dividend decides")
        made.open.append("look up the last dividend the company announced")
        return AGAIN
    if made.current < floor:
        made.why.append(f"the yield is below {floor:g}%")
        return FAILS
    if abs(yearly[-1] / yearly[-2] - 1) <= 0.005:
        made.why.append("the dividend did not grow")
        return CLOSER
    return CLEAN


def _safety(made: Result) -> str:
    """Step 2: what is left of profit and of free cash."""
    paper = made.paper
    if paper.group != "company":
        made.open.append(NO_BALANCE[paper.group])
        return CLOSER
    out = payout(paper)
    made.of_profit, made.of_cash = out["payout"], out["payout_of_free_cash"]
    if (per_share(paper) or 0) <= 0 or made.of_profit is None:
        made.open.append("profit of the last year is negative or not known")
        return CLOSER
    if out["free_cash"] is not None and out["free_cash"] <= 0:
        made.open.append("there was no free cash in the last year")
        return CLOSER
    if made.of_cash is None:
        made.open.append("free cash of the last year is not known")
        return CLOSER
    if made.of_cash > MOST_OF_CASH or made.of_profit > MOST_OF_PROFIT:
        made.why.append("dividends take more than all free cash" if made.of_cash > MOST_OF_CASH
                        else f"dividends take more than {MOST_OF_PROFIT}% of profit")  # fmt: skip
        return FAILS
    if made.of_cash > SOME_OF_CASH or made.of_profit > SOME_OF_PROFIT:
        made.why.append("dividends take a large part of profit or of free cash")
        return CAUTION
    return CLEAN


def _valuation(made: Result) -> None:
    """Step 3 shows two ratios. The method has no fixed limit for them outside Japan."""
    worth = made.paper.worth()
    for name, base in (("earnings", "net_profit"), ("book", "equity")):
        value = made.paper.figure(base)
        if worth and value and value > 0:
            setattr(made, name, worth / value)


def _together(made: Result, one_time: str, events: str) -> str:
    """Steps 4 and 4b, and the worst of all."""
    made.open += [
        text for text in (ONE_TIME.get(one_time), EVENTS.get(events)) if text
    ]  # fmt: skip
    if FAILS in (made.income, made.safety):
        return FAILS
    if made.income == AGAIN:
        return AGAIN
    if made.target is None:
        made.open.append(f"only {made.months} of 60 months have a yield to compare with, so "
                         "there is no price to buy at")  # fmt: skip
    if CLOSER in (made.income, made.safety) or made.open:
        return CLOSER
    return made.safety

"""What each order of a test or of the practice account costs, by the rules of its own day.

The rates come from the dated rule book through `services.risk.rates`. The rule book does not reach
back for ever: an older order is counted at the oldest rates there are, and a note says so. It is
never counted as free, and the whole test is not refused for it.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from finbuzz.data.contracts import DataGap
from finbuzz.finance.charges import Bill
from finbuzz.finance.money import Number, exact
from finbuzz.quant.spec import Costs
from finbuzz.services.kit import Context
from finbuzz.services.risk.rates import (
    DEPOSITORY,
    NAMES,
    US_NAMES,
    Broker,
    Segment,
    Tariff,
    tariff,
)

DAY = timedelta(1)
NO_RULE = "no_rule_for_day"
OLDER = (
    "Charges before {day:%d %b %Y} are counted at the rates of {day:%d %b %Y}; the older rates are "
    "not in the rule book."
)


class _Period(NamedTuple):
    start: date
    end: date
    tariff: Tariff
    sold_before: Tariff
    """Without the charge of the depository."""
    notes: tuple[str, ...]


def bill(
    ctx: Context, costs: Costs, market: str, segment: Segment, side: str, price: Number,
    quantity: int, on: date, *, sold_before: bool = False,
) -> tuple[Bill, tuple[str, ...]]:  # fmt: skip
    """The charges of one order, and what must be said about them: which rates nobody checked, what
    is missing, and that older rates were not there.

    `sold_before`: shares of this name already left the account on this day. The depository takes
    its charge once a day for each name, so a second sale does not pay it again.
    """
    held = _period(ctx, costs, market, segment, on)
    used = held.sold_before if sold_before else held.tariff
    return used.bill(side, exact(price), quantity), held.notes


def _period(ctx: Context, costs: Costs, market: str, segment: Segment, on: date) -> _Period:
    """One tariff for each stretch of days with the same rules, kept as long as the run lasts."""
    broker = costs.broker.model_dump_json() if costs.broker else ""
    kept = _kept(ctx).setdefault((market, segment, broker), [])
    for held in kept:
        if held.start <= on <= held.end:
            return held
    first = first_ruled_day(ctx, market, segment)
    day = max(on, first)
    made = again = tariff(ctx, market, segment, costs.broker, None, on=day)
    if market == "IN" and segment == "delivery":
        plan = (costs.broker or Broker()).model_copy(update={"depository": Decimal(0)})
        again = tariff(ctx, market, segment, plan, None, on=day)
    if on < first:
        notes = (OLDER.format(day=first), *made.notes)
        held = _Period(date.min, first - DAY, made, again, notes)
    else:
        rules = [ctx.data.rule(name, day) for name in _names(ctx, market, segment)]
        start = max((r.start or date.min for r in rules), default=date.min)
        end = min((r.end or date.max for r in rules), default=date.max)
        held = _Period(start, end, made, again, made.notes)
    kept.append(held)
    return held


def _kept(ctx: Context) -> dict:
    return ctx.__dict__.setdefault("_tariffs_by_period", {})


def _names(ctx: Context, market: str, segment: Segment) -> list[str]:
    """The rules behind the charges. Without a rule for the depository its charge is left out and
    `tariff` says so, so it does not count here either."""
    if market == "US":
        return [*US_NAMES.values()]
    names = [*NAMES[segment].values()]
    if segment == "delivery" and _since(ctx, DEPOSITORY) is not None:
        names.append(DEPOSITORY)
    return names


def first_ruled_day(ctx: Context, market: str, segment: Segment) -> date:
    """The oldest day from which on the rule book has every rate, without a hole until today."""
    days = _kept(ctx)
    key = ("first", market, segment)
    if key not in days:
        found = []
        for name in _names(ctx, market, segment):
            if (since := _since(ctx, name)) is None:
                raise DataGap(NO_RULE, f"the rule book has no {name} for today")
            found.append(since)
        days[key] = max(found)
    return days[key]


def _since(ctx: Context, name: str) -> date | None:
    """Since when this rule is known without a hole. None: it is not known today."""
    since = None
    day: date | None = None
    while True:
        try:
            rule = ctx.data.rule(name, day)
        except DataGap as gap:
            if day is None and gap.reason_code == "unknown_rule":
                return None
            if gap.reason_code != NO_RULE:
                raise
            return since
        since = rule.start or date.min
        if rule.start is None:
            return since
        day = rule.start - DAY

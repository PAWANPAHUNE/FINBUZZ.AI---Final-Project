"""Indian tax on gains of a person living in India: one sale, then a whole financial year.

No rate stands here. `rule(name, day)` gives the value of the dated rule book. Which day decides:

    the day of the sale        rates, months, which funds count as debt funds, unlisted bonds
    the day of the purchase    whether a fund bought since 1 April 2023 is taxed like income
    the financial year         the free amount, the inflation index, losses

What is not covered is refused by name.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from typing import Literal

from finbuzz.finance.lots import VALUED, ZERO, Sold
from finbuzz.finance.money import exact

RuleOf = Callable[[str, date], object]
Term = Literal["short", "long"]
Group = Literal["equity", "other"]
Asset = Literal[
    "share", "unlisted_share", "equity_fund", "trust", "debt_fund", "gold_fund", "gold_etf",
    "foreign_fund", "mixed_fund", "gold", "gold_bond", "listed_bond", "unlisted_bond",
    "market_linked",
]  # fmt: skip
EQUITY = ("share", "equity_fund", "trust")
LISTED = ("gold_etf", "listed_bond", "gold_bond")
NOT_BEFORE_THE_CHANGE = {
    "listed_bond": "bonds", "gold_bond": "gold bonds", "unlisted_share": "shares that are not "
    "listed", "unlisted_bond": "unlisted bonds",
}  # fmt: skip
FUNDS_WITHOUT_SHARES = ("debt_fund", "gold_fund", "gold_etf", "foreign_fund")
"""Less than 35 percent in Indian shares: these fell under the wider rule of 2023 to 2025."""
CHANGED = date(2024, 7, 23)
FUNDS_CHANGED = date(2023, 4, 1)
TAXED_SINCE = date(2018, 4, 1)
INDEX_BEGINS = date(2001, 4, 1)
LIKE_INCOME = "slab"


class NotCovered(ValueError):
    """The text names what the rule book does not cover."""


# Financial years, by the year in which they begin


def year_of(day: date) -> int:
    return day.year if day.month >= 4 else day.year - 1


def first_day(year: int) -> date:
    return date(year, 4, 1)


def last_day(year: int) -> date:
    return date(year + 1, 3, 31)


def name_of(year: int) -> str:
    return f"{year}-{(year + 1) % 100:02d}"


_SPAN = re.compile(r"^(?:FY)?\s*(20\d\d)\s*[-/]\s*(?:20)?(\d\d)$", re.IGNORECASE)
_ENDS = re.compile(r"^FY\s*(?:20)?(\d\d)$", re.IGNORECASE)


def read_year(text: str) -> int:
    """2024-25, FY 2024-25 and FY25 are the year that begins in April 2024. "2024" alone could be
    either year and "AY" is the year after, so both are refused."""
    said = text.strip()
    if (found := _SPAN.match(said)) and (int(found[1]) + 1) % 100 == int(found[2]):
        return int(found[1])
    if found := _ENDS.match(said):
        return 1999 + int(found[1])
    raise ValueError("write the financial year as 2025-26, that is April 2025 to March 2026")


# One sale


@dataclass(frozen=True)
class Gain:
    asset: Asset
    term: Term
    group: Group
    """equity: the free amount of long gains is only for these."""
    rate: Fraction | None
    """Percent. None: taxed like other income."""
    amount: Fraction
    cost: Fraction = ZERO
    """The cost that the law counts."""
    by: str = "paid"
    """Where that cost comes from: paid, value_2018 or index."""
    open: str = ""
    """What is missing. The gain is then an upper limit."""
    free: bool = False


def held_longer(since: date, until: date, months: int) -> bool:
    """More than these months: a share bought on the 10th is not yet held for more than twelve
    months when it is sold on the 10th of the same month a year later."""
    year, month = divmod(since.year * 12 + since.month - 1 + months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return until > date(year, month + 1, min(since.day, last))


def years_after(day: date, years: int) -> date:
    last = calendar.monthrange(day.year + years, day.month)[1]
    return date(day.year + years, day.month, min(day.day, last))


def gain(
    asset: Asset, piece: Sold, rule: RuleOf, *, value_2018: Fraction | None = None,
    whole_life: bool = False,
) -> Gain:  # fmt: skip
    """`value_2018`: the highest price of one share on 31 January 2018, as it was on that day.
    `whole_life`: a gold bond that this person bought at issue and kept to its end."""
    term, group, rate, indexed = _manner(asset, piece.held_from, piece.sold_on, rule)
    made = Gain(asset, term, group, rate, piece.gain, piece.cost)
    if asset == "gold_bond" and piece.way == "redeemed" and (
        whole_life or free_for_everyone(piece.sold_on, rule)
    ):  # fmt: skip
        return replace(made, free=True)
    if group == "equity" and term == "long" and piece.held_from <= VALUED:
        return _old_shares(made, piece, value_2018)
    if indexed:
        cost = piece.cost * _index(piece.sold_on, rule) / _index(piece.held_from, rule)
        return replace(made, amount=piece.gain + piece.cost - cost, cost=cost, by="index")
    return made


def _manner(
    asset: Asset, bought: date, sold: date, rule: RuleOf
) -> tuple[Term, Group, Fraction | None, bool]:
    """Long or short, equity or not, the rate, and whether the cost rises with the index."""
    if sold < TAXED_SINCE:
        raise NotCovered("sales before April 2018 are not covered")
    if asset in EQUITY:
        if asset == "trust" and sold < CHANGED:
            raise NotCovered("units of a REIT or InvIT sold before 23 July 2024 are not covered")
        term: Term = _term(bought, sold, rule("tax.equity.long_term_after", sold))
        return term, "equity", _percent(rule(f"tax.equity.{term}_term", sold)), False
    if _always_like_income(asset, bought, sold, rule):
        return "short", "other", None, False
    if sold < CHANGED and asset in NOT_BEFORE_THE_CHANGE:
        raise NotCovered(f"{NOT_BEFORE_THE_CHANGE[asset]} sold before 23 July 2024 are not covered")
    term = _term(bought, sold, _months(asset, sold, rule))
    if term == "short":
        return term, "other", None, False
    return term, "other", _percent(rule("tax.other.long_term", sold)), sold < CHANGED


def _term(bought: date, sold: date, months: object) -> Term:
    return "long" if held_longer(bought, sold, int(months)) else "short"  # type: ignore[call-overload]


def _months(asset: Asset, sold: date, rule: RuleOf) -> object:
    if asset in LISTED and sold >= CHANGED:
        return rule("tax.listed.long_term_after", sold)
    if asset == "gold" and sold >= CHANGED:
        return rule("tax.gold.long_term_after", sold)
    return rule("tax.unlisted.long_term_after", sold)


def _always_like_income(asset: Asset, bought: date, sold: date, rule: RuleOf) -> bool:
    if asset == "market_linked":
        return rule("tax.market_linked_debenture", sold) == LIKE_INCOME
    if asset == "unlisted_bond" and sold >= CHANGED:
        return rule("tax.unlisted_bond", sold) == LIKE_INCOME
    if asset not in FUNDS_WITHOUT_SHARES or bought < FUNDS_CHANGED:
        return False
    # Until March 2025 every fund with few Indian shares, since then only those that hold debt.
    only_debt = str(rule("tax.specified_fund", sold)).startswith("more than 65 percent in debt")
    return asset == "debt_fund" or not only_debt


def _percent(value: object) -> Fraction:
    return Fraction(exact(value))  # type: ignore[arg-type]


def _old_shares(made: Gain, piece: Sold, value: Fraction | None) -> Gain:
    """The higher of what was paid and the lower of the value of 2018 and the sale."""
    if value is None or piece.grown is None:
        return replace(made, open="value_2018")
    then = value * piece.quantity / piece.grown
    cost = max(piece.cost, min(then, piece.proceeds))
    by = "value_2018" if cost > piece.cost else "paid"
    return replace(made, amount=piece.proceeds - piece.expenses - cost, cost=cost, by=by)


def _index(day: date, rule: RuleOf) -> Fraction:
    if day < INDEX_BEGINS:
        raise NotCovered("things bought before April 2001 need a valuation of that time")
    return _percent(rule("tax.inflation_index", day))


def free_for_everyone(day: date, rule: RuleOf) -> bool:
    """Until March 2026 nobody was taxed on a gold bond that the RBI paid back. Since then only
    who bought it at issue and kept it to the end is free."""
    return str(rule("sgb.redemption_tax_free", day)).startswith("everyone")


# One financial year


@dataclass(frozen=True)
class Loss:
    year: int
    term: Term
    amount: Fraction


@dataclass(frozen=True)
class Line:
    """All gains of one sort in the year, and what was taken off."""

    term: Term
    group: Group
    rate: Fraction | None
    gain: Fraction
    """Gains less losses of this sort. Below zero is a loss."""
    losses_now: Fraction = ZERO
    losses_old: Fraction = ZERO
    free: Fraction = ZERO

    @property
    def left(self) -> Fraction:
        return max(self.gain, ZERO) - self.losses_now - self.losses_old - self.free


@dataclass(frozen=True)
class Settled:
    lines: tuple[Line, ...]
    tax: Fraction | None
    """Before cess and surcharge. None: something is taxed at a rate nobody told."""
    free_used: Fraction
    like_income: Fraction
    """Taxed like other income."""
    carried: tuple[Loss, ...]
    lapsed: tuple[Loss, ...]


def settle(
    gains: Iterable[Gain], old: Sequence[Loss], year: int, rule: RuleOf, *,
    top_rate: Fraction | None = None, any_gain: bool = False,
) -> Settled:  # fmt: skip
    """Losses of the year, then older ones, then the free amount.

    A short loss may lower short and long gains. The law we read does not say which first, so both
    ways can be worked out: short gains before long ones, or with `any_gain` always the gain where
    the loss saves the most, which gives the lowest tax. The amounts that are carried forward are
    the same. `top_rate` is the person's own rate; without it, it counts as the highest.
    """
    lines = _sorts([g for g in gains if not g.free], top_rate)
    now = [
        Loss(year, term, -sum((x.gain for x in lines if x.term == term and x.gain < 0), ZERO))
        for term in ("long", "short")
    ]  # fmt: skip
    years = int(rule("tax.loss_carried", last_day(year)))  # type: ignore[call-overload]
    lapsed = tuple(o for o in old if o.year + years < year)
    usable = sorted((o for o in old if o.year + years >= year), key=lambda o: (o.year, o.term))
    most = _percent(rule("tax.equity.long_term_free", last_day(year)))
    order = _Order(most, Fraction(100) if top_rate is None else top_rate, any_gain)
    lines, left_now = _use(lines, now, "losses_now", order)
    lines, left_old = _use(lines, usable, "losses_old", order)
    carried = tuple(
        o for o in sorted((*left_old, *left_now), key=lambda o: (o.year, o.term))
        if o.amount and o.year + years > year
    )  # fmt: skip
    lines, used = _free(lines, most)
    like_income = sum((x.left for x in lines if x.rate is None), ZERO)
    owed = sum((x.left * x.rate / 100 for x in lines if x.rate is not None), ZERO)
    if like_income:
        owed = None if top_rate is None else owed + like_income * top_rate / 100
    return Settled(tuple(lines), owed, used, like_income, carried, lapsed)


def _sorts(gains: list[Gain], top_rate: Fraction | None) -> list[Line]:
    """One line for each sort, the dearest first."""
    sums: dict[tuple, Fraction] = {}
    for one in gains:
        key = one.term, one.group, one.rate
        sums[key] = sums.get(key, ZERO) + one.amount
    lines = [Line(*key, total) for key, total in sums.items()]
    own = Fraction(100) if top_rate is None else top_rate

    def dear(line: Line) -> tuple:
        with_free = line.group == "equity" and line.term == "long"
        return with_free, -(own if line.rate is None else line.rate)

    return sorted(lines, key=dear)


@dataclass(frozen=True)
class _Order:
    """Which gain a loss lowers first."""

    most: Fraction
    """The free amount of the year."""
    own: Fraction
    any_gain: bool

    def of(self, lines: list[Line], term: Term) -> list[tuple[int, Fraction]]:
        """The lines and how much of each, one after another. What is free anyway comes last."""
        after = _free(lines, self.most)[0]
        able = [n for n, x in enumerate(lines) if x.term == "long" or term == "short"]
        able.sort(key=lambda n: -(self.own if lines[n].rate is None else lines[n].rate))
        steps = [(n, after[n].left) for n in able] + [(n, after[n].free) for n in able]
        if self.any_gain or term == "long":
            return steps
        return sorted(steps, key=lambda step: lines[step[0]].term == "long")


def _use(
    lines: list[Line], losses: Sequence[Loss], where: str, order: _Order
) -> tuple[list[Line], list[Loss]]:
    """A long loss lowers only long gains."""
    left = []
    for loss in sorted(losses, key=lambda one: one.term):
        rest = loss.amount
        for number, most in order.of(lines, loss.term):
            line = lines[number]
            used = min(rest, most)
            changed = replace(line, **{where: getattr(line, where) + used})
            lines = [*lines[:number], changed, *lines[number + 1 :]]
            rest -= used
        left.append(replace(loss, amount=rest))
    return lines, left


def _free(lines: list[Line], most: Fraction) -> tuple[list[Line], Fraction]:
    """The free amount of long gains on shares. The dearer part of 2024-25 comes first."""
    made, left = [], most
    for line in lines:
        used = min(left, line.left) if line.group == "equity" and line.term == "long" else ZERO
        left -= used
        made.append(replace(line, free=used))
    return made, most - left

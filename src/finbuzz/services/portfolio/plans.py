"""From a book, limits and a goal to plans in whole shares, each tested again in exact decimals."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from typing import Literal

import numpy as np

from finbuzz.data.contracts import TRUSTS, DataGap
from finbuzz.finance import allocate
from finbuzz.finance.allocate import CASH, Aim, Asset, Case, Clash, Found, NoTime, Rule
from finbuzz.services.kit import CannotDo, Context, plain
from finbuzz.services.portfolio import groups, limits
from finbuzz.services.portfolio.book import HUNDRED, ZERO, Book, Position
from finbuzz.services.portfolio.content import Draft, Limit, Row, Target
from finbuzz.services.risk.common import closes
from finbuzz.services.risk.own import of_books
from finbuzz.services.risk.rates import Tariff
from finbuzz.services.saving import local_day

Goal = Literal["least_change", "targets", "even", "lowest_risk", "fewest_orders"]
SAID: dict[str, str] = {
    "least_change": "change as little as possible",
    "targets": "come nearest to your wished shares",
    "even": "spread the money evenly",
    "lowest_risk": "smallest loss in the worst weeks of the past",
    "fewest_orders": "as few orders as possible",
}
APART = 2.0
"""Two plans differ only if at least this percent of the money lies elsewhere."""
ROOM = Decimal(1)
"""Percent of everything that may stay as cash beyond what whole shares force."""
WEEKS_BACK, LEAST_WEEKS = 104, 40
MOST_ASSETS = 60
SECONDS = 8.0


@dataclass(frozen=True)
class Wish:
    limits: tuple[Limit, ...]
    targets: tuple[Target, ...] = ()
    goal: Goal | None = None
    cash_left: Decimal | None = None
    count_unknown: bool = False
    never_sell: bool = False
    keep: frozenset[str] = frozenset()
    """Symbols that are not touched."""
    new_money: Decimal = ZERO
    """Part of the cash that was just added, so it is there to be invested."""
    only_new: bool = False
    """The cash that was there before stays, unless you wish a part of cash."""
    most_each: Decimal | None = None
    """Money in one share at most: the limit that is saved under Risk limits."""


@dataclass(frozen=True)
class Made:
    goal: Goal
    found: Found
    after: Book
    charges: Decimal
    turnover: Decimal
    orders: list[dict]


@dataclass(frozen=True)
class Built:
    plans: list[Made]
    clash: list[str]
    unproven: str = ""
    """Set when the solver ran out of time, which proves nothing."""
    cash_rule: str = ""
    left_out: tuple[str, ...] = ()
    """Goals that gave the same plan or could not be tried, and why."""
    wobble: allocate.Wobble | None = None


# The case


def case(book: Book, wish: Wish, tariff: Tariff) -> Case:
    if book.unvalued:
        gone = ", ".join(sorted(p.symbol or p.name for p in book.unvalued)[:5])
        raise CannotDo(f"there is no price of {gone}. Without it no percent is known, so enter "
                       "a price and save the holdings again", "no_price")  # fmt: skip
    if not book.total:
        raise CannotDo("there is no money in it", "no_money")
    free = [p for p in book.positions if p.tradable and p.symbol not in wish.keep]
    if not free:
        raise CannotDo("nothing in it can be traded in whole shares at a market price", "no_shares")
    if len(free) > MOST_ASSETS:
        raise CannotDo(f"more than {MOST_ASSETS} shares are too many for one plan", "too_many")
    ordered = sorted(free, key=lambda p: p.key)
    assets = tuple(
        Asset(p.key, p.price, int(p.quantity), sell=not wish.never_sell) for p in ordered
    )
    mine = {p.key for p in free}
    fixed = {p.key: p.value for p in book.positions if p.key not in mine and p.value}
    rules = [r for limit in wish.limits for r in _rules(book, limit, wish.count_unknown)]
    if wish.most_each is not None:
        assets, more = _each_at_most(assets, wish.most_each, book.total)
        rules += more
    return Case(assets, fixed, book.cash, tuple(rules),
                lambda side, price, n: tariff.bill(side, price, n).total)  # fmt: skip


def _each_at_most(
    assets: tuple[Asset, ...], money: Decimal, total: Decimal
) -> tuple[tuple[Asset, ...], list[Rule]]:
    """The limit is money and a rule is a part of everything. Charges only make everything smaller,
    so the part never lets more through than the money. What is above it and may not be sold stays
    as it is, and no more of it is bought."""
    said = f"each share at most {limits.money(money, 'INR')}, your limit under Risk limits"
    kept, rules = [], []
    for a in assets:
        above = a.price * a.now >= money
        kept.append(replace(a, buy=False) if above and not a.sell else a)
        if money < total and not (above and not a.sell):
            rules.append(Rule(said, frozenset({a.key}), HUNDRED * money / total))
    return tuple(kept), rules


def _rules(book: Book, limit: Limit, unknown: bool) -> list[Rule]:
    """The same parts that the test of the limits uses. `unknown`: what may count counts."""
    said, most, least = limits.label(limit), limit.most, limit.least
    if limit.what == "number_of_holdings":
        members = frozenset(p.key for p in book.positions if not p.why)
        return [Rule(said, members, most, least, count=True)]
    if limit.what == "symbol" and least and limit.name.upper() not in book.by_symbol():
        raise CannotDo(f"{limit.name.upper()} should be in it, so name it among the shares",
                       "no_share")  # fmt: skip
    made = []
    for part in limits.counted(book, limit):
        sure = frozenset(p.key for p in part.sure)
        may = sure | {p.key for p in part.maybe} if unknown else sure
        made += [Rule(said, may, most, None)] if most is not None else []
        made += [Rule(said, sure, None, least)] if least is not None else []
    return made


def aims(book: Book, wish: Wish, goal: Goal, made: Case) -> tuple[Aim, ...]:
    if goal == "even":
        fixed = HUNDRED * sum(made.fixed.values(), ZERO) / made.total
        stays = HUNDRED * stays_as_cash(wish, made.cash) / made.total
        left = wish.cash_left if wish.cash_left is not None else wished_cash(wish) or stays
        each = (HUNDRED - fixed - left) / len(made.assets)
        return tuple(Aim(frozenset({a.key}), max(each, ZERO)) for a in made.assets)
    if goal != "targets":
        return ()
    named = [(members(book, t), t.percent) for t in wish.targets]
    return (*(Aim(who, percent) for who, percent in named), *_as_now(wish, made, named))


def _as_now(wish: Wish, made: Case, named: list[tuple[frozenset[str], Decimal]]) -> list[Aim]:
    """A wish names a part and not the shares that pay for it. So each share inside a wished group,
    and each share that no wish names, keeps its size beside the others. Without this, one could be
    sold out for all of them and another one doubled."""
    now = {a.key: a.price * a.now for a in made.assets}
    taken = frozenset().union(*(who for who, _ in named))
    cash = ZERO if CASH in taken else made.cash - wish.new_money
    fixed = sum((v for k, v in made.fixed.items() if k not in taken), ZERO)
    rest = HUNDRED - sum((p for _, p in named), ZERO) - HUNDRED * (cash + fixed) / made.total
    groups = [(who & now.keys(), p) for who, p in named if len(who & now.keys()) > 1]
    groups.append((now.keys() - taken, max(rest, ZERO)))
    aims_ = []
    for who, percent in groups:
        if held := sum((now[k] for k in who), ZERO):
            aims_ += [Aim(frozenset({k}), percent * now[k] / held) for k in sorted(who)]
    return aims_


def members(book: Book, target: Target) -> frozenset[str]:
    if target.what == "cash":
        return frozenset({CASH})
    if target.what == "symbol":
        found = frozenset(p.key for p in book.positions
                          if not p.why and p.symbol == target.name.upper())  # fmt: skip
    elif target.what == "kind":
        wanted = target.name.casefold()
        kinds = (wanted, *TRUSTS) if wanted == "trust" else (wanted,)
        found = frozenset(p.key for p in book.positions if p.kind in kinds)
    else:
        group = groups.find(target.name)
        found = frozenset(p.key for p in book.positions if groups.belongs(group, p)[0] == "yes")
    if not found and target.percent:
        raise CannotDo(f"nothing in it counts as {target.name}, so name a share for it among the "
                       "shares", "no_share")  # fmt: skip
    return found


# Building


def build(ctx: Context, book: Book, wish: Wish, tariff: Tariff) -> Built:
    made = case(book, wish, tariff)
    try:
        made, said = _with_cash_rule(book, made, wish)
    except Clash as stop:
        return Built([], stop.labels)
    except NoTime as stop:
        return Built([], [], str(stop))
    weeks, why_not = _weeks(ctx, made, book.market)
    first = wish.goal or _usual(book, wish)
    if first == "lowest_risk" and weeks is None:
        raise CannotDo(f"the risk cannot be measured: {why_not}", "no_prices")
    if first == "targets" and not wish.targets:
        raise CannotDo("no wished shares are saved or entered", "no_targets")
    plans: list[Made] = []
    gone: list[str] = []
    for goal in (first, *(g for g in SAID if g != first)):
        if len(plans) == 3:
            break
        if (goal == "targets" and not wish.targets) or (goal == "lowest_risk" and weeks is None):
            if goal == "lowest_risk":
                gone.append(f"{SAID[goal]}: {why_not}")
            continue
        try:
            plan = _one(book, made, wish, goal, weeks)
        except NoTime as stop:
            if goal == first:
                return Built([], [], str(stop), said)
            gone.append(f"{SAID[goal]}: {stop}")
            continue
        except Clash as stop:
            # Charges leave no plan that holds to the last paisa.
            return Built([], stop.labels, "", said)
        if any(apart(plan.after, p.after) < APART for p in plans):
            gone.append(f"{SAID[goal]}: it gives nearly the same plan as another goal")
            continue
        plans.append(plan)
    return Built(plans, [], "", said, tuple(gone), _wobble(book, made, wish, first, weeks))


def _usual(book: Book, wish: Wish) -> Goal:
    if wish.targets:
        return "targets"
    return "least_change" if any(p.quantity > 0 for p in book.positions) else "even"


def wished_cash(wish: Wish) -> Decimal | None:
    return next((t.percent for t in wish.targets if t.what == "cash"), None)


def stays_as_cash(wish: Wish, cash: Decimal) -> Decimal:
    return cash - wish.new_money if wish.only_new and wished_cash(wish) is None else ZERO


def _with_cash_rule(book: Book, made: Case, wish: Wish) -> tuple[Case, str]:
    """The money stays at work: no more cash than now, than you wish, or than must be."""
    if stays := stays_as_cash(wish, made.cash):
        kept = Rule("cash: what was there before stays", frozenset({CASH}),
                    least=HUNDRED * stays / made.total)  # fmt: skip
        made = replace(made, rules=(*made.rules, kept))
    if wish.cash_left is not None:
        said = f"cash: at most {wish.cash_left.normalize():f}%"
        most = wish.cash_left
    else:
        least = allocate.solve(made, "targets", aims=[Aim(frozenset({CASH}), ZERO)],
                               seconds=SECONDS / 2)  # fmt: skip
        forced = HUNDRED * Decimal(str(least.value)) / made.total
        now, wished = HUNDRED * (made.cash - wish.new_money) / made.total, wished_cash(wish)
        if wished is not None:
            # On the way to the wished shares, more cash than wished is no reason to keep it.
            to_it = (wish.goal or _usual(book, wish)) == "targets"
            now = wished if to_it else max(now, wished)
        most = min(round(max(forced, now) + ROOM, 2), HUNDRED)
        said = f"cash: at most {most:f}%, set by Finbuzz so that the money stays invested"
    rule = Rule(said, frozenset({CASH}), most)
    return replace(made, rules=(*made.rules, rule)), said


def _one(
    book: Book, made: Case, wish: Wish, goal: Goal, weeks: np.ndarray | None
) -> Made:  # fmt: skip
    found = allocate.solve(
        made, "targets" if goal == "even" else goal, aims=aims(book, wish, goal, made),
        weeks=weeks, seconds=SECONDS,
    )  # fmt: skip
    held = allocate.settle(made, found.quantities)
    after = book.holding({k: Decimal(n) for k, n in found.quantities.items()}, held.cash)
    # The last word: exact decimals, by the same test that the user sees.
    wrong = [c.label for c in limits.check(after, wish.limits) if c.status == "broken"]
    if wrong or held.cash < 0:
        raise RuntimeError(f"a plan broke {wrong or 'the money there is'}")
    orders = []
    for asset in made.assets:
        step = found.quantities[asset.key] - asset.now
        if step:
            side = "buy" if step > 0 else "sell"
            orders.append({
                "symbol": asset.key, "side": side, "quantity": abs(step), "price": asset.price,
                "value": asset.price * abs(step),
                "charges": made.charge(side, asset.price, abs(step)),
            })  # fmt: skip
    orders.sort(key=lambda o: (o["side"] == "buy", o["symbol"]))
    return Made(goal, found, after, held.charges, held.turnover, orders)


def apart(one: Book, two: Book) -> float:
    """Percent of the money that lies somewhere else."""

    def parts(book: Book) -> dict[str, Decimal]:
        found = {p.key: book.percent(p.value) or ZERO for p in book.positions}
        return found | {CASH: book.percent(book.cash) or ZERO}

    a, b = parts(one), parts(two)
    return float(sum((abs(a.get(k, ZERO) - b.get(k, ZERO)) for k in a.keys() | b.keys()), ZERO)) / 2


def _weeks(ctx: Context, made: Case, market: str) -> tuple[np.ndarray | None, str]:
    """Weekly changes of the last two years, in the order of the assets."""
    keys = [a.key for a in made.assets]
    start = local_day(market) - timedelta(weeks=WEEKS_BACK + 1)
    try:
        table, missing = closes(ctx, keys, start, None, market)
    except DataGap as gap:
        return None, gap.reason
    if missing:
        return None, f"no past prices of {', '.join(sorted(missing))}"
    changes = table[keys].resample("W-FRI").last().pct_change(fill_method=None).dropna()
    if len(changes) < LEAST_WEEKS:
        return None, f"only {len(changes)} weeks in which all of them had prices"
    return changes.to_numpy(), ""


def _wobble(
    book: Book, made: Case, wish: Wish, goal: Goal, weeks: np.ndarray | None
) -> allocate.Wobble | None:  # fmt: skip
    if weeks is None:
        return None
    return allocate.wobble(
        made, "targets" if goal == "even" else goal, aims=aims(book, wish, goal, made), weeks=weeks
    )


# What is saved


def draft(ctx: Context, book: Book, plan: Made, wish: Wish) -> Draft:
    """The plan as a portfolio that can be saved. The rights of every source go along."""
    old = {p.key: p for p in book.positions}
    return Draft(
        market=book.market, plan=True, limits=list(wish.limits),
        # Exact, but without an exponent: 0E-13 is no amount that a person can say yes to.
        cash=Decimal(f"{plan.after.cash.normalize():f}"),
        targets=list(wish.targets), as_of=book.as_of, unused=list(book.unused),
        rows=[_row(old[p.key], p) for p in plan.after.positions],
        notes=[f"A plan to {SAID[plan.goal]}. It is not what you own, and nothing was ordered."],
        sources=[plain(s.model_dump(mode="json")) for s in ctx.sources.values()],
    )  # fmt: skip


def _row(old: Position, new: Position) -> Row:
    cost, more = old.average_cost, new.quantity - old.quantity
    if more > 0:
        known = cost is not None or old.quantity == 0
        cost = (old.quantity * (cost or ZERO) + more * new.price) / new.quantity if known else None
    return Row(
        symbol=new.symbol, name=new.name, quantity=new.quantity, average_cost=cost, kind=new.kind,
        sector=new.said, account=new.accounts[0][:40] if new.accounts else "", why=new.why,
        price=None if new.live else new.price, price_day=None if new.live else new.price_day,
    )  # fmt: skip


def as_data(ctx: Context, book: Book, built: Built, wish: Wish) -> dict:
    """Plain JSON, for the saved step and for other steps of a workflow."""
    if not built.plans:
        return {"clash": built.clash, "unproven": built.unproven, "cash_rule": built.cash_rule}
    return plain({
        "built_from": dict(book.versions),
        "clash": [], "unproven": "", "cash_rule": built.cash_rule, "left_out": built.left_out,
        "wobble": built.wobble and vars(built.wobble), "plans": [_plan(ctx, book, p, wish)
                                                                 for p in built.plans],
    })  # fmt: skip


def _plan(ctx: Context, book: Book, plan: Made, wish: Wish) -> dict:
    account = of_books(ctx, plan.after)
    return {
        "goal": plan.goal, "said": SAID[plan.goal], "orders": plan.orders,
        "charges": plan.charges, "turnover": plan.turnover, "proven": plan.found.proven,
        "gap": round(plan.found.gap, 2), "value": round(plan.found.value, 2),
        "limits": checks(plan.after, wish.limits),
        "account": list(account.notes), "account_limit": account.state,
        "shares": {p.key: plan.after.percent(p.value) for p in plan.after.positions}
        | {CASH: plan.after.percent(plan.after.cash)},
        "draft": draft(ctx, book, plan, wish).model_dump(mode="json"),
    }  # fmt: skip


def checks(book: Book, wanted: Iterable[Limit]) -> list[dict]:
    return [
        {
            "label": c.label,
            "status": c.status,
            "known": c.known,
            "worst": c.worst,
            "why": c.why,
            "counts": limits.counts_holdings(c.limit),
        }
        for c in limits.check(book, wanted)
    ]


def holdings_of(plan: dict, prices: dict[str, str]) -> Sequence[dict]:
    """For the risk service. Only what trades at a market price."""
    return [{"symbol": r["symbol"], "quantity": r["quantity"], "price": prices[r["symbol"]]}
            for r in plan["draft"]["rows"] if r["symbol"] in prices and not r["why"]]  # fmt: skip

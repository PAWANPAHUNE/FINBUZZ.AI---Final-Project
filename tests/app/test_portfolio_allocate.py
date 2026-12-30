"""The optimiser against trying every number of shares, on small made-up cases."""

from __future__ import annotations

import random
from decimal import Decimal as D

import numpy as np
import pytest

from finbuzz.finance import allocate
from finbuzz.finance.allocate import CASH, Aim, Asset, Case, Clash, Rule, solve
from finbuzz.finance.charges import Plan, Rates, india

RATES = Rates(stt_buy="0.1", stt_sell="0.1", exchange="0.00297", sebi="0.0001", stamp_buy="0.015",
              gst="18", dp="13.5")  # fmt: skip


def _bill(side: str, price: D, quantity: int) -> D:
    return india("delivery", side, price, quantity, RATES, Plan(percent="0.1", most=20)).total


def _free(side: str, price: D, quantity: int) -> D:
    return D(0)


def _rule(label: str, *members: str, most=None, least=None, count=False) -> Rule:
    exact = [None if v is None else D(str(v)) for v in (most, least)]
    return Rule(label, frozenset(members), exact[0], exact[1], count)


def _case(rng: random.Random, charge=_bill) -> Case:
    names = ["A", "B", "C"][: rng.choice([2, 3])]
    most = 24 if len(names) == 2 else 7
    assets = tuple(
        Asset(n, D(str(rng.choice([710.5, 905, 1333.35, 2710]))), rng.randint(0, most))
        for n in names
    )
    fixed = {"F": D(rng.choice([0, 5000]))}
    cash = D(rng.choice([0, 3000, 12000]))
    rules = [_rule("a", names[0], most=rng.choice([30, 45, 60])),
             _rule("pair", *names[:2], most=rng.choice([70, 85, 100])),
             _rule("cash", CASH, most=rng.choice([20, 40, 60]))]  # fmt: skip
    if rng.random() < 0.4:
        rules.append(_rule("b", names[1], least=rng.choice([5, 15])))
    if rng.random() < 0.3:
        rules.append(_rule("few", *names, most=2, count=True))
    return Case(assets, fixed, cash, tuple(rules), charge)


def _every(case: Case, goal: str, aims, weeks) -> float | None:
    """The best value of all, by trying every number of shares. In whole paise, so it is exact."""
    total = int(case.total * 100)
    price = [int(a.price * 100) for a in case.assets]
    sizes = [np.arange(total // p + 1) for p in price]
    grid = [g.ravel() for g in np.meshgrid(*sizes, indexing="ij")]
    fits = sum(p * q for p, q in zip(price, grid, strict=True)) <= total
    grid = [g[fits] for g in grid]
    cash, change, orders, spent = np.full(len(grid[0]), int(case.cash * 100)), 0, 0, 0
    worth = {}
    for a, p, held, size in zip(case.assets, price, grid, sizes, strict=True):
        bills = np.array(
            [
                0
                if n == a.now
                else int(
                    100 * case.charge("buy" if n > a.now else "sell", a.price, abs(int(n) - a.now))
                )
                for n in size
            ]
        )
        cash = cash - (held - a.now) * p - bills[held]
        spent = spent + (held - a.now) * p
        worth[a.key] = held * p
        change, orders = change + abs(held - a.now) * p, orders + (held != a.now)
    worth |= {k: np.full(len(cash), int(v * 100)) for k, v in case.fixed.items()} | {CASH: cash}
    whole, good = sum(worth.values()), cash >= 0
    for rule in case.rules:
        if rule.count:
            amount, base = sum((worth[m] > 0).astype(int) for m in rule.members), 1
        else:
            amount, base = 100 * sum(worth[m] for m in rule.members), whole
        good &= True if rule.most is None else amount <= int(rule.most) * base
        good &= True if rule.least is None else amount >= int(rule.least) * base
    if not good.any():
        return None
    if goal == "least_change":
        return change[good].min() / 100
    if goal == "fewest_orders":
        return float(orders[good].min())
    if goal == "targets":
        # Wishes are measured before charges.
        worth[CASH] = int(case.cash * 100) - spent
        off = sum(abs(100 * sum(worth[m] for m in x.members) - int(x.percent) * total)
                  for x in aims)  # fmt: skip
        return off[good].min() / 10_000
    money = np.stack([worth[a.key][good] for a in case.assets], axis=1) / 100
    count = max(1, int(np.ceil(len(weeks) * 0.1)))
    worst = [np.sort(part @ -weeks.T, axis=1)[:, -count:].mean(axis=1).min()
             for part in np.array_split(money, len(money) // 20_000 + 1)]  # fmt: skip
    return float(min(worst))


@pytest.mark.parametrize("goal", ["least_change", "targets", "lowest_risk", "fewest_orders"])
def test_no_better_plan_exists_and_no_limit_is_broken(goal) -> None:
    rng = random.Random(f"made up {goal}")
    solved = proven = 0
    for _ in range(25):
        case = _case(rng, rng.choice([_bill, _bill, _free]))
        weeks = np.array([[rng.gauss(0.002, 0.03 + 0.01 * i) for i in range(len(case.assets))]
                          for _ in range(20)])  # fmt: skip
        aims = (Aim(frozenset({"A"}), D(20)), Aim(frozenset({"B"}), D(35)),
                Aim(frozenset({CASH}), D(10)))  # fmt: skip
        best = _every(case, goal, aims, weeks)
        try:
            found = solve(case, goal, aims=aims, weeks=weeks)
        except Clash:
            assert best is None
            continue
        assert best is not None
        assert allocate.broken(case, allocate.settle(case, found.quantities)) == []
        slack = 1e-6 * float(case.total)
        assert found.bound <= best + slack, "the bound is no bound"
        assert best <= found.value + slack, "the test itself is wrong"
        assert found.value - found.bound <= found.gap + slack
        # No plan is better than what was found, except by less than the stated gap.
        assert found.value <= best + found.gap + slack
        if found.proven:
            assert found.value == pytest.approx(best, abs=slack)
        solved, proven = solved + 1, proven + found.proven
    assert solved >= 12 and proven >= 0.8 * solved, (solved, proven)


def test_charges_are_paid_from_the_same_money() -> None:
    case = Case((Asset("A", D(100), 0),), {}, D(1000), (_rule("cash", CASH, most=10),), _bill)
    found = solve(case, "least_change")
    held = allocate.settle(case, found.quantities)
    assert found.quantities["A"] == 9 and held.cash == 100 - _bill("buy", D(100), 9)


def test_it_names_the_limits_that_clash_and_only_those() -> None:
    assets = (Asset("A", D(100), 5), Asset("B", D(50), 5))
    rules = (_rule("A at most 30%", "A", most=30), _rule("B at most 40%", "B", most=40),
             _rule("cash at most 10%", CASH, most=10), _rule("both at most 100%", "A", "B",
                                                            most=100))  # fmt: skip
    with pytest.raises(Clash) as stop:
        solve(Case(assets, {}, D(100), rules, _bill), "least_change")
    assert set(stop.value.labels) == {"A at most 30%", "B at most 40%", "cash at most 10%"}


def test_a_fixed_holding_is_never_traded_and_counts() -> None:
    rules = (_rule("group at most 50%", "A", "F", most=50),)
    case = Case((Asset("A", D(100), 60),), {"F": D(4000)}, D(0), rules, _free)
    found = solve(case, "least_change")
    assert found.quantities["A"] == 10
    with pytest.raises(Clash):
        solve(Case(case.assets, {"F": D(9000)}, D(0), rules, _free), "least_change")


def test_a_share_that_may_not_be_bought_or_sold_stays() -> None:
    assets = (Asset("A", D(100), 60, sell=False), Asset("B", D(100), 0, buy=False),
              Asset("C", D(100), 0))  # fmt: skip
    aims = (Aim(frozenset({"A"}), D(20)), Aim(frozenset({"B"}), D(40)), Aim(frozenset({"C"}),
                                                                           D(40)))  # fmt: skip
    found = solve(Case(assets, {}, D(4000), (), _free), "targets", aims=aims)
    assert found.quantities["A"] == 60 and found.quantities["B"] == 0


def test_forty_shares_are_solved_in_seconds() -> None:
    rng = random.Random(4)
    assets = tuple(Asset(f"S{n}", D(str(round(rng.uniform(80, 5000), 2))), rng.randint(0, 40))
                   for n in range(40))  # fmt: skip
    rules = [_rule(f"{a.key}", a.key, most=8) for a in assets]
    rules.append(_rule("banks", *(f"S{n}" for n in range(10)), most=20))
    case = Case(assets, {"FUND": D(50000)}, D(100000), tuple(rules), _bill)
    weeks = np.array([[rng.gauss(0.002, 0.03) for _ in assets] for _ in range(104)])
    aims = tuple(Aim(frozenset({a.key}), D("2.5")) for a in assets)
    for goal in ("least_change", "targets", "lowest_risk", "fewest_orders"):
        found = solve(case, goal, aims=aims, weeks=weeks, seconds=5)
        assert allocate.broken(case, allocate.settle(case, found.quantities)) == []
        assert found.seconds < 15, goal
        assert found.gap <= 0.02 * float(case.total) or goal == "fewest_orders", (goal, found.gap)

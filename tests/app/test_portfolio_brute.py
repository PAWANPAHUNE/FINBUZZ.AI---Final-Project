"""The solver against every possible plan, on cases small enough to try them all."""

from __future__ import annotations

import random
from decimal import ROUND_HALF_UP
from decimal import Decimal as D
from itertools import product

import numpy as np
import pytest

from finbuzz.finance import allocate as al

MOST_PLANS = 8000


def _charge(side: str, price: D, count: int) -> D:
    value = price * count
    broker = min(D(20), (value * D("0.025")).quantize(D("0.01")))
    tax = (value * D("0.001")).quantize(D(1), ROUND_HALF_UP)
    return broker + tax + (D("18.5") if side == "sell" else D(0))


def _case(rng: random.Random) -> al.Case:
    """Up to three shares with a cap on each, a cap on cash and a limit on their number."""
    keys = "ABC"[: rng.choice((2, 3))]
    assets = tuple(al.Asset(k, D(rng.randint(400, 3000)), rng.randint(0, 6)) for k in keys)
    rules = [al.Rule(f"one {k}", frozenset({k}), D(rng.choice((40, 50, 60, 100)))) for k in keys]
    rules.append(al.Rule("cash", frozenset({al.CASH}), D(rng.choice((10, 25, 60)))))
    least, most = rng.choice(((None, 2), (2, None), (1, 2), (None, 1), (3, 3)))
    rules.append(al.Rule("number", frozenset(keys), most and D(most), least and D(least),
                         count=True))  # fmt: skip
    return al.Case(assets, {}, D(rng.randint(500, 9000)), tuple(rules), _charge)


def _every_plan(case: al.Case) -> list[dict[str, int]]:
    ranges = [range(int(case.total / a.price) + 1) for a in case.assets]
    if np.prod([len(r) for r in ranges]) > MOST_PLANS:
        return []
    plans = (dict(zip((a.key for a in case.assets), q, strict=True)) for q in product(*ranges))
    return [q for q in plans if not al.broken(case, al.settle(case, q))]


@pytest.mark.parametrize("goal", ["lowest_risk", "fewest_orders", "least_change"])
def test_no_plan_of_all_of_them_is_better_than_the_solver_says(goal) -> None:
    rng, noise = random.Random(23), np.random.default_rng(23)
    solved = clashes = 0
    for number in range(45):
        case = _case(rng)
        weeks = noise.normal(0.001, 0.03, (40, len(case.assets)))
        if np.prod([int(case.total / a.price) + 1 for a in case.assets]) > MOST_PLANS:
            continue

        def value(plan, case=case, weeks=weeks) -> float:
            return al.measure(case, al.settle(case, plan), plan, goal, (), weeks)

        best = min(map(value, _every_plan(case)), default=None)
        try:
            found = al.solve(case, goal, weeks=weeks, seconds=3)
        except al.NoTime:
            continue
        except al.Clash:
            assert best is None, f"case {number}: a plan exists"
            clashes += 1
            continue
        assert best is not None and not al.broken(case, al.settle(case, found.quantities)), number
        got, near = value(found.quantities), 1e-6 * float(case.total)
        assert found.bound <= best + near, f"case {number}: the bound is above the best plan"
        assert got - best <= found.gap + near, f"case {number}: the gap is told too small"
        if found.proven:
            assert got <= best + near, f"case {number}: called the best, and is not"
        solved += 1
    assert solved >= 10 and clashes >= 1, (solved, clashes)


def test_there_is_no_plan_for_no_money() -> None:
    case = al.Case((al.Asset("A", D(100)),), {}, D(0), (), _charge)
    with pytest.raises(ValueError, match="no money"):
        al.solve(case, "least_change")


def test_less_money_than_one_share_leaves_the_cash() -> None:
    case = al.Case((al.Asset("A", D(100)),), {}, D(50), (), _charge)
    assert al.solve(case, "least_change").quantities == {"A": 0}

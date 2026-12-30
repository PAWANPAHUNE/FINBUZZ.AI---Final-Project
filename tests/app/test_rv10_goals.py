"""Review of part 10: goals and retirement against a second simulation of our own."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from finbuzz.services.goals import schemes

from .fake_data import FakeData
from .service_help import run_capability

D = date


def facts(run):
    r = run["result"]
    p = r["payload"]
    if not p:
        return {"status": r["status"], "reason": run["reason"]}
    return {f["label"]: f["value"] for f in p["facts"]} | {
        "status": r["status"],
        "headline": p["headline"],
        "notes": " ".join(p["notes"]),
        "t": {t["title"]: t["rows"] for t in p["tables"]},
    }


def futures(months, grow, swing, n=40000, seed=99):
    z = np.random.default_rng(seed).standard_normal((n, months))
    return np.exp(np.log(1 + grow) / 12 + swing / np.sqrt(12) * z)


def chance(pay, months, target, saved, grow, swing, step=0.0):
    """Month by month: pay at the start, then grow."""
    f = futures(months, grow, swing)
    pot = np.full(len(f), float(saved))
    for m in range(months):
        pot = (pot + pay * (1 + step) ** (m // 12)) * f[:, m]
    return float((pot >= target).mean())


def test_one_goal(db, founder):
    got = facts(
        run_capability(
            db,
            founder,
            "goals.plan",
            {"goals": "House, 25,00,000, 6, 4,00,000", "step_up": 10},
            data=FakeData(),
        )
    )
    need = got["Needed each month for all goals"]
    c = chance(need, 72, 2_500_000 * 1.06**6, 400_000, 0.09, 0.12, 0.10)
    assert abs(c - 0.80) < 0.02


def test_two_goals_share_money(db, founder):
    """My own rule: every payment is invested, the car is paid out of it when it is due, and what
    is left, with all that is paid later, is there for the house."""
    got = facts(
        run_capability(
            db,
            founder,
            "goals.plan",
            {"goals": "Car, 800000, 3\nHouse, 3000000, 8", "can_pay": 60000},
            data=FakeData(),
        )
    )
    need = got["Needed each month for all goals"]
    f = futures(96, 0.09, 0.12)
    t1, t2 = 800_000 * 1.06**3, 3_000_000 * 1.06**8
    pot = np.zeros(len(f))
    for month in range(96):
        pot = (pot + need) * f[:, month]
        if month == 35:
            car = pot >= t1
            pot = pot - np.where(car, t1, 0)
    assert car.mean() > 0.79
    assert abs((pot >= t2).mean() - 0.8) < 0.02


def test_goal_out_of_reach(db, founder):
    got = facts(
        run_capability(
            db,
            founder,
            "goals.plan",
            {"goals": "Yacht, 10 crore, 1", "can_pay": 5000},
            data=FakeData(),
        )
    )
    assert "cannot be reached" in got["headline"] and got["status"] == "partial"


def test_retirement(db, founder):
    got = facts(
        run_capability(
            db,
            founder,
            "goals.retire",
            {
                "age": 40,
                "stop_at": 58,
                "live_to": 88,
                "spending": 50000,
                "saved": 3000000,
                "can_pay": 60000,
                "step_up": 5,
                "other_income": 10000,
                "needs": "Wedding, 2000000, 50",
            },
            data=FakeData(),
        )
    )
    n = 30000
    w, a = 18 * 12, 30 * 12
    rng = np.random.default_rng(5)
    pot = np.full(n, 3_000_000.0)
    alive = np.ones(n, bool)
    for m in range(w + a):
        g, s = (0.09, 0.12) if m < w else (0.07, 0.06)
        if m >= w:  # spending at the start of each month after work
            pot -= 40_000 * 1.06 ** (m / 12)
            alive &= pot >= 0
        if m == 120:
            pot -= 2_000_000 * 1.06**10
            alive &= pot >= 0
        pay = 60_000 * 1.05 ** (m // 12) if m < w else 0
        pot = (pot + pay) * np.exp(np.log(1 + g) / 12 + s / np.sqrt(12) * rng.standard_normal(n))
    assert abs(got["Lasts in"] / 100 - alive.mean()) < 0.025


@pytest.mark.parametrize("today", [D(2026, 12, 25), D(2027, 3, 10)])
def test_ppf_and_epf_by_hand(db, founder, monkeypatch, today):
    monkeypatch.setattr(schemes, "local_day", lambda m: today)
    got = facts(
        run_capability(
            db,
            founder,
            "goals.schemes",
            {
                "years": 3,
                "ppf_balance": 500000,
                "ppf_yearly": 150000,
                "epf_balance": 400000,
                "epf_pay": 60000,
                "ppf_rate": 7.1,
                "epf_rate": 8.25,
            },
            data=FakeData(today=today),
        )
    )

    # own walk
    def walk(bal, rate, put_of):
        y, m = (today.year + today.month // 12, today.month % 12 + 1)
        earned = bal * rate / 1200 * ((today.month - 4) % 12 + 1)
        if today.month == 3:
            bal, earned = bal + earned, 0.0
        for _ in range(36):
            before, after = put_of(m)
            bal += before
            earned += bal * rate / 1200
            bal += after
            if m == 3:
                bal, earned = bal + earned, 0.0
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        return bal + earned

    ceiling = 25000 if today >= D(2026, 9, 17) else 15000
    each = ceiling * 0.24 - ceiling * 0.0833
    ppf = walk(500000, 7.1, lambda m: (150000 if m == 4 else 0, 0))
    epf = walk(400000, 8.25, lambda m: (0, each))
    assert abs(got["PPF at the end"] - ppf) < 2
    assert abs(got["EPF at the end"] - epf) < 2


BASE = {
    "income": 200000,
    "spending": 60000,
    "at_hand": 1200000,
    "loan_payments": 0,
    "loans_left": 0,
    "relying": 3,
    "life_cover": 0,
    "health_cover": 1000000,
}


def test_health_first_line_hides_that_life_cover_is_not_known(db, founder):
    got = facts(run_capability(db, founder, "goals.health", BASE, data=FakeData()))
    assert "No point stands out" not in got["headline"]

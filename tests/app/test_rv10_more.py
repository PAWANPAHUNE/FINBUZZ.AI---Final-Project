"""Review of part 10: funds, gold, options, futures, two answers to one question."""

# ruff: noqa: F811
from __future__ import annotations

import math
from datetime import date
from uuid import uuid4

import pytest

from finbuzz.finance import spreads
from finbuzz.finance.spreads import Market, Part

from .fake_data import FakeData, weekdays
from .service_help import run_capability

D = date
TODAY = D(2026, 12, 25)
MODULES = (
    "tax.view",
    "funds.returns",
    "funds.plans",
    "funds.gold",
    "funds.etf",
    "funds.mine",
    "funds.metal",
    "income.compare",
    "income.plan",
    "income.trusts",
    "income.bonds",
    "options.strategy",
    "options.expiry",
    "options.protect",
    "options.hedge",
    "options.premium",
    "options.currency",
    "options.board",
    "options.volatility",
    "positioning.size",
    "risk.size",
    "goals.common",
    "goals.schemes",
    "goals.worth",
)


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    import importlib

    for m in MODULES:
        mod = importlib.import_module(f"finbuzz.services.{m}")
        if hasattr(mod, "local_day"):
            monkeypatch.setattr(mod, "local_day", lambda market: TODAY)


def facts(run):
    r = run["result"]
    p = r["payload"]
    if not p:
        return {
            "status": r["status"],
            "why": r["reason_code"],
            "headline": "",
            "reason": run["reason"],
            "notes": "",
            "t": {},
        }
    return {f["label"]: f["value"] for f in p["facts"]} | {
        "status": r["status"],
        "why": r["reason_code"],
        "headline": p["headline"],
        "reason": "",
        "notes": " ".join(p["notes"]),
        "t": {t["title"]: t["rows"] for t in p["tables"]},
    }


def data():
    return FakeData(today=TODAY)


# Position limits


def saved(db, user, percent, account=1_000_000):
    from finbuzz.services.risk import limits

    with db.space(user.tenant_id) as conn:
        limits._put(
            conn,
            str(uuid4()),
            limits.RiskLimits(account=account, risk_per_trade=percent, most_position=100),
        )


@pytest.mark.parametrize("percent", [2, 0.5])
def test_two_sizes_for_one_future(db, founder, percent):
    """The box is left empty in both services, the saved limit is the same."""
    given = {"entry": 24000, "stop": 23800, "account": 5_000_000}
    saved(db, founder, percent, 5_000_000)
    one = facts(
        run_capability(
            db, founder, "positioning.futures_size", {"contract": "nifty50", **given}, data=data()
        )
    )
    two = facts(
        run_capability(db, founder, "risk.futures_size", {"lot_size": 65, **given}, data=data())
    )
    assert one["Contracts"] == two["Contracts"]


# Funds


def test_dated_cash_flows(db, founder):
    fake = data()
    days = weekdays(D(2020, 1, 1), 1822)
    vals = [100 * math.exp(0.0004 * i + 0.08 * math.sin(i / 90)) for i in range(len(days))]
    fake._navs["900001"] = []
    fake.fund("900001", vals, D(2020, 1, 1))
    fake.share(
        "900001", kind="fund", name="Alpha Fund - Direct Plan - Growth", start=D(2020, 1, 1), days=5
    )
    got = facts(
        run_capability(
            db,
            founder,
            "funds.returns",
            {"fund": "900001", "start": "2021-02-01", "monthly": 5000},
            data=fake,
        )
    )
    # own walk
    line = {d: v for d, v in zip(days, vals, strict=False) if D(2021, 2, 1) <= d <= TODAY}
    ds = sorted(line)
    last = ds[-1]
    flows, units, y, m = [], 0.0, 2021, 2
    while True:
        want = D(y, m, 1)
        on = next((d for d in ds if d >= want), None)
        if on is None or on >= last:
            break
        units += 5000 / line[on]
        flows.append((on, -5000.0))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    flows.append((last, units * line[last]))
    lo, hi = -0.9, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        npv = sum(c / (1 + mid) ** ((d - flows[0][0]).days / 365) for d, c in flows)
        lo, hi = (mid, hi) if npv > 0 else (lo, mid)
    assert abs(got["Return a year, paid monthly"] - lo * 100) < 0.02
    assert abs(got["Became, paid monthly"] - units * line[last]) < 0.02


def test_etf_price_of_another_day(db, founder):
    fake = data()
    fake.share("GETF", kind="etf", start=D(2026, 1, 1), days=256, price=100)  # to 24 Dec
    fake.share("900003", kind="etf", name="G ETF", start=D(2026, 1, 1), days=3)
    fake.fund("900003", [100.0] * 250, D(2026, 1, 1))  # value stops a week earlier
    got = facts(
        run_capability(
            db, founder, "funds.etf_price", {"symbol": "GETF", "fund": "900003"}, data=fake
        )
    )
    assert "24 Dec" not in got["headline"]


def test_gold_bond_agrees_with_the_tax_page(db, founder):
    """One bond bought on the exchange, one question: is the gain at the end taxed?"""
    g = facts(
        run_capability(
            db,
            founder,
            "funds.gold",
            {
                "gold_price": 12500,
                "bonds": "SGBA, 5000, 2028-03-14, 12500\nSGBB, 5000, 2028-06-14, 12500",
                "gold_grows": 10,
                "top_rate": 30,
            },
            data=data(),
        )
    )
    t = facts(
        run_capability(
            db,
            founder,
            "tax.india",
            {
                "trades": "symbol,date,side,quantity,price\nSGBA,2023-06-05,buy,10,6000",
                "year": "2026-27",
                "top_rate": 30,
                "securities": "SGBA, gold_bond",
                "happened": "redeemed, SGBA, 2026-05-08, quantity: 10, price: 12000",
            },
            data=data(),
        )
    )
    assert "the gain is taxed" in g["notes"] and t["Tax in all"] > 0


# Options against own formulas


def N(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(kind, s, k, t, r, v):
    d1 = (math.log(s / k) + (r + v * v / 2) * t) / v / math.sqrt(t)
    d2 = d1 - v * math.sqrt(t)
    c = s * N(d1) - k * math.exp(-r * t) * N(d2)
    return c if kind == "call" else c - s + k * math.exp(-r * t)


SIX = {
    "bull_call_spread": (
        "24000; 24500",
        "310; 120",
        [(1, "call", 24000, 310), (-1, "call", 24500, 120)],
    ),
    "bear_put_spread": (
        "23500; 24000",
        "150; 330",
        [(-1, "put", 23500, 150), (1, "put", 24000, 330)],
    ),
    "short_strangle": (
        "23500; 24500",
        "150; 120",
        [(-1, "put", 23500, 150), (-1, "call", 24500, 120)],
    ),
    "iron_condor": (
        "23000; 23500; 24500; 25000",
        "70; 150; 120; 50",
        [
            (1, "put", 23000, 70),
            (-1, "put", 23500, 150),
            (-1, "call", 24500, 120),
            (1, "call", 25000, 50),
        ],
    ),
    "ratio_spread": (
        "24000; 24500",
        "310; 120",
        [(1, "call", 24000, 310), (-2, "call", 24500, 120)],
    ),
    "long_straddle": ("24000", "290; 310", [(1, "put", 24000, 290), (1, "call", 24000, 310)]),
}


@pytest.mark.parametrize("name", SIX)
def test_six_strategies(db, founder, name):
    strikes, premiums, legs = SIX[name]
    fake = data()
    fake.share("NIFTY50", kind="index", start=D(2025, 1, 1), days=510, price=24000, wiggle=0.8)
    got = facts(
        run_capability(
            db,
            founder,
            "options.strategy",
            {
                "symbol": "NIFTY50",
                "spot": 24000,
                "strategy": name,
                "strikes": strikes,
                "premiums": premiums,
                "expiry": "2027-01-26",
                "lot": 65,
            },
            data=fake,
        )
    )

    def end(s):
        return 65 * sum(
            q * (max((s - k) * (1 if kind == "call" else -1), 0) - p) for q, kind, k, p in legs
        )

    grid = [i * 0.5 for i in range(0, 200001)]
    res = [end(s) for s in grid]
    evens = [
        round(grid[i] + 0.5 * res[i] / (res[i] - res[i + 1]), 2)
        for i in range(len(grid) - 1)
        if res[i] * res[i + 1] < 0 or (res[i] == 0 and i)
    ]
    up, down = res[-1] > res[-2] + 1e-9, res[-1] < res[-2] - 1e-9
    assert got["Most gain"] == ("no limit" if up else pytest.approx(max(res)))
    assert got["Most loss"] == ("no limit" if down else pytest.approx(min(res)))
    for e in evens:
        assert f"{e:,.0f}".replace(",", "") in got["headline"].replace(",", ""), e
    # Greeks by differences of my own Black-Scholes, each leg at the volatility in its own price
    t = 32 / 365

    def iv(kind, k, p):
        lo, hi = 0.001, 3
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if bs(kind, 24000, k, t, 0.06, mid) < p else (lo, mid)
        return lo

    vols = [iv(kind, k, p) for _, kind, k, p in legs]

    def now(s=24000.0, tt=t, dv=0.0):
        return 65 * sum(
            q * bs(kind, s, k, tt, 0.06, v + dv)
            for (q, kind, k, _), v in zip(legs, vols, strict=False)
        )

    react = {r[0]: r[1] for r in got["t"]["How it reacts now"]}
    assert react["the share rises by one"] == pytest.approx((now(24001) - now(23999)) / 2, abs=0.1)
    assert react["one day passes"] == pytest.approx(
        (now(tt=t - 1e-4) - now(tt=t + 1e-4)) / 2e-4 / 365, rel=0.01, abs=1
    )
    assert react["volatility rises by one point"] == pytest.approx(
        (now(dv=0.0001) - now(dv=-0.0001)) / 0.0002 / 100, rel=0.01, abs=1
    )


def test_an_old_file_must_not_give_an_old_lot(db, founder):
    """The lot of Nifty is 65 since the end of 2025. A file of November 2025 still says 75."""
    fake = data()
    fake.options("NIFTY50", D(2025, 11, 20), 24000, D(2025, 12, 30), [24000.0], lot_size=75)
    got = facts(
        run_capability(
            db,
            founder,
            "positioning.futures_size",
            {"contract": "nifty50", "entry": 24000, "stop": 23800, "account": 5_000_000},
            data=fake,
        )
    )
    assert got["Money for one point of price"] == 65


def test_an_old_file_in_a_strategy(db, founder):
    fake = data()
    fake.options("NIFTY50", D(2025, 11, 20), 24000, D(2025, 12, 30), [24000.0], lot_size=75)
    fake.share("NIFTY50", kind="index", start=D(2025, 1, 1), days=510, price=24000, wiggle=0.8)
    got = facts(
        run_capability(
            db,
            founder,
            "options.strategy",
            {
                "symbol": "NIFTY50",
                "spot": 24000,
                "strategy": "bull_call_spread",
                "strikes": "24000; 24500",
                "premiums": "310; 120",
                "expiry": "2027-01-26",
            },
            data=fake,
        )
    )
    assert got["Units in one lot"] == 65


def test_margin_and_delivery_are_named(db, founder):
    got = facts(
        run_capability(
            db,
            founder,
            "options.expiry",
            {
                "symbol": "BIGIT",
                "spot": 1500,
                "expiry": "2026-12-25",
                "positions": "sell, put, 1520, 25, 1",
                "lot": 400,
            },
            data=data(),
        )
    )
    assert (
        "margin" in got["notes"].lower()
        and "delivery" in got["notes"].lower()
        and got["Shares you must take"] == 400
    )


def test_calendar_break_even_near_the_first_end(db, founder):
    m = Market(24000, 0.06, 0)
    parts = [
        Part("call", -65, 200, 24000, 7 / 365, 0.14),
        Part("call", 65, 420, 24000, 35 / 365, 0.14),
    ]
    out = spreads.outcome(parts, m)
    lo = min(spreads.result(parts, s, m, 7 / 365) for s in range(1000, 60000, 50))
    assert out.most_loss <= lo + 1


def test_debt_fund_or_deposit_in_two_services(db, founder):
    facts(
        run_capability(
            db,
            founder,
            "income.compare",
            {
                "amount": 100000,
                "until": "2027-06-25",
                "top_rate": 30,
                "deposit_rate": 7,
                "bond_coupon": 7.5,
                "fund_return": 7.2,
            },
            data=data(),
        )
    )


def test_etf_sold_short_of_a_year_in_gold(db, founder):
    facts(
        run_capability(
            db,
            founder,
            "funds.gold",
            {
                "gold_price": 12500,
                "etfs": "GOLDX, 0.01, 0.8, 124",
                "bonds": "SGBA, 5000, 2027-06-14, 12500",
                "gold_grows": 10,
                "top_rate": 30,
            },
            data=data(),
        )
    )

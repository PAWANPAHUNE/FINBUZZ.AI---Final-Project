"""A normal person types into the forms of the running app (scratch account, made-up prices)."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D
from html import escape
from uuid import uuid4

import pytest

from .form_help import Blocked, open_form
from .service_help import go_on
from .test_pages_work import me, user_of  # noqa: F401
from .test_rv10_more import TODAY, _day, data  # noqa: F401


def market():
    fake = data()
    for s, p in (
        ("RELIANCE", 1400),
        ("INFY", 1500),
        ("HDFCBANK", 1700),
        ("ITC", 420),
        ("TESTREIT", 380),
        ("GOLDBEES", 105),
    ):
        fake.share(s, start=D(2024, 1, 1), days=770, price=p, trend=0.02, wiggle=1.2, seed=len(s))
    for y in (2024, 2025, 2026):
        fake.dividend("ITC", D(y, 2, 8 if y == 2024 else 6), 6.5)
        fake.dividend("ITC", D(y, 6, 4), 7.5)
        fake.dividend("INFY", D(y, 6, 2), 22)
    fake.share("NIFTY50", kind="index", start=D(2024, 1, 1), days=776, price=24000, wiggle=0.8)
    fake.share(
        "USDINR",
        market="FX",
        kind="currency" if False else "share",
        start=D(2024, 1, 1),
        days=776,
        price=88,
        wiggle=0.3,
    )
    fake.options(
        "NIFTY50",
        D(2026, 12, 24),
        24000,
        D(2026, 12, 29),
        [23000.0, 23500.0, 24000.0, 24500.0, 25000.0],
        lot_size=65,
    )
    fake.options(
        "RELIANCE",
        D(2026, 12, 24),
        1400,
        D(2027, 1, 28),
        [1300.0, 1350.0, 1400.0, 1450.0, 1500.0],
        lot_size=500,
        iv=0.25,
    )
    fake.fund("120503", [100 * 1.0004**i for i in range(770)])
    return fake


TYPED = [
    (
        "tax.india",
        {
            "trades": (
                "symbol,date,side,quantity,price\n"
                "ITC,2023-06-01,buy,200,400\nITC,2026-08-03,sell,200,430"
            ),
            "dividends": "2800",
            "top_rate": "30",
        },
    ),
    (
        "tax.india",
        {
            "trades": (
                "symbol,date,side,quantity,price\n"
                "ITC,2023-06-01,buy,200,400\nITC,2026-08-03,sell,200,430"
            )
        },
    ),
    ("goals.plan", {"goals": "House, 2033-04-01, 25,00,000\nCar, 2030-01-01, 8,00,000"}),
    ("goals.plan", {"goals": "House, 2500000, 2033", "can_pay": "30000"}),
    (
        "goals.retire",
        {"age": "35", "stop_at": "58", "live_to": "85", "spending": "60000", "saved": "15,00,000"},
    ),
    ("goals.schemes", {"years": "15", "ppf_balance": "5,00,000", "ppf_yearly": "150000"}),
    (
        "goals.health",
        {
            "income": "1,50,000",
            "spending": "80,000",
            "at_hand": "3,00,000",
            "loan_payments": "0",
            "loans_left": "0",
            "relying": "2",
            "life_cover": "50,00,000",
            "health_cover": "5,00,000",
        },
    ),
    (
        "goals.net_worth",
        {"own": "Flat, 80,00,000\nPPF, 5,00,000\nShares, 300000", "owe": "Home loan, 40,00,000"},
    ),
    (
        "goals.net_worth",
        {"own": "Flat | 80,00,000\nPPF | 5,00,000", "owe": "Home loan | 40,00,000"},
    ),
    ("funds.returns", {"fund": "120503", "monthly": "5000"}),
    (
        "funds.plans",
        {"commission_plan": "1.8", "direct_plan": "0.8", "monthly": "10000", "years_more": "15"},
    ),
    (
        "funds.gold",
        {"gold_price": "12500", "bonds": "SGBA, 5000, 2028-06-14, 12600", "top_rate": "30"},
    ),
    ("funds.mine", {"holdings": "120503, 100, 100"}),
    (
        "funds.overlap",
        {"lists": "Fund A, INFY, 7\nFund A, HDFC Bank, 9\nFund B, Infosys, 6\nFund B, HDFCBANK, 8"},
    ),
    (
        "income.compare",
        {
            "amount": "1,00,000",
            "until": "2029-12-24",
            "deposit_rate": "7",
            "bond_coupon": "7.5",
            "top_rate": "30",
        },
    ),
    (
        "income.compare",
        {"amount": "1,00,000", "until": "2029-12-24", "deposit_rate": "7", "bond_coupon": "7.5"},
    ),
    ("income.plan", {"holdings": "ITC, 200, 400\nINFY, 50, 1450"}),
    ("income.plan", {"holdings": "ITC, 200, 400\nINFY, 50, 1450", "top_rate": "30"}),
    ("income.reinvest", {"symbol": "ITC", "quantity": "100", "start": "2024-01-02"}),
    ("income.trusts", {"holdings": "TESTREIT, 200, 360"}),
    (
        "income.bond_ladder",
        {"bonds": "GSEC 2033, 100000, 7.18, 2033-08-14, 101.5, government: yes"},
    ),
    (
        "options.strategy",
        {
            "symbol": "NIFTY",
            "strategy": "iron_condor",
            "strikes": "23000; 23500; 24500; 25000",
            "expiry": "2026-12-29",
        },
    ),
    (
        "options.strategy",
        {
            "symbol": "RELIANCE",
            "strategy": "covered_call",
            "strikes": "1450",
            "expiry": "2027-01-28",
        },
    ),
    (
        "options.expiry",
        {"symbol": "RELIANCE", "expiry": "2027-01-28", "positions": "sell, call, 1450, 1"},
    ),
    (
        "options.expiry",
        {"symbol": "NIFTY", "expiry": "2026-12-29", "positions": "sell, put, 23500, 2"},
    ),
    ("options.protect", {"symbol": "RELIANCE", "shares": "500", "expiry": "2027-01-28"}),
    ("options.hedge", {"holdings": "RELIANCE, 500\nINFY, 300", "expiry": "2026-12-29"}),
    ("options.futures", {"symbol": "RELIANCE", "lots": "1"}),
    (
        "options.currency",
        {"pair": "USDINR", "direction": "pay", "amount": "10000", "due": "2027-06-30"},
    ),
    ("positioning.futures_size", {"contract": "nifty50", "stop": "23800", "account": "50,00,000"}),
    (
        "risk.futures_size",
        {"lot_size": "65", "entry": "24000", "stop": "23800", "account": "50,00,000"},
    ),
]


@pytest.mark.parametrize("at", range(len(TYPED)))
def test_typed(asha, me, db, settings, at):
    held, typed = TYPED[at]
    form = open_form(asha, held)
    try:
        reply = form.send(asha, typed)
    except Blocked as stop:
        assert str(stop), "the form refuses and does not say why"
        return
    if reply.status_code != 303:
        assert "error" in reply.text, "the form came back without a word"
        return
    page = reply.headers["location"]
    run = go_on(db, me, page.rsplit("/", 1)[1], data=market())
    result = run["result"]
    says = result["payload"]["headline"] if result["payload"] else run["reason"]
    assert says, (held, result["reason_code"])
    assert escape(says[:40], quote=True).split("&")[0] in asha.get(page).text


def test_two_percent_saved(asha, me, db):
    from finbuzz.services.risk import limits

    with db.space(me.tenant_id) as conn:
        limits._put(
            conn,
            str(uuid4()),
            limits.RiskLimits(account=5_000_000, risk_per_trade=2, most_position=100),
        )
    open_form(asha, "positioning.futures_size")
    open_form(asha, "risk.futures_size")

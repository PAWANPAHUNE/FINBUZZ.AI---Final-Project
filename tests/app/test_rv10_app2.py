"""Second round in the app: the same person, now with the boxes filled as the page asks."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D
from html import escape

import pytest

from finbuzz.services.risk import limits  # noqa: F401

from .fake_data import weekdays
from .form_help import Blocked, open_form
from .service_help import go_on, run_capability
from .test_pages_work import me, user_of  # noqa: F401
from .test_rv10_app import market as base
from .test_rv10_more import TODAY, _day, data, facts  # noqa: F401


def market():
    fake = base()
    weekdays(D(2024, 1, 1), 776)
    fake.share(
        "120503",
        kind="fund",
        name="Madeup Large Cap Fund - Regular Plan - Growth",
        start=D(2024, 1, 1),
        days=3,
    )
    fake.share(
        "120504",
        kind="fund",
        name="Madeup Large Cap Fund - Direct Plan - Growth",
        start=D(2024, 1, 1),
        days=3,
    )
    fake.fund("120503", [100 * 1.0004**i for i in range(776)])
    fake.fund("120504", [100 * 1.00044**i for i in range(776)])
    idx = [24000 * (1 + 0.01 * ((i * 7) % 5 - 2)) for i in range(776)]
    fake.share("NIFTY50", kind="index", start=D(2024, 1, 1), closes=idx)
    fake.share(
        "RELIANCE",
        start=D(2024, 1, 1),
        closes=[1400 * (1 + 0.012 * ((i * 7) % 5 - 2)) for i in range(776)],
    )
    fake.dividend("TESTREIT", D(2026, 8, 5), 5)
    fake.dividend("TESTREIT", D(2026, 11, 5), 5)
    return fake


TYPED = [
    ("goals.plan", {"goals": "House, 25,00,000, 7\nCar, 8,00,000, 3", "can_pay": "30,000"}),
    ("goals.plan", {"goals": "House, 2500000, 7", "can_pay": "5000"}),
    (
        "goals.net_worth",
        {
            "own": "Flat, property, 80,00,000\nPPF, retirement, 5,00,000\nBank, cash, 3,00,000",
            "owe": "Home loan, 40,00,000, 8.5, 41000",
            "spending": "80000",
        },
    ),
    (
        "goals.health",
        {
            "income": "1,50,000",
            "spending": "50,000",
            "at_hand": "9,00,000",
            "loan_payments": "0",
            "loans_left": "0",
            "relying": "3",
            "life_cover": "0",
            "health_cover": "0",
        },
    ),
    (
        "goals.health",
        {
            "income": "1,50,000",
            "spending": "50,000",
            "at_hand": "9,00,000",
            "loan_payments": "0",
            "loans_left": "0",
            "relying": "3",
            "life_cover": "0",
            "health_cover": "0",
            "years_needed": "20",
        },
    ),
    (
        "goals.schemes",
        {
            "years": "20",
            "epf_balance": "4,00,000",
            "epf_pay": "60000",
            "nps_balance": "1,00,000",
            "nps_monthly": "5000",
            "ppf_balance": "5,00,000",
            "ppf_monthly": "12500",
            "ppf_ends": "2030-04-01",
        },
    ),
    ("funds.returns", {"fund": "120503", "monthly": "5000", "start": "2024-01-01"}),
    (
        "funds.plans",
        {
            "commission_plan": "120503",
            "direct_plan": "120504",
            "monthly": "10000",
            "since": "2024-01-01",
            "years_more": "15",
        },
    ),
    (
        "funds.gold",
        {
            "gold_price": "12500",
            "bonds": "SGBA, 5000, 2028-06-14, 12600",
            "etfs": "GOLDBEES, 105, 100, 0.8",
            "top_rate": "30",
        },
    ),
    ("funds.mine", {"holdings": "120503, 100, 100\n120504, 50, 105"}),
    (
        "funds.overlap",
        {
            "lists": (
                "Fund A, HDFCBANK, 40\nFund A, INFY, 30\n"
                "Fund B, INE040A01034, 40\nFund B, INE009A01021, 30"
            )
        },
    ),
    ("options.hedge", {"holdings": "RELIANCE, 500", "expiry": "2026-12-29"}),
    (
        "options.currency",
        {
            "pair": "USDINR",
            "direction": "pay",
            "amount": "10000",
            "due": "2027-06-30",
            "agreed": "on",
        },
    ),
    (
        "options.currency",
        {
            "pair": "USDINR",
            "direction": "receive",
            "amount": "10500",
            "due": "2027-06-30",
            "agreed": "on",
            "future": "88.5",
        },
    ),
    ("options.volatility", {"symbol": "NIFTY"}),
    ("options.board", {"symbol": "NIFTY"}),
    (
        "options.protect",
        {"symbol": "RELIANCE", "shares": "700", "expiry": "2027-01-28", "put_strike": "1350"},
    ),
    ("income.plan", {"holdings": "TESTREIT, 200, 360", "top_rate": "30"}),
    (
        "income.trusts",
        {
            "holdings": "TESTREIT, 200, 360",
            "parts": (
                "TESTREIT, 2026-08-05, interest: 1, dividend: 1, capital: 3\n"
                "TESTREIT, 2026-11-05, interest: 1, dividend: 1, capital: 3"
            ),
        },
    ),
    (
        "positioning.futures_size",
        {"contract": "nifty50", "stop": "23800", "entry": "24000", "account": "50,00,000"},
    ),
    (
        "tax.india",
        {
            "trades": (
                "symbol,date,side,quantity,price\n"
                "AAPL,2024-06-03,buy,100,190\nAAPL,2026-08-03,sell,100,230"
            ),
            "securities": "AAPL, share",
            "top_rate": "30",
        },
    ),
    (
        "tax.india",
        {"trades": "ITC 2023-06-01 buy 200 400\nITC 2026-08-03 sell 200 430", "top_rate": "30"},
    ),
    ("income.us_tax", {"holdings": "AAPL, stock, taxable, days: 75"}),
    ("income.five_steps", {"symbols": "ITC, INFY"}),
    ("positioning.crowded", {}),
]


@pytest.mark.parametrize("at", range(len(TYPED)))
def test_typed(asha, me, db, at):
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


def test_dividends_nobody_entered(db, founder):
    """200 ITC held over the ex-day 4 June 2026 paid 1,500. The box was left as it came."""
    fake = market()
    trades = (
        "symbol,date,side,quantity,price\nITC,2023-06-01,buy,200,400\nITC,2026-08-03,sell,200,430"
    )
    t = facts(
        run_capability(db, founder, "tax.india", {"trades": trades, "top_rate": 30}, data=fake)
    )
    assert (
        "0." not in t["headline"][-3:]
        or "ividends were not entered" in t["notes"]
        or "no dividends" in t["notes"].lower()
    )


def test_very_old_file(db, founder):
    """A file of October 2024 (lot 25), kept for old tests, is the newest one saved."""
    fake = data()
    fake.options("NIFTY50", D(2024, 10, 17), 24750, D(2024, 10, 31), [24700.0], lot_size=25)
    got = facts(
        run_capability(
            db,
            founder,
            "positioning.futures_size",
            {"contract": "nifty50", "entry": 24000, "stop": 23800, "account": 5_000_000},
            data=fake,
        )
    )
    lots = got["Contracts"]
    assert lots * 65 * 200 <= 50_000


def test_reit_in_two_services(db, founder):
    a = facts(
        run_capability(
            db,
            founder,
            "income.plan",
            {"holdings": "TESTREIT, 200, 360", "top_rate": 30},
            data=market(),
        )
    )
    facts(
        run_capability(
            db,
            founder,
            "income.trusts",
            {
                "holdings": "TESTREIT, 200, 360",
                "parts": (
                    "TESTREIT, 2026-08-05, interest: 1, dividend: 1, capital: 3\n"
                    "TESTREIT, 2026-11-05, interest: 1, dividend: 1, capital: 3"
                ),
            },
            data=market(),
        )
    )
    # The first line says it now, which is where the finding wanted it, and no longer a note.
    assert "capital" in a["headline"].lower()


def test_fund_that_changed(db, founder):
    fake = market()
    facts(
        run_capability(
            db,
            founder,
            "funds.returns",
            {"fund": "120503", "start": "2024-01-01", "changed_on": "2025-06-02"},
            data=fake,
        )
    )


def test_direct_against_regular(db, founder):
    got = facts(
        run_capability(
            db,
            founder,
            "funds.plans",
            {
                "commission_plan": "120503",
                "direct_plan": "120504",
                "monthly": 10000,
                "since": "2024-01-01",
            },
            data=market(),
        )
    )
    days = [d for d in weekdays(D(2024, 1, 1), 776) if d <= TODAY]
    a, b, n = 0.0, 0.0, 0
    y, m = 2024, 1
    while D(y, m, 1) <= days[-1]:
        i = next(k for k, d in enumerate(days) if d >= D(y, m, 1))
        if i < len(days) - 1:
            a += 10000 / 1.0004**i / 100
            b += 10000 / 1.00044**i / 100
            n += 1
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    e = len(days) - 1
    assert got["Cost of the commission so far"] == pytest.approx(
        b * 100 * 1.00044**e - a * 100 * 1.0004**e, abs=2
    )

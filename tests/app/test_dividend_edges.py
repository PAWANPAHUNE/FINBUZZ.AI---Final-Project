"""Dividend shares that look better than they are: stopped, cut, irregular, or counted wrongly.

Every company here is made up. The sums stand beside each test.
"""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D
from fractions import Fraction as F

import pytest

from finbuzz.finance import dividends as dv
from finbuzz.finance.dividends import Paid
from finbuzz.services.income import plan, review, screens, sop, trusts, us_tax

from .fake_data import FakeData, weekdays
from .service_help import run_capability

TODAY = D(2026, 12, 25)
STEADY = {2020: 8, 2021: 9, 2022: 10, 2023: 10.5, 2024: 11, 2025: 12}


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    for module in (plan, review, screens, sop, us_tax):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def closes(price, fall):
    """Up and down by turns until today, with a fall of so many percent over the last ten days."""
    count = len([d for d in weekdays(D(2019, 1, 1), 2200) if d <= TODAY])
    steady = [price * (1.01 if n % 2 else 1) for n in range(count - 10)]
    return steady + [price * (1 - fall / 100 * (n + 1) / 10) for n in range(10)]


def company(
    fake, name, paid, *, market="IN", unit=None, shares=(100,) * 4, title="", fall=0,
):  # fmt: skip
    """A sound company: only its dividends, its currency or its share count are odd."""
    unit = unit or {"IN": "INR", "US": "USD"}[market]
    price = {"IN": 200, "US": 100}[market]
    fake.share(name, start=D(2019, 1, 1), closes=closes(price, fall), sector="Technology",
               market=market, name=title or name)  # fmt: skip
    for day, amount in paid:
        fake.dividend(name, day, amount, market=market)
    for n, year in enumerate(range(2023, 2027)):
        row = {"revenue": 20000 + 1500 * n, "net_profit": 2000 + 200 * n, "ebit": 2600 + 200 * n,
               "interest_expense": 100, "total_debt": 900 - 50 * n, "cash": 200, "equity": 12000,
               "current_assets": 900, "current_liabilities": 300, "shares": shares[n],
               "operating_cash_flow": 2600 + 200 * n, "capex": -300,
               "dividends_paid": -(1000 + 50 * n)}  # fmt: skip
        for figure, value in row.items():
            fake.figure(name, figure, D(year, 3, 31), value, known_on=D(year, 5, 20),
                        unit="shares" if figure == "shares" else unit, market=market)  # fmt: skip
    return fake


def yearly(amounts, month=8):
    return [(D(y, month, 10), a) for y, a in amounts.items()]


def quarters(amounts, until=TODAY):
    """The same amount in February, May, August and November of each year."""
    return [(d, a) for y, a in amounts.items() for m in (2, 5, 8, 11)
            if (d := D(y, m, 10)) <= until]  # fmt: skip


def ask(db, founder, name, data, **given):
    run = run_capability(db, founder, f"income.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def everywhere(db, founder, fake, market="IN"):
    """What the five steps, the three screens and the review say about the share AAA."""
    one = {"symbols": ["AAA"], "market": market}
    steps = ask(db, founder, "five_steps", fake, aim="growth first",
                looked_up="AAA, none, none", **one)  # fmt: skip
    said = {"five_steps": steps["payload"]["data"]["results"][0]}
    for name, loose in (
        ("growth_rank", {"least_growth": 0, "least_yield": 0, "most_days": 900}),
        ("value_screen", {"least_growth": 0, "least_yield": 0, "most_pe": 500, "most_pb": 100}),
        ("pullback_screen", {"least_growth": 0, "least_yield": 0, "most_rsi": 100}),
    ):
        said[name] = ask(db, founder, name, fake, **one, **loose)["payload"]["data"]
    looked = ask(db, founder, "review", fake, holdings="AAA, 10", market=market)["payload"]["data"]
    return said | {"review": {f["rule"]: f for f in looked["found"]["AAA"]}}


SCREENS = ("growth_rank", "value_screen", "pullback_screen")


def test_the_sound_company_passes_everywhere(db, founder):
    said = everywhere(db, founder, company(FakeData(today=TODAY), "AAA",
                                           yearly(STEADY | {2026: 13})))  # fmt: skip
    assert said["five_steps"]["verdict"] == "passes"
    for name in SCREENS:
        assert [r["symbol"] for r in said[name]["passed"]] == ["AAA"], (name, said[name])
    assert said["review"]["cut"]["state"] == "fine"


# 1. Stopped or cut since the last whole year

GONE = {
    "yearly payer, nothing in 2026": ("IN", yearly(STEADY)),
    "quarterly payer, nothing after May": (
        "US", quarters({2021: 1, 2022: 1.1, 2023: 1.2, 2024: 1.3, 2025: 1.4, 2026: 1.5},
                       D(2026, 5, 31))),
}  # fmt: skip
LOWER = {
    "yearly payer, 12 then 8": ("IN", yearly(STEADY | {2026: 8})),
    "quarterly payer, halved in August": (
        "US", [*quarters({2021: 1, 2022: 1.1, 2023: 1.2, 2024: 1.3, 2025: 1.4}),
               (D(2026, 2, 10), 1.5), (D(2026, 5, 10), 1.5), (D(2026, 8, 10), 0.75),
               (D(2026, 11, 10), 0.75)]),
}  # fmt: skip


@pytest.mark.parametrize("case", GONE)
def test_a_dividend_that_stopped_passes_nowhere(db, founder, case):
    market, paid = GONE[case]
    said = everywhere(
        db, founder, company(FakeData(today=TODAY), "AAA", paid, market=market), market
    )
    assert said["five_steps"]["verdict"] == "check the dividend first", said["five_steps"]
    for name in SCREENS:
        assert said[name]["passed"] == [], (name, said[name])
        assert "overdue" in " ".join(said[name]["unknown"].get("AAA", [])), (name, said[name])
    assert said["review"]["cut"]["state"] == "look closer"
    assert "Look it up before you call it a cut" in said["review"]["cut"]["why"]
    assert said["review"]["policy"]["state"] == "not checked"


@pytest.mark.parametrize("case", LOWER)
def test_a_dividend_cut_in_the_running_year_passes_nowhere(db, founder, case):
    market, paid = LOWER[case]
    said = everywhere(
        db, founder, company(FakeData(today=TODAY), "AAA", paid, market=market), market
    )
    assert said["five_steps"]["verdict"] == "fails"
    assert "lower than" in " ".join(said["five_steps"]["why"])
    for name in SCREENS:
        assert said[name]["passed"] == [], (name, said[name])
        assert "lower than" in " ".join(said[name]["failed"].get("AAA", [])), (name, said[name])
    assert said["review"]["cut"]["state"] == said["review"]["policy"]["state"] == "look closer"


def test_a_dividend_that_comes_a_little_later_than_last_year_is_not_overdue():
    paid = [Paid(D(2024, 8, 10), F(1)), Paid(D(2025, 8, 10), F(1))]
    # A year after 10 August 2025, and up to a quarter more.
    assert dv.lately(paid, D(2026, 11, 10)).state == "fine"
    assert dv.lately(paid, D(2026, 11, 11)).state == "late"


# 2. Payers without a steady rhythm


def test_three_payments_a_year_are_three_and_none_is_counted_twice():
    # November, February and August: the days between two of them suggest four a year.
    paid = [Paid(D(y + (m < 4), m, d), F(a)) for y in range(2023, 2027)
            for m, d, a in ((11, 10, 5), (2, 8, 4), (8, 20, 2))
            if D(y + (m < 4), m, d) <= TODAY]  # fmt: skip
    paid.sort(key=lambda p: p.day)
    assert dv.rhythm(paid) == 3
    # The last three: 8 February (4), 20 August (2) and 10 November 2026 (5).
    assert dv.yearly_rate(paid, TODAY) == 11


def test_an_irregular_payer_counts_what_it_paid_in_the_last_year():
    paid = [Paid(D.fromisoformat(d), F(a)) for d, a in (
        ("2023-01-24", 1), ("2024-01-24", 1), ("2025-01-28", 6), ("2025-07-28", 5),
        ("2026-01-27", 6), ("2026-04-20", 3), ("2026-11-03", 5),
    )]  # fmt: skip
    assert dv.rhythm(paid) is None
    assert dv.yearly_rate(paid, TODAY) == 14
    # In the year before: 6 + 5.
    assert dv.lately(paid, TODAY) == dv.Lately("fine", F(14), F(11))


def test_a_payment_that_only_moved_is_counted_once():
    # The finals of 30 August 2025 and 20 July 2026 both lie in the year up to 25 August 2026.
    paid = [Paid(D(2024, 5, 2), F(9)), Paid(D(2025, 8, 30), F(10)), Paid(D(2025, 12, 1), F(2)),
            Paid(D(2026, 7, 20), F(11))]  # fmt: skip
    assert dv.rhythm(paid) is None
    assert dv.yearly_rate(paid, D(2026, 8, 25)) == 13


def test_less_from_an_irregular_payer_is_a_question(db, founder):
    # 12 months to December 2025: 6 + 5 + 4. To December 2026: 6 + 2.
    paid = [(D(2021, 2, 1), 9), (D(2022, 5, 3), 10), (D(2023, 1, 24), 11), (D(2024, 3, 12), 12),
            (D(2025, 1, 28), 6), (D(2025, 7, 28), 5), (D(2025, 10, 6), 4),
            (D(2026, 1, 27), 6), (D(2026, 11, 3), 2)]  # fmt: skip
    said = everywhere(db, founder, company(FakeData(today=TODAY), "AAA", paid))
    for name in SCREENS:
        assert said[name]["passed"] == [], (name, said[name])
    assert said["five_steps"]["verdict"] in ("check the dividend first", "fails")
    assert "Look it up before you call it a cut" in said["review"]["cut"]["why"]


# 3. Company figures in another money, or for another kind of share


@pytest.mark.parametrize(("market", "unit", "title"), [
    ("IN", "USD", ""), ("US", "DKK", ""), ("US", "USD", "Made Up Plc ADR"),
    ("US", "USD", "Made Up plc American Depositary Shares"),
])  # fmt: skip
def test_a_price_is_never_set_against_figures_of_another_money(db, founder, market, unit, title):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}), market=market,
                   unit=unit, title=title)  # fmt: skip
    data = ask(db, founder, "value_screen", fake, symbols=["AAA"], market=market, least_yield=0,
               least_growth=0, most_pe=500, most_pb=100)["payload"]["data"]  # fmt: skip
    assert data["passed"] == []
    why = " ".join(data["unknown"]["AAA"])
    assert "price to earnings is not known" in why
    assert ("several shares" if title else unit) in why
    steps = ask(db, founder, "five_steps", fake, symbols=["AAA"], market=market,
                aim="growth first")["payload"]["data"]["results"][0]  # fmt: skip
    assert steps["earnings"] is None and steps["book"] is None
    # What compares the company with itself still counts: 1150 of a profit of 2600.
    assert steps["of_profit"] == pytest.approx(1150 / 2600 * 100)


def test_two_moneys_in_one_report_are_not_mixed(db, founder):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}))
    fake.figure("AAA", "dividends_paid", D(2026, 3, 31), -14, known_on=D(2026, 5, 21), unit="USD")
    steps = ask(db, founder, "five_steps", fake, symbols=["AAA"])
    assert steps["payload"]["data"]["results"][0]["of_profit"] is None


# 4. A bonus or split and the number of shares


@pytest.mark.parametrize("shares", [(100, 100, 200, 200), (200, 200, 200, 200)])
def test_a_bonus_counts_once_whether_the_source_counts_old_shares_anew_or_not(
    db, founder, shares
):  # fmt: skip
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}), shares=shares)
    fake.bonus("AAA", D(2024, 10, 1), 2)
    data = ask(db, founder, "value_screen", fake, symbols=["AAA"], least_yield=0, least_growth=0,
               most_pe=500, most_pb=100)["payload"]["data"]  # fmt: skip
    (row,) = data["passed"]
    # Profit for one of 200 shares: from 2000 to 2600 in three years.
    assert row["profit_growth"] == pytest.approx(((2600 / 2000) ** (1 / 3) - 1) * 100)
    price = fake.bars("AAA", D(2026, 12, 1)).last.close
    assert row["price_to_earnings"] == pytest.approx(price * 200 / 2600)


def test_a_bonus_after_the_last_report_leaves_the_price_ratios_open(db, founder):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}))
    fake.bonus("AAA", D(2026, 10, 1), 2)
    data = ask(db, founder, "value_screen", fake, symbols=["AAA"], least_yield=0, least_growth=0,
               most_pe=500, most_pb=100)["payload"]["data"]  # fmt: skip
    assert data["passed"] == []
    assert "bonus or split after its last report" in " ".join(data["unknown"]["AAA"])


# 5. A year without a dividend


def test_a_year_without_a_dividend_stays_in_the_row(db, founder):
    paid = {y: a for y, a in (STEADY | {2026: 13}).items() if y != 2024}
    fake = company(FakeData(today=TODAY), "AAA", yearly(paid))
    said = everywhere(db, founder, fake)
    assert said["five_steps"]["verdict"] == "check the dividend first"
    assert "2024-25" in " ".join(said["five_steps"]["why"])
    for name in SCREENS:
        assert said[name]["passed"] == [], (name, said[name])
    assert said["review"]["policy"]["state"] == "not checked"
    assert "2024-25" in said["review"]["policy"]["why"]


# 6. Preferred stock in the United States


@pytest.mark.parametrize(("more", "result"), [
    ("days: 75", us_tax.OPEN), ("days: 75, long_period: yes", us_tax.ORDINARY),
    ("days: 75, long_period: no", us_tax.QUALIFIED), ("days: 60", us_tax.ORDINARY),
    ("days: 91", us_tax.QUALIFIED),
    # Bought 80 days before the ex-day and sold 5 after it: 85 days in the long window, and
    # 60 before + the day itself + 5 = 66 in the short one.
    ("bought: 2026-07-12, sold: 2026-10-05, ex_day: 2026-09-30", us_tax.OPEN),
])  # fmt: skip
def test_preferred_stock_stays_open_until_its_period_is_told(db, founder, more, result):
    line = f"PFD, stock, taxable, preferred: yes, {more}"
    run = ask(db, founder, "us_tax", FakeData(today=TODAY), holdings=line)
    (row,) = run["payload"]["data"]["holdings"]
    assert row["result"] == result, row
    if result == us_tax.OPEN:
        assert "long_period" in row["why"] and run["status"] == "partial"


# 7. Smaller things


def test_a_fall_of_four_percent_is_not_called_raised(db, founder):
    paid = yearly({2020: 8, 2021: 9, 2022: 10, 2023: 11, 2024: 12.5, 2025: 12, 2026: 12})
    fake = company(FakeData(today=TODAY), "AAA", paid)
    looked = ask(db, founder, "review", fake, holdings="AAA, 10")["payload"]["data"]
    policy = next(f for f in looked["found"]["AAA"] if f["rule"] == "policy")
    assert "raised" not in policy["why"] and "lower" in policy["why"]


def test_every_share_that_passes_is_shown_even_when_another_fell(db, founder):
    fake = FakeData(today=TODAY)
    company(fake, "AAA", yearly(STEADY | {2026: 13}))
    company(fake, "BBB", yearly(STEADY | {2026: 13}), fall=8)
    result = ask(db, founder, "value_screen", fake, symbols=["AAA", "BBB"], least_yield=0,
                 least_growth=0, most_pe=500, most_pb=100)["payload"]  # fmt: skip
    assert [r["symbol"] for r in result["data"]["passed"]] == ["BBB"]
    assert [r["symbol"] for r in result["data"]["not_fallen"]] == ["AAA"]
    rows = next(t["rows"] for t in result["tables"] if "did not fall" in t["title"])
    assert [r[0] for r in rows] == ["AAA"]


def test_the_income_of_a_year_says_which_dividend_is_overdue(db, founder):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY))
    company(fake, "BBB", yearly(STEADY | {2026: 13}))
    found = ask(db, founder, "plan", fake, holdings="AAA, 10, 100\nBBB, 10, 100", top_rate=30,
                resident=True)["payload"]  # fmt: skip
    # AAA paid nothing in the last year, BBB 13 for each of 10 shares.
    assert found["data"]["shares"] == {"AAA": 0, "BBB": 130}
    assert any("Overdue: a dividend of AAA that" in n for n in found["notes"])


# What a second review found


def test_the_dropped_final_passes_nowhere_although_the_interim_came(db, founder):
    paid = [*yearly(STEADY), *((D(y, 11, 10), 5) for y in range(2020, 2027))]
    said = everywhere(db, founder, company(FakeData(today=TODAY), "AAA", paid))
    assert said["five_steps"]["verdict"] == "check the dividend first"
    # Only the interim is left: 5 of a price of 200.
    assert said["five_steps"]["current"] == pytest.approx(2.5, abs=0.05)
    for name in SCREENS:
        assert said[name]["passed"] == [], (name, said[name])
    assert said["review"]["cut"]["state"] == "look closer"


def test_a_company_that_began_in_the_middle_of_a_year_did_not_grow_by_half(db, founder):
    # 2022-23 holds only the interim: 3. The whole years are 9, 9.3 and 9.6.
    paid = [(D(2023, 2, 5), 3), (D(2023, 8, 10), 6), (D(2024, 2, 5), 3), (D(2024, 8, 10), 6.2),
            (D(2025, 2, 5), 3.1), (D(2025, 8, 10), 6.4), (D(2026, 2, 5), 3.2),
            (D(2026, 8, 10), 6.6)]  # fmt: skip
    said = everywhere(db, founder, company(FakeData(today=TODAY), "AAA", paid))
    assert said["pullback_screen"]["passed"] == []
    assert "swings" not in " ".join(said["five_steps"]["why"])
    assert said["review"]["policy"]["why"] == "raised, not cut"


def test_an_interim_in_april_instead_of_march_is_no_cut(db, founder):
    paid = [*((D(y, 3, 25), 4 + (y - 2021) * 0.4) for y in range(2021, 2026)), (D(2026, 4, 2), 6.5),
            *((D(y, 8, 14), y - 2016) for y in range(2020, 2027))]  # fmt: skip
    said = everywhere(db, founder, company(FakeData(today=TODAY), "AAA", paid))
    assert said["five_steps"]["verdict"] == "passes", said["five_steps"]
    for name in SCREENS:
        assert said[name]["passed"], (name, said[name])
    assert said["review"]["cut"]["state"] == said["review"]["policy"]["state"] == "fine"


@pytest.mark.parametrize("shares", [
    (100, 100, 1000, 1000),  # An American yearly report counts only the year before anew.
    (100, 100, 100, 1000), (1000, 1000, 1000, 1000),
])  # fmt: skip
def test_a_split_counts_once_in_every_way_a_source_can_report_it(db, founder, shares):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}), market="US",
                   shares=shares)  # fmt: skip
    fake.split("AAA", D(2025, 10, 1), 10, market="US")
    data = ask(db, founder, "value_screen", fake, symbols=["AAA"], market="US", least_yield=0,
               least_growth=0, most_pe=500, most_pb=100)["payload"]["data"]  # fmt: skip
    (row,) = data["passed"]
    assert row["profit_growth"] == pytest.approx(((2600 / 2000) ** (1 / 3) - 1) * 100)
    price = fake.bars("AAA", D(2026, 12, 1), market="US").last.close
    assert row["price_to_earnings"] == pytest.approx(price * 1000 / 2600)


@pytest.mark.parametrize("title", ["ADS-TEC Energy PLC", "ADS Diagnostic Limited", "Adroit Ltd"])
def test_a_name_with_these_letters_is_no_receipt(db, founder, title):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}), title=title)
    found = ask(db, founder, "value_screen", fake, symbols=["AAA"], least_yield=0, least_growth=0)
    assert [r["symbol"] for r in found["payload"]["data"]["passed"]] == ["AAA"]


def test_a_special_after_the_day_looked_back_to_does_not_stop_the_screen(db, founder):
    fake = company(FakeData(today=TODAY), "AAA", yearly(STEADY | {2026: 13}))
    fake.dividend("AAA", D(2026, 1, 16), 60)
    found = ask(db, founder, "growth_rank", fake, symbols=["AAA"], on="2025-12-20", least_growth=0,
                specials="AAA, 2026-01-16")  # fmt: skip
    assert found["payload"]["data"]["passed"]
    assert any("later than" in n for n in found["payload"]["notes"])


def test_a_trust_that_left_out_a_payment_is_named(db, founder, monkeypatch):
    monkeypatch.setattr(trusts, "local_day", lambda market: TODAY)
    fake = FakeData(today=TODAY)
    fake.share("OFFICE", start=D(2024, 1, 1), days=780, price=400, sector="Real estate",
               industry="REIT", name="OFFICE REIT")  # fmt: skip
    for day, amount in quarters({2024: 5, 2025: 5, 2026: 5}, D(2026, 8, 31)):
        fake.dividend("OFFICE", day, amount)
    fine = ask(db, founder, "trusts", fake, holdings="OFFICE, 100")["payload"]
    assert not any("did not come again" in n for n in fine["notes"]), "until 25 December"
    monkeypatch.setattr(trusts, "local_day", lambda market: D(2026, 12, 28))
    monkeypatch.setattr(fake, "today", D(2026, 12, 28))
    late = ask(db, founder, "trusts", fake, holdings="OFFICE, 100")["payload"]
    assert any("OFFICE that came the year before did not come again" in n for n in late["notes"])
    # February, May and August are left: 3 x 5 x 100.
    assert late["data"]["paid"] == 1500

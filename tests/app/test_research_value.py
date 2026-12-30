# ruff: noqa: F811
"""The range of value: formulas by hand, then a made-up company with its peers."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.finance import valuation

from .fake_data import CURRENCY, FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .test_research_forensic import facts


def test_with_equal_growth_the_value_is_the_known_perpetuity():
    # Growing for ever at one rate: next year's cash over (discount - growth).
    assert valuation.cash_value(100, 0.05, 0.12, 0.05) == pytest.approx(105 / 0.07)


def test_fading_growth_against_a_written_out_sum():
    rates = [0.15] * 5 + [0.13, 0.11, 0.09, 0.07, 0.05]
    cash, worth = 100.0, 0.0
    for n, r in enumerate(rates, 1):
        cash += cash * r
        worth += cash * 1.12**-n
    worth += cash * 1.05 / 0.07 * 1.12**-10
    assert valuation.cash_value(100, 0.15, 0.12, 0.05) == pytest.approx(worth)


def test_the_growth_in_a_price_leads_back_to_the_price():
    worth = valuation.cash_value(100, 0.137, 0.12, 0.05)
    assert valuation.implied_growth(worth, 100, 0.12, 0.05) == pytest.approx(0.137, abs=1e-9)
    assert valuation.implied_growth(1, 100, 0.12, 0.05) is None


def made(profit: float = 100, sector: str = "Technology", market: str = "IN") -> FakeData:
    fake = FakeData(today=date(2025, 7, 1))
    for symbol, price, earn in (("ALPHA", 20, profit), ("P1", 10, 100), ("P2", 20, 100),
                                ("P3", 30, 100), ("P4", 40, -5)):  # fmt: skip
        fake.share(symbol, closes=[price] * 390, sector=sector, market=market)
        for n, year in enumerate((2023, 2024, 2025)):
            held = {
                "revenue": 1000 * 1.1**n, "free_cash_flow": 100 * 1.1**n, "net_profit": earn,
                "total_debt": 50, "cash": 150, "shares": 100, "equity": 500, "ebitda": 200,
            }  # fmt: skip
            for name, value in held.items():
                fake.figure(symbol, name, date(year, 3, 31), value, known_on=date(year, 5, 30),
                            unit="shares" if name == "shares" else CURRENCY[market],
                            market=market)  # fmt: skip
    return fake


ASK = {"symbol": "ALPHA", "known_on": "2025-06-30"}
PEERS = ["P1", "P2", "P3", "P4"]


def test_a_range_with_its_assumptions(do):
    given = {**ASK, "growth": [5], "discount": [12], "forever": 5}
    run = do("research.fair_value", given, data=made())
    # 121 of cash growing at 5% for ever: 121 * 1.05 / 0.07 = 1815, plus 100 net cash, 100 shares.
    assert facts(run)["Lowest case"] == facts(run)["Highest case"] == pytest.approx(19.15)
    assert run["result"]["output_class"] == "security_opinion"
    assert run["result"]["reason_code"] == "not_all_methods"


def test_similar_companies_by_hand(do):
    run = do("research.fair_value", {**ASK, "peers": PEERS}, data=made())
    table = {r[0]: r[1:] for r in rows(run, "Against similar companies")}
    # Price on profit of P1 to P3: 10, 20, 30. Quarters 15 and 25, and 1 of profit for a share.
    assert table["Price on profit"] == [20, 3, 15, 20, 25, 15, 25]
    # On book value 2, 4, 6 and 8 with P4: quarters 3.5 and 6.5, and 5 of book for a share.
    assert table["Price on book value"][-2:] == [17.5, 32.5]


def test_a_bank_is_only_compared(do):
    run = do("research.fair_value", {**ASK, "peers": PEERS}, data=made(sector="Banks"))
    assert not rows(run, "Value of one share from its cash")
    assert {r[0] for r in rows(run, "Against similar companies")} == {
        "Price on profit", "Price on book value"}  # fmt: skip
    alone = do("research.fair_value", ASK, data=made(sector="Banks"))
    assert alone["result"]["payload"] is None


def test_a_bonus_after_the_report_does_not_change_the_worth_of_all_shares(do):
    fake = made()
    fake.bonus("ALPHA", date(2025, 6, 2), 2)
    run = do("research.fair_value", {**ASK, "peers": PEERS}, data=fake)
    assert facts(run)["Price"] == 10
    # The price on profit stays 20: half the price, twice the shares.
    assert rows(run, "Against similar companies")[0][1] == 20


def in_dollars(rate: float = 80, on: date = date(2025, 6, 27)) -> FakeData:
    """ALPHA reports in dollars, as Infosys does, and its share is priced in rupees."""
    fake = made()
    for n, (market, symbol, f) in enumerate(fake._figures):
        if symbol == "ALPHA" and f.name != "shares":
            fake._figures[n] = (market, symbol, f.model_copy(
                update={"unit": "USD", "value": f.value / 80}))  # fmt: skip
    fake.point("fx.usdinr", on, rate, period="day", unit="INR")
    fake.point("fx.usdinr", date(2025, 7, 1), 999, period="day", unit="INR")
    return fake


def test_accounts_in_dollars_are_turned_into_rupees_at_the_rate_of_the_day(do):
    given = {**ASK, "growth": [5], "discount": [12], "forever": 5}
    run = do("research.fair_value", given, data=in_dollars())
    # 121 of cash at 80 for a dollar, as in the test in rupees. The rate of a later day is not used.
    assert facts(run)["Lowest case"] == pytest.approx(19.15)
    assert facts(run)["Growth of sales so far"] == pytest.approx(10)
    said = [n for n in run["result"]["payload"]["notes"] if "are in USD" in n]
    assert len(said) == 1 and "27 Jun 2025, 80" in said[0]
    twice = do("research.fair_value", given, data=in_dollars(160))
    assert facts(twice)["Lowest case"] == pytest.approx(2 * 19.15)


def test_without_a_fresh_rate_nothing_is_put_side_by_side(do):
    old = do("research.fair_value", ASK, data=in_dollars(on=date(2025, 5, 2)))
    assert old["result"]["payload"] is None and "02 May 2025" in old["reason"]
    none = in_dollars()
    none._points.clear()
    run = do("research.fair_value", ASK, data=none)
    assert run["result"]["payload"] is None and "in USD" in run["reason"]


def test_one_figure_in_another_currency_is_left_out_and_named(do):
    fake = made()
    fake.figure("ALPHA", "retained_earnings", date(2022, 3, 31), 5, unit="USD",
                known_on=date(2022, 5, 30))  # fmt: skip
    run = do("research.fair_value", ASK, data=fake)
    assert run["result"]["payload"]
    assert any("retained earnings of Mar 2022" in n for n in run["result"]["payload"]["notes"])


def test_accounts_half_in_each_currency_are_not_used(do):
    fake = in_dollars()
    for n, (market, symbol, f) in enumerate(fake._figures):
        if symbol == "ALPHA" and f.period_end.year == 2023 and f.name != "shares":
            fake._figures[n] = (market, symbol, f.model_copy(update={"unit": "INR"}))
    run = do("research.fair_value", ASK, data=fake)
    assert (
        not (run["result"] and run["result"]["payload"])
        and "more than one currency" in run["reason"]
    )


def test_rupees_typed_beside_dollar_accounts_are_refused(do):
    fake = in_dollars()
    fake._figures = [f for f in fake._figures if (f[1], f[2].name) != ("ALPHA", "total_debt")]
    run = do("research.fair_value", {**ASK, "figures": "total debt, FY2025, ₹50"}, data=fake)
    assert run["result"]["payload"] is None and "are in USD" in run["reason"]


def test_a_lender_that_no_source_names_gets_no_value_from_cash(do):
    fake = made(sector="")
    fake.figure("ALPHA", "total_assets", date(2025, 3, 31), 9000, known_on=date(2025, 5, 30))
    run = do("research.fair_value", ASK, data=fake)
    assert not (run["result"] and run["result"]["payload"]) and "laid out like" in run["reason"]
    told = do("research.fair_value", {**ASK, "not_finance": True}, data=fake)
    assert any("your word" in n for n in told["result"]["payload"]["notes"])


def test_profit_less_what_growth_keeps_in_the_company():
    # Growing for ever at 5%: 20% on 500 is 100 of profit, and 25 of it stay inside.
    assert valuation.owners_value(500, 0.2, 0.05, 0.12, 0.05) == pytest.approx(75 / 0.07)
    # Without growth all of the profit is paid out.
    assert valuation.owners_value(500, 0.2, 0.0, 0.12, 0.0) == pytest.approx(100 / 0.12)
    # What earns just the return asked for is worth its book value, however fast it grows.
    for growth in (0.0, 0.1, 0.3):
        assert valuation.owners_value(500, 0.12, growth, 0.12, 0.05) == pytest.approx(500)


def test_the_growth_in_a_price_leads_back_for_profit_too():
    def worth(g: float) -> float:
        return valuation.owners_value(300, 1 / 3, g, 0.12, 0.05)

    assert valuation.growth_behind(worth(0.22), worth) == pytest.approx(0.22, abs=1e-9)
    # Growth adds nothing where the company earns less than is asked for.
    assert valuation.growth_behind(
        900, lambda g: valuation.owners_value(500, 0.06, g, 0.12, 0.05)
    ) is None  # fmt: skip


def jeweller() -> FakeData:
    """Profits are good and sales grow by 30%, but the stock takes all the cash."""
    fake = FakeData(today=date(2025, 7, 1))
    fake.share("GOLD", closes=[200] * 390, sector="Consumer", start=date(2024, 1, 1))
    for n, year in enumerate((2022, 2023, 2024, 2025)):
        held = {
            "revenue": 1000 * 1.3**n, "net_profit": 60 * 1.3**n, "operating_cash_flow": 25,
            "capex": -10, "free_cash_flow": 15, "depreciation": 8, "inventory": 300 * 1.3**n,
            "receivables": 20 * 1.3**n, "total_debt": 200 * 1.3**n, "cash": 5, "shares": 10,
            "equity": 200 * 1.3**n,
        }  # fmt: skip
        for name, value in held.items():
            fake.figure("GOLD", name, date(year, 3, 31), value, known_on=date(year, 5, 30),
                        unit="shares" if name == "shares" else "INR")  # fmt: skip
    return fake


def test_a_company_whose_growth_goes_into_stock_is_not_worth_nothing(do):
    run = do("research.fair_value", {"symbol": "GOLD", "known_on": "2025-06-30"}, data=jeweller())
    went = {r[0]: r[1] for r in rows(run, "Where the profit of three years went")}
    # 300 to 659.1 in stock and 20 to 43.94 in debts of customers; 78 + 101.4 + 131.82 of profit.
    assert went["Profit for the owners"] == pytest.approx(311.22, abs=0.01)
    assert went["Growth of the stock"] == pytest.approx(-359.1, abs=0.01)
    assert went["Growth of what customers owe"] == pytest.approx(-23.94, abs=0.01)
    assert went["Free cash left"] == 45
    held, said = facts(run), run["result"]["payload"]
    assert held["Lowest case"] > 40, "a value of nothing is no answer"
    assert said["headline"].startswith("At 200.00 INR the price assumes that profit grows by ")
    assert "went into stock" in " ".join(said["notes"])
    # The value from cash stays visible beside it, and says that it does not fit.
    assert rows(run, "Value of one share from its cash, which does not fit here")
    assert rows(run, "Value of one share from its profit")


def test_price_on_profit_against_its_own_past(do):
    run = do("research.fair_value", {"symbol": "GOLD", "known_on": "2025-06-30"}, data=jeweller())
    [row] = rows(run, "Price on profit against its own past")
    # 200 a share: 25.6 times the profit of 2023 for 5 months, 19.7 times that of 2024 for 12, and
    # 15.2 times that of 2025 since June.
    assert row[1] == 19.7 and row[3] == 15.2 and row[6] == 18
    assert 19.7 < row[2] <= 25.7 and row[4] == pytest.approx(19.72 * 13.182, abs=0.1)


def test_a_company_that_turns_profit_into_cash_keeps_its_value_from_cash(do):
    run = do("research.fair_value", ASK, data=made())
    assert rows(run, "Value of one share from its cash")
    assert "the price assumes that free cash" in run["result"]["payload"]["headline"]

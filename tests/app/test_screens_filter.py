# ruff: noqa: F811
"""The filter by rules, with five shares worked out by hand."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.evals import exam
from finbuzz.models.contracts import Reply
from finbuzz.services.kit import CannotDo
from finbuzz.services.screens import filter as screen
from finbuzz.services.screens.measures import MEASURES

from .fake_data import FakeData, weekdays
from .fakes import Fake
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

START = date(2024, 4, 1)
DAYS = weekdays(START, 300)
ON = DAYS[-1]
# Close, profit, equity, debt, shares. Worth: close times shares.
FIVE = {
    "AAA": (100, 100, 500, 100, 10), "BBB": (100, 40, 500, 0, 10), "CCC": (100, 100, 1000, 0, 10),
    "DDD": (100, -5, 500, 100, 10), "EEE": (30, 20, 100, 90, 10),
}  # fmt: skip
RULES = "PE below 20\nROE above 15%"


@pytest.fixture
def five() -> FakeData:
    fake = FakeData(today=date(2025, 7, 1))
    for symbol, (close, profit, equity, debt, shares) in FIVE.items():
        fake.share(symbol, start=START, closes=[close] * 300, sector="Industrials")
        for name, value in {"net_profit": profit, "equity": equity, "total_debt": debt,
                            "shares": shares, "revenue": 1000}.items():  # fmt: skip
            fake.figure(symbol, name, date(2024, 3, 31), value, known_on=date(2024, 5, 30),
                        unit="shares" if name == "shares" else "INR")  # fmt: skip
    fake.index("NIFTY50", [*FIVE], since=START)
    return fake


ASK = {"index": "NIFTY50", "on": ON.isoformat(), "rules": RULES}


def test_five_shares_by_hand(do, five):
    run = do("screens.filter", ASK, data=five)
    assert run["result"]["payload"], run["reason"]
    # P/E: 10, 25, 10, a loss, 15. Return on equity: 20, 8, 10, -1, 20.
    held = {r[0]: r[2:] for r in rows(run, "Shares that fit")}
    assert held == {"AAA": [10, 20], "EEE": [15, 20]}
    # A loss has no price on profit: that share is broken by the other rule, not waved through.
    assert dict(rows(run, "First rule that each other share broke")) == {
        "Price on profit below 20x": 1, "Return on equity above 15%": 2}  # fmt: skip


def test_a_share_whose_figure_is_missing_is_named_and_not_called_unfit(do, five):
    five._figures = [f for f in five._figures if (f[1], f[2].name) != ("AAA", "equity")]
    run = do("screens.filter", ASK, data=five)
    [[name, why]] = rows(run, "Could not be judged")
    assert name == "AAA" and "no equity" in why
    assert run["result"]["reason_code"] == "not_all_judged"


def test_a_report_published_later_is_not_used(do, five):
    for name, value in (("net_profit", 900), ("equity", 1000), ("shares", 10)):
        five.figure("BBB", name, date(2025, 3, 31), value, known_on=date(2025, 5, 30))
    assert "BBB" not in do("screens.filter", ASK, data=five)["result"]["payload"]["data"]["fits"]


def test_a_bonus_leaves_every_ratio_as_it_was(do, five):
    before = do("screens.filter", ASK, data=five)["result"]["payload"]["data"]["values"]
    five.bonus("AAA", DAYS[-40], 2)
    after = do("screens.filter", ASK, data=five)["result"]["payload"]["data"]["values"]
    assert after == before


def test_dividend_yield_counts_a_bonus_after_the_dividend(do, five):
    five.dividend("AAA", DAYS[-60], 4)
    five.bonus("AAA", DAYS[-40], 2)
    given = {**ASK, "rules": "dividend yield at least 1"}
    held = do("screens.filter", given, data=five)["result"]["payload"]["data"]["values"]
    # 4 for an old share is 2 for a new one, on a price of 50.
    assert held == {"AAA": {"dividend_yield": 4}}


@pytest.mark.parametrize("text", ["", "cheap shares", "promoter holding above 50", "pe below"])
def test_a_rule_that_is_not_clear_is_refused(text):
    with pytest.raises(CannotDo, match="price on profit below 20"):
        screen.read(text)


def test_words_become_rules_that_the_filter_reads(do):
    data = {"market": "NSE", "sort_by": None, "conditions": [
        {"field": "pe", "op": "below", "value": 20},
        {"field": "promoter_holding", "op": "above", "value": 50}]}  # fmt: skip
    run = do("screens.read_filter", {"question": "Cheap shares with P/E under 20"},
             groq=Fake(Reply(text=json.dumps(data), data=data)))  # fmt: skip
    text = run["result"]["payload"]["data"]["rules"]
    assert [str(r) for r in screen.read(text)] == ["Price on profit below 20x"]
    assert "promoter holding" in " ".join(run["result"]["payload"]["notes"])


def test_the_words_are_read_into_the_form_of_the_model_exam():
    """A model that passed the exam passed it for this form and no other."""
    assert (
        screen.Filter.model_json_schema()["properties"]
        == (exam.Filter.model_json_schema()["properties"])
    )
    assert screen.Condition.model_json_schema() == exam.Condition.model_json_schema()


# Every measure worked out by hand


def bar(day: date, before: float, close: float, volume: float = 100_000, **other) -> Bar:
    made = {"open": before, "high": max(before, close), "low": min(before, close), **other}
    return Bar(day=day, close=close, volume=volume, **made)


@pytest.fixture
def one() -> FakeData:
    """ONE closed at 100 on every day but five; its accounts are round numbers."""
    fake = FakeData(today=date(2025, 7, 1))
    closes = [100.0] * 300
    closes[-1], closes[-2], closes[-22], closes[-64], closes[-127] = 110, 104, 88, 96, 80
    fake.share("ONE", start=START, closes=closes, sector="Industrials", industry="Steel")
    rows = [bar(d, p, c) for d, p, c in zip(DAYS, [100, *closes], closes, strict=False)]
    rows[-1] = bar(ON, 104, 110, 300_000, open=106, high=112, low=105)
    fake.bars_of("ONE", rows)
    now = {"revenue": 1000, "net_profit": 100, "equity": 500, "total_debt": 100, "shares": 10,
           "cash": 100, "free_cash_flow": 55, "ebitda": 220, "ebit": 150, "gross_profit": 400,
           "total_assets": 800, "current_assets": 300, "current_liabilities": 200,
           "inventory": 100, "long_term_debt": 60, "dividends_paid": -40}  # fmt: skip
    years = {2025: now, 2024: {"revenue": 800, "net_profit": 80, "shares": 5},
             2022: {"revenue": 512, "net_profit": 51.2}}  # fmt: skip
    for year, held in years.items():
        for name, value in held.items():
            fake.figure("ONE", name, date(year, 3, 31), value, known_on=date(year, 5, 5),
                        unit="shares" if name == "shares" else "INR")  # fmt: skip
    return fake


def values(do, data: FakeData, *names: str, symbol: str = "ONE") -> dict:
    asked = {"symbols": [symbol], "on": ON.isoformat(),
             "rules": "\n".join(f"{n} at least -99999" for n in names)}  # fmt: skip
    found = do("screens.filter", asked, data=data)["result"]["payload"]["data"]
    assert not found["unknown"], found["unknown"]
    return {k: round(v, 3) for k, v in found["values"][symbol].items()}


PRICES = {
    "price_change_1d": 5.769, "gap": 1.923, "change_from_open": 3.774, "price_change_1w": 10,
    "price_change_1m": 25, "price_change_3m": 14.583, "price_change_6m": 37.5,
    "price_change_this_year": 10, "above_low_1y": 37.5, "below_high_20": 1.786,
    "below_high_50": 1.786, "above_low_20": 10, "above_low_50": 25, "above_20_days": 9.235,
    "above_50_days": 9.956, "volume": 300_000, "average_volume": 110_000, "volume_ratio": 3,
    "daily_range_1w": 2.133,
}  # fmt: skip
# Worth 10 x 110 = 1100, and as much with its debt less its cash.
ACCOUNTS = {
    "ps": 1.1, "p_cash": 11, "p_fcf": 20, "ev_ebitda": 5, "ev_sales": 1.1, "roa": 12.5,
    "roce": 25, "gross_margin": 40, "operating_margin": 15, "long_debt_to_equity": 0.12,
    "current_ratio": 1.5, "quick_ratio": 1, "payout": 40, "peg": 0.44, "revenue_growth_3y": 25,
    "profit_growth_3y": 25, "shares_crore": 0,
}  # fmt: skip


def test_every_price_measure_by_hand(do, one):
    assert values(do, one, *PRICES) == PRICES


def test_every_measure_of_the_accounts_by_hand(do, one):
    assert values(do, one, *ACCOUNTS) == ACCOUNTS


def test_growth_of_profit_per_share_counts_a_bonus_between_the_years(do, one):
    # 80 on 5 shares, then 100 on 10. New shares were sold: 16 a share became 10.
    assert values(do, one, "eps_growth") == {"eps_growth": -37.5}
    one.bonus("ONE", date(2024, 9, 2), 2)
    # The same 5 old shares are 10 now, so 8 a share became 10.
    assert values(do, one, "eps_growth") == {"eps_growth": 25}


def test_growth_of_the_dividend(do, one):
    for day, money in ((date(2021, 8, 2), 0.75), (date(2023, 8, 1), 4), (date(2024, 8, 1), 6)):
        one.dividend("ONE", day, money)
    # 0.75, then 6 three years later: twice as much each year.
    assert values(do, one, "dividend_growth", "dividend_growth_3y") == {
        "dividend_growth": 50, "dividend_growth_3y": 100}  # fmt: skip


def test_growth_of_the_newest_quarter_is_against_the_same_quarter_a_year_before(do, one):
    ends = [date(2025, 3, 31), date(2024, 12, 31), date(2024, 9, 30), date(2024, 6, 30),
            date(2024, 3, 31)]  # fmt: skip
    for end, sales, each in zip(ends, (330, 1, 1, 1, 300), (6, 1, 1, 1, 4), strict=True):
        for name, value in (("revenue", sales), ("eps", each), ("net_profit", each * 10)):
            one.figure("ONE", name, end, value, known_on=max(end, date(2024, 4, 30)),
                       period="quarter")  # fmt: skip
    assert values(do, one, "revenue_growth_quarter", "eps_growth_quarter") == {
        "revenue_growth_quarter": 10, "eps_growth_quarter": 50}  # fmt: skip


def test_beta_and_the_usual_range(do):
    fake, index, share = FakeData(today=date(2025, 7, 1)), [100.0], [100.0]
    for n in range(299):
        up = 0.01 if n % 2 else -0.01
        index.append(index[-1] * (1 + up))
        share.append(share[-1] * (1 + 2 * up))
    fake.share("NIFTY50", start=START, closes=index, kind="index")
    fake.share("TWICE", start=START, closes=share)
    assert values(do, fake, "beta", symbol="TWICE") == {"beta": 2}
    fake.share("FLAT", start=START, closes=[100] * 300)
    fake.bars_of("FLAT", [bar(d, 100, 100, high=101, low=99) for d in DAYS])
    assert values(do, fake, "usual_range", "daily_range_1m", symbol="FLAT") == {
        "usual_range": 2, "daily_range_1m": 2.02}  # fmt: skip


OTHERWISE = ("ev_ebitda", "ev_sales", "p_cash", "p_fcf", "roce", "current_ratio", "debt_to_equity",
             "operating_margin")  # fmt: skip


@pytest.mark.parametrize("name", OTHERWISE)
def test_a_bank_is_not_measured_by_what_means_something_else_for_it(do, one, name):
    one.share("ONE", start=START, closes=[100] * 300, sector="Financial Services", industry="Bank")
    given = {"symbols": ["ONE"], "on": ON.isoformat(), "rules": f"{name} at least 0"}
    [[_, why]] = rows(do("screens.filter", given, data=one), "Could not be judged")
    assert "finance company" in why


def test_the_kind_of_business_is_a_rule(do, five):
    level = [100] * 300
    five.share("BBB", start=START, closes=level, sector="Financial Services", industry="Banks")
    five.share("CCC", start=START, closes=[100] * 300)
    run = do("screens.filter", {**ASK, "rules": "sector is not financial"}, data=five)
    assert {r[0]: r[2] for r in rows(run, "Shares that fit")} == dict.fromkeys(
        ["AAA", "DDD", "EEE"], "Industrials")  # fmt: skip
    # Nobody says what CCC does, so it is named and not taken for something else.
    [[name, why]] = rows(run, "Could not be judged")
    assert name == "CCC" and "no source names it" in why
    run = do("screens.filter", {**ASK, "rules": "industry is bank\nprice above 50"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == ["BBB"]


def test_a_kind_of_business_that_no_share_has_is_said(do, five):
    run = do("screens.filter", {**ASK, "rules": "sector is textiles"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == []
    assert "Industrials" in " ".join(run["result"]["payload"]["notes"])


def test_every_measure_is_listed_with_the_way_it_is_worked_out(do, five):
    table = rows(do("screens.measures", {}, data=five), "What a filter can measure")
    assert len(table) == len(MEASURES) and all(all(r[:4]) for r in table)
    names = [w.casefold() for m in MEASURES.values() for w in {m.title, *m.also}]
    assert len(names) == len(set(names)), "one name stands for two measures"
    for code, m in MEASURES.items():
        for name in (code, m.title, *m.also):
            assert screen.read(f"{name} at least 5")[0].name == code, name


def test_a_wrong_name_is_answered_with_the_nearest_ones():
    with pytest.raises(CannotDo, match="(?i)gross margin"):
        screen.read("gros margin above 30")


def test_a_rule_can_have_two_ends(do, five):
    read = screen.read("price on profit from 12 to 20\nroe between 5% and 25%")
    assert [*map(str, read)] == ["Price on profit from 12 to 20x", "Return on equity from 5 to 25%"]
    run = do("screens.filter", {**ASK, "rules": "pe between 12 and 30"}, data=five)
    # 25 and 15 lie between, 10 does not, and a loss has no price on profit.
    assert set(run["result"]["payload"]["data"]["fits"]) == {"BBB", "EEE"}
    for text in ("pe from 20 to 5", "pe from 20", "pe above 5 to 20"):
        with pytest.raises(CannotDo, match="from 5 to 20"):
            screen.read(text)


def test_a_large_number_is_shown_whole():
    assert str(screen.read("shares traded on a usual day above 17,500,000")[0]).endswith("17500000")


def test_beta_takes_the_last_252_moves_and_no_older_one(do):
    """The share moved ten times the index before that year, and once as much within it."""
    fake, index, share = FakeData(today=date(2025, 7, 1)), [100.0], [100.0]
    for n in range(299):
        up = 0.01 if n % 2 else -0.01
        index.append(index[-1] * (1 + up))
        share.append(share[-1] * (1 + (10 if n < 299 - 252 else 1) * up))
    fake.share("NIFTY50", start=START, closes=index, kind="index")
    fake.share("ONCE", start=START, closes=share)
    assert values(do, fake, "beta", symbol="ONCE") == {"beta": 1}


@pytest.mark.parametrize(("text", "said"), [
    ("average volume above 2 crore", "Shares traded on a usual day above 20000000"),
    ("average volume above 5 lakh", "Shares traded on a usual day above 500000"),
    ("average volume above 50k", "Shares traded on a usual day above 50000"),
    ("market cap above 20,000 crores", "Market value, crore above 20000"),
    ("market value above ₹2 lakh crore", "Market value, crore above 200000"),
    ("market cap from 500 to 1,00,000 cr", "Market value, crore from 500 to 100000"),
    ("market value above 2 billion", "Market value, crore above 200"),
    ("turnover above 50 lakh", "Money traded a day, crore above 0.5"),
    ("turnover above 50 lakh rupees", "Money traded a day, crore above 0.5"),
    ("price < 500 rupees", "Price below 500"),
    ("roe above 15 percent", "Return on equity above 15%"),
    ("roe between 15 and 25 percent", "Return on equity from 15 to 25%"),
    ("P/E ratio under 18 times", "Price on profit below 18x"),
    ("debt to equity ratio below 0.5", "Debt on equity below 0.5x"),
])  # fmt: skip
def test_amounts_are_read_as_people_write_them(text, said):
    assert [*map(str, screen.read(text))] == [said]


@pytest.mark.parametrize(("text", "why"), [
    ("debt on equity below 50%", "times"), ("debt on equity below 0,5", "comma"),
    ("price above 1,5", "comma"), ("market value above 100,1450", "comma"),
    ("roe above 15x", "percent"), ("roe above 2 crore", "percent"),
    ("pe below 20 and roe above 15", "one rule on each line"), ("pe above 5 below 20", "clear"),
])  # fmt: skip
def test_a_unit_that_does_not_belong_there_is_refused_and_never_dropped(text, why):
    with pytest.raises(CannotDo, match=why):
        screen.read(text)


def test_a_short_word_for_a_sector_is_not_found_inside_another_word(do, five):
    level = [100] * 300
    five.share("BBB", start=START, closes=level, sector="Utilities", industry="Electricity")
    five.share("DDD", start=START, closes=level, sector="Technology", industry="IT services")
    run = do("screens.filter", {**ASK, "rules": "industry is it"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == ["DDD"]


def test_a_sector_index_names_the_business_when_no_source_does(do, five):
    for symbol in ("AAA", "BBB", "CCC"):
        five.share(symbol, start=START, closes=[100] * 300)
    five.index("NIFTYIT", ["AAA"], since=START)
    five.index("NIFTYBANK", ["BBB"], since=START)
    run = do("screens.filter", {**ASK, "rules": "sector is IT"}, data=five)
    payload = run["result"]["payload"]
    assert payload["data"]["fits"] == ["AAA"] and list(payload["data"]["unknown"]) == ["CCC"]
    assert any("Nifty sector index" in n for n in payload["notes"])
    run = do("screens.filter", {**ASK, "rules": "sector is not IT"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == ["BBB", "DDD", "EEE"]
    # On a day before the share was in the index, the index says nothing.
    five.index("NIFTYFMCG", ["CCC"], since=ON + timedelta(1))
    run = do("screens.filter", {**ASK, "rules": "sector is fmcg"}, data=five)
    assert list(run["result"]["payload"]["data"]["unknown"]) == ["CCC"]


def test_a_bank_is_found_where_the_sector_only_says_finance(do, five):
    level = [100] * 300
    five.share("AAA", start=START, closes=level, sector="Financial Services", name="HDFC Bank Ltd.")
    five.share("BBB", start=START, closes=level, sector="Financial Services", name="Bajaj Finance")
    run = do("screens.filter", {**ASK, "rules": "sector is not bank"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == ["BBB", "CCC", "DDD", "EEE"]
    run = do("screens.filter", {**ASK, "rules": "sector is bank"}, data=five)
    assert run["result"]["payload"]["data"]["fits"] == ["AAA"]


def test_dollar_accounts_are_measured_against_the_price_in_rupees(do, five):
    five.share("USDCO", start=START, closes=[100] * 300)
    for name, value, unit in (("net_profit", 2, "USD"), ("shares", 32, "shares")):
        five.figure("USDCO", name, date(2024, 3, 31), value, unit=unit, known_on=date(2024, 5, 30))
    five.point("fx.usdinr", ON, 80, period="day", unit="INR")
    given = {"symbols": ["USDCO"], "on": ON.isoformat(), "rules": "price on profit at most 25"}
    run = do("screens.filter", given, data=five)
    # 100 x 32 shares over 2 x 80 of profit.
    assert rows(run, "Shares that fit")[0][2] == 20
    assert any("USDCO: The accounts are in USD" in n for n in run["result"]["payload"]["notes"])


def test_above_nought_leaves_nought_out(do, five):
    five._figures = [f for f in five._figures if f[1] != "BBB" or f[2].name != "net_profit"]
    five.figure("BBB", "net_profit", date(2024, 3, 31), 0, known_on=date(2024, 5, 30))
    for rule, there in (("roe above 0", False), ("roe > 0", False), ("roe at least 0", True),
                        ("roe < 0", False), ("roe at most 0", True)):  # fmt: skip
        run = do("screens.filter", {**ASK, "rules": rule}, data=five)
        assert ("BBB" in run["result"]["payload"]["data"]["fits"]) is there, rule


@pytest.mark.parametrize(("text", "market"), [
    ("market cap above 2 billion dollars", "IN"), ("market cap above $2 billion", "IN"),
    ("price below 20 USD", "IN"), ("price below 500 rupees", "US"), ("price below ₹500", "US"),
])  # fmt: skip
def test_the_money_of_another_country_is_refused(text, market):
    with pytest.raises(CannotDo, match="rupees for India"):
        screen.read(text, market)


def lender(five, name: str, split: bool) -> None:
    five.share("LEND", start=START, closes=[100] * 300, name=name)
    held = {
        "total_assets": 9000,
        "total_debt": 700,
        "equity": 100,
        "net_profit": 20,
        "shares": 10,
        **({"current_assets": 50, "current_liabilities": 40} if split else {}),
    }
    for what, value in held.items():
        five.figure("LEND", what, date(2024, 3, 31), value, known_on=date(2024, 5, 30),
                    unit="shares" if what == "shares" else "INR")  # fmt: skip


@pytest.mark.parametrize(("name", "split", "why"), [
    ("REC Limited", False, "laid out like"), ("Alpha Finance Ltd.", True, "its name looks like"),
])  # fmt: skip
def test_a_lender_that_no_source_names_is_not_measured_like_a_maker(do, five, name, split, why):
    lender(five, name, split)
    given = {"symbols": ["LEND"], "on": ON.isoformat(), "rules": "debt on equity at least 0"}
    [[_, said]] = rows(do("screens.filter", given, data=five), "Could not be judged")
    assert why in said


def test_a_maker_known_only_by_its_accounts_is_measured_and_that_is_said(do, five):
    lender(five, "Alpha Pumps Ltd.", True)
    given = {"symbols": ["LEND"], "on": ON.isoformat(), "rules": "debt on equity at least 0"}
    payload = do("screens.filter", given, data=five)["result"]["payload"]
    assert payload["data"]["fits"] == ["LEND"]
    assert any("No source names the business" in n for n in payload["notes"])


def test_a_yearly_dividend_that_came_a_little_earlier_counts_once(do):
    fake = FakeData(today=ON)
    fake.share("PAYS", start=START, closes=[100] * 300)
    fake.dividend("PAYS", ON - timedelta(358), 5)
    fake.dividend("PAYS", ON - timedelta(1), 5)
    assert values(do, fake, "dividend_yield", symbol="PAYS") == {"dividend_yield": 5}
    fake.dividend("PAYS", ON - timedelta(180), 3)
    assert values(do, fake, "dividend_yield", symbol="PAYS") == {"dividend_yield": 8}

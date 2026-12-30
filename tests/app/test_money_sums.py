"""Sums that once came out wrong: the money review of 30 December 2026. Worked out by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction as F

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.data.contracts import DataGap, Listed
from finbuzz.data.purposes import kinds_of, read_purpose
from finbuzz.files import store
from finbuzz.files.private import in_own_words
from finbuzz.finance import dividends as dv
from finbuzz.finance import performance as pf
from finbuzz.gym import results
from finbuzz.models.contracts import Reply
from finbuzz.services.income import plan
from finbuzz.services.kit import Answer
from finbuzz.services.risk import tradebook
from finbuzz.services.tax import view

from . import file_samples as make
from .fake_data import FakeData, weekdays
from .fakes import Fake
from .portfolio_help import facts, payload, saved, table
from .service_help import run_capability

TODAY = D(2026, 12, 24)


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


# Tax: two accounts, and two purchases of one day


def _tax(db, founder, settings, monkeypatch, rows) -> dict:
    if why := sandbox.unavailable():
        pytest.skip(why)
    monkeypatch.setattr(view, "local_day", lambda market: D(2026, 12, 25))
    head = ["Symbol", "Account No", "Trade Date", "Trade Time", "Side", "Quantity", "Price"]
    store.use(settings.finbuzz_data_dir)
    kept = store.save(db, founder, "made-up.csv", make.csv([head, *rows]))
    data = FakeData(today=D(2026, 12, 25))
    data.share("AAA", start=D(2025, 1, 1), days=516, price=100)
    given = {"file": str(kept.id), "year": "2026-27", "resident": True}
    return run_capability(db, founder, "tax.india", given, data=data)


def test_each_account_sells_its_own_shares(db, founder, settings, monkeypatch):
    run = _tax(db, founder, settings, monkeypatch, [
        ["AAA", "AA1234", "2026-05-04", "", "buy", 1, 100],
        ["AAA", "BB1234", "2026-05-05", "", "buy", 1, 200],
        ["AAA", "BB1234", "2026-06-01", "", "sell", 1, 150],
    ])  # fmt: skip
    assert facts(run)["Short-term gains"] == -50
    assert "AA1234" not in str(run["result"]) and "BB1234" not in str(run["result"])


def test_the_purchase_of_the_morning_is_sold_first(db, founder, settings, monkeypatch):
    run = _tax(db, founder, settings, monkeypatch, [
        ["AAA", "AA1234", "2026-05-04", "14:00:00", "buy", 1, 200],
        ["AAA", "AA1234", "2026-05-04", "09:20:00", "buy", 1, 100],
        ["AAA", "AA1234", "2026-05-05", "10:00:00", "sell", 1, 150],
    ])  # fmt: skip
    assert facts(run)["Short-term gains"] == 50


def test_a_pasted_time_without_its_day_puts_the_trades_in_order():
    text = ("symbol,trade_date,trade time,side,quantity,price\n"
            "AAA,2026-05-04,14:00:00,buy,1,200\nAAA,2026-05-04,09:20:00,buy,1,100")  # fmt: skip
    fills, _ = tradebook.read(text)
    assert [f.price for f in fills] == [100, 200]


# Bonus and split one after the other


def test_a_part_of_a_share_is_gone_before_the_next_split(db, founder, web):
    today = D.today()
    data = FakeData()
    data.share("AAA", start=today - timedelta(90), days=len(
        [d for d in weekdays(today - timedelta(90), 80) if d <= today]), price=300)  # fmt: skip
    data.bonus("AAA", today - timedelta(20), 1.5)
    data.split("AAA", today - timedelta(10), 2)
    saved(db, web, founder, data=data, counted_on=str(today - timedelta(40)),
          holdings=[{"symbol": "AAA", "quantity": 1, "average_cost": 300}])  # fmt: skip
    run = run_capability(db, founder, "portfolio.health", {"portfolio": "Main"}, data=data)
    # 1 share and the bonus of half a one make 1 and money. The split makes 2 of it.
    (row,) = table(run, "Holdings")
    assert Decimal(row[3]) == 2


# Trading habits with one sum for the charges


HEAD = "symbol,date,side,qty,price\n"


def _coach(db, founder, rows, **given):
    given = {"trades": HEAD + "\n".join(rows), **given}
    return run_capability(db, founder, "risk.trade_coach", given, data=FakeData())


def test_charges_can_turn_a_win_into_a_loss(db, founder):
    run = _coach(db, founder, ["AAA,2026-01-05,buy,1,100", "AAA,2026-01-05,sell,1,105"],
                 charges=10, account=400, most_loss=1)  # fmt: skip
    seen = facts(run)
    assert (seen["Result after charges"], seen["Win rate"], seen["Limits broken"]) == (-5, 0, 1)
    assert table(run, "Limits broken")[0][3] == -5


def test_the_charges_are_shared_out_by_the_size_of_each_trade(db, founder):
    run = _coach(db, founder, [
        "AAA,2026-01-05,buy,1,100", "AAA,2026-01-05,sell,1,100", "BBB,2026-01-06,buy,1,300",
        "BBB,2026-01-06,sell,1,300",
    ], charges=8)  # fmt: skip
    groups = {r[0]: r[3] for r in table(run, "First trade of the day or later")}
    assert facts(run)["Result after charges"] == -8 and groups == {"first": -8}
    assert facts(run)["Average loss"] == -4
    assert any("shared out" in n for n in payload(run)["notes"])


def test_charges_of_what_is_still_held_are_no_loss_yet(db, founder):
    run = _coach(db, founder, [
        "AAA,2026-01-05,buy,1,100", "AAA,2026-01-05,sell,1,100", "BBB,2026-01-06,buy,1,200",
    ], charges=8)  # fmt: skip
    assert facts(run)["Result after charges"] == -4 and facts(run)["Charges"] == 4
    assert any("₹4" in n and "still held" in n for n in payload(run)["notes"])


# What a dividend is


@pytest.mark.parametrize(("text", "paid"), [
    ("Dividend 50% on face value Rs 10", 5),
    ("Interim Dividend - 50% On Face Value Of Rs.10/- Per Share", 5),
    ("Dividend @ 50% on equity shares of Rs 10 each", 5),
    ("Final Dividend 25% (Rs 2.50 per share) on face value of Rs 10", 2.5),
    ("Dividend Rs 5 Per Share (50% on face value Rs 10)", 5),
    ("Dividend per share of Rs 5", 5),
    ("DIV 50% FV RS 10", 5),
    ("Dividend 50% on FV Rs 10/Special Dividend Rs 2 Per Share", 7),
])  # fmt: skip
def test_a_percent_is_of_the_face_value(text, paid):
    assert read_purpose(text) == [("dividend", paid)]


def test_a_face_value_alone_is_no_dividend():
    text = "Dividend on equity shares, face value Rs 10"
    assert read_purpose(text) == [] and kinds_of(text) == {"dividend"}


# Money that is not there yet


def test_a_dividend_on_its_way_buys_nothing():
    days = [D(2024, 1, 1) + timedelta(n) for n in range(16)]
    prices = [(d, F(100)) for d in days[:-1]] + [(days[-1], F(150))]
    paid = [dv.Paid(days[1], F(6)), dv.Paid(days[7], F(5))]
    found = dv.reinvest(F(10), paid, [], prices, F(0), 10)
    # 60 arrives on the 12th and is less than one share. 50 has not come at the end.
    assert (found.shares, found.left, [b.shares for b in found.bought]) == (10, 110, [0])
    assert found.shares * 150 + found.left == 1610


# A trust that pays capital back


def test_capital_paid_back_is_in_no_figure_of_the_income(db, founder, monkeypatch):
    monkeypatch.setattr(plan, "local_day", lambda market: TODAY)
    data = FakeData(today=TODAY)
    data.share("OFFICE", start=D(2025, 6, 2), days=408, price=100)
    data.dividend("OFFICE", D(2026, 11, 10), 10)
    run = run_capability(db, founder, "income.plan", {
        "holdings": "OFFICE, 100, 80", "parts": "OFFICE, 2026-11-10, interest: 4, capital: 6",
    }, data=data)  # fmt: skip
    seen, shown = facts(run), payload(run)
    assert (seen["Dividends of a year"], seen["Yield on today's value"]) == (400, 4)
    assert seen["Your own capital paid back"] == 600
    assert shown["charts"][0]["series"]["Before tax"][10] == 400
    assert table(run, "By share")[0][2:6] == [4, 400, 4, 5]


# A fee that belongs to no share


def _with_a_fee(db, web, founder, amount) -> tuple[dict, dict]:
    today = D.today()
    data, days = FakeData(), [d for d in weekdays(today - timedelta(120), 90) if d <= today]
    for name in ("AAA", "NIFTYBEES"):
        data.share(name, start=days[0], days=len(days), price=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "AAA", "quantity": 10}], trades=[
        {"day": str(days[5]), "side": "buy", "symbol": "AAA", "quantity": 10, "price": 100,
         "charges": 0}], income=[{"day": str(days[40]), "amount": amount}])  # fmt: skip
    return tuple(run_capability(db, founder, f"portfolio.{name}", {}, data=data)
                 for name in ("returns", "explain_return"))  # fmt: skip


def test_an_account_fee_is_in_every_return(db, founder, web):
    returns, explained = _with_a_fee(db, web, founder, -100)
    seen, why = facts(returns), facts(explained)
    assert (Decimal(seen["Gain"]), Decimal(seen["Charges"])) == (-100, 100)
    # 100 more was put in and is gone: 1,000 of 1,100 is left.
    assert seen["Time-weighted return"] == round(100 * (1000 / 1100 - 1), 2)
    assert why["Gain"] == -100
    parts = {r[0]: r[1] for r in table(explained, "Where the gain came from")}
    assert (parts["Charges"], parts["Together"]) == (-100, -100)


def test_interest_that_belongs_to_no_share_is_in_every_return(db, founder, web):
    returns, explained = _with_a_fee(db, web, founder, 50)
    assert Decimal(facts(returns)["Gain"]) == facts(explained)["Gain"] == 50
    assert facts(returns)["Time-weighted return"] == 5


# What a model may read of an account


def test_a_model_reads_no_number_of_an_account(db, founder, web):
    data = FakeData()
    for name in ("AAA", "BBB", "CCC"):
        data.share(name, start=D.today() - timedelta(30), days=20, price=100)
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "AAA", "quantity": 7, "account": "Zerodha AB123456"},
        {"symbol": "BBB", "quantity": 5, "account": "1208160001234567"},
        {"symbol": "CCC", "quantity": 3, "account": "1208160009994567"},
    ])  # fmt: skip
    given = {"portfolio": "Main", "account": "1208160001234567"}
    every = [run_capability(db, founder, f"portfolio.{n}", g, data=data)["result"]["payload"]
             for n, g in (("show", {}), ("accounts", {}), ("health", given))]  # fmt: skip
    assert "1208160001234567" in str(every[0]["tables"])
    for shown in every:
        found = Answer.model_validate(shown)
        kept = {"ref": "r1", "open": True, "answer": shown}
        told = f"{results.for_model('r1', 'x', found, True)} {results.page_of(kept, 1)}"
        assert "AB123456" not in told and "12081600" not in told
    told = str(results.for_model("r1", "x", Answer.model_validate(every[0]), True))
    # Two accounts that end alike stay two, and the words of the person stay.
    assert "Zerodha ...3456" in told and "...4567 (1)" in told and "...4567 (2)" in told
    wrong = run_capability(db, founder, "portfolio.health", {"account": "Other"}, data=data)
    assert "...4567 (1)" in wrong["reason"] and "12081600" not in wrong["reason"]


def test_the_short_form_of_an_account_finds_it(db, founder, web):
    data = FakeData()
    data.share("AAA", start=D.today() - timedelta(30), days=20, price=100)
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "AAA", "quantity": 7, "account": "AB123456"},
        {"symbol": "AAA", "quantity": 5, "account": "CD777777"},
    ])  # fmt: skip
    run = run_capability(db, founder, "portfolio.health", {"account": "...3456"}, data=data)
    assert Decimal(table(run, "Holdings")[0][3]) == 7
    assert facts(run)["Saved portfolio used"].endswith("only account ...3456")


def test_the_plain_words_are_made_without_the_account(db, founder, web):
    data = FakeData()
    data.share("AAA", start=D.today() - timedelta(30), days=20, price=100)
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "AAA", "quantity": 7, "account": "AB123456"}])  # fmt: skip
    groq = Fake(Reply(text="You hold one share."))
    run_capability(db, founder, "portfolio.show", {}, data=data, groq=groq, explain=True)
    assert "...3456" in str(groq.seen) and "AB123456" not in str(groq.seen)


PIECES = ["AB12-CD34", "AB-CD-1234", "AB12/CD34", "AB12.CD34", "AB12_CD34", "AB12 CD34",
          "12-AB-CD-34", "Zerodha AB12-CD34", "2ABC3D", "AB1-CD2", "AB12 - CD34",
          "AB12 \u2013 CD34", "AB12\u00a0/\u00a0CD34", "AB12 | CD34", "AB12 (CD34)", "AB12, CD34",
          "AB12 - CD - 34", "AB12 CDEF", "AB 1234", "ABCD - 1234", "AB१२३४५६", "AB१२ - CD३४",
          "AB۱۲۳۴", "\uff21\uff22\uff11\uff12\uff13\uff14"]  # fmt: skip


@pytest.mark.parametrize("account", PIECES)
def test_a_number_in_pieces_is_still_the_number_of_an_account(db, founder, web, account):
    data = FakeData()
    data.share("AAA", start=D.today() - timedelta(30), days=20, price=100)
    saved(db, web, founder, data=data,
          holdings=[{"symbol": "AAA", "quantity": 7, "account": account}])  # fmt: skip
    shown = run_capability(db, founder, "portfolio.show", {}, data=data)["result"]["payload"]
    groq = Fake(Reply(text="You hold one share."))
    run_capability(db, founder, "portfolio.show", {}, data=data, groq=groq, explain=True)
    found = Answer.model_validate(shown)
    kept = {"ref": "r1", "open": True, "answer": shown}
    told = f"{results.for_model('r1', 'x', found, True)} {results.page_of(kept, 1)} {groq.seen}"
    number = account.removeprefix("Zerodha ")
    assert repr(account)[1:-1] in str(shown["tables"])  # the person still reads it whole
    assert number not in told and number[:5] not in told
    assert "..." + "".join(c for c in number if c.isalnum())[-4:] in told


NAMED = ["Zerodha", "HDFC 2", "Account 2024", "My demat", "Zerodha main 12"]


@pytest.mark.parametrize("name", NAMED)
def test_a_name_of_an_account_stays_as_the_person_wrote_it(name):
    assert in_own_words(name) == name


def test_the_chosen_account_reaches_no_model(db, founder, web):
    data = FakeData()
    data.share("AAA", start=D.today() - timedelta(30), days=20, price=100)
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "AAA", "quantity": 7, "account": "AB12-CD34"},
        {"symbol": "AAA", "quantity": 5, "account": "ABC123"}])  # fmt: skip
    for account in ("AB12-CD34", "ab12-cd34", "ABC123"):
        groq = Fake(Reply(text="You hold one share."))
        run = run_capability(db, founder, "portfolio.health", {"account": account}, data=data,
                             groq=groq, explain=True)  # fmt: skip
        assert run["result"]["status"] != "not_available", run
        assert groq.seen and account.upper() not in str(groq.seen).upper()


# Dollars are not rupees


def _abroad(db, founder, settings, monkeypatch, column, said, exchange="NYSE"):
    if why := sandbox.unavailable():
        pytest.skip(why)
    monkeypatch.setattr(view, "local_day", lambda market: D(2026, 12, 25))
    head = ["Symbol", "Exchange", "Trade Date", "Side", "Quantity", "Price", column]
    rows = [
        ["ZZUS", exchange, "2026-05-04", "buy", 1, 100, said],
        ["ZZUS", exchange, "2026-06-01", "sell", 1, 150, said],
        ["AAA", "NSE", "2026-05-04", "buy", 1, 100, "INR"],
        ["AAA", "NSE", "2026-06-01", "sell", 1, 90, "Rs."],
    ]  # fmt: skip
    store.use(settings.finbuzz_data_dir)
    kept = store.save(db, founder, "made-up.csv", make.csv([head, *rows]))
    data = FakeData(today=D(2026, 12, 25))
    for symbol in ("AAA", "ZZUS"):
        data.share(symbol, start=D(2025, 1, 1), days=516, price=100)
    given = {"file": str(kept.id), "year": "2026-27", "resident": True}
    return run_capability(db, founder, "tax.india", given, data=data)


@pytest.mark.parametrize("column, said", [
    ("Currency", "USD"), ("Currency", "US$"), ("Currency", "$"), ("Trade Currency", "usd"),
    ("CCY", "GBX"), ("Currency", "US Dollar"), ("Price Currency", "USD"),
    ("Currency of price", "(USD)"), ("price_ccy", "usd."),
])  # fmt: skip
def test_a_trade_in_other_money_is_no_rupee_gain(db, founder, settings, monkeypatch, column, said):
    run = _abroad(db, founder, settings, monkeypatch, column, said)
    assert facts(run)["Short-term gains"] == -10, run


def test_a_trade_abroad_that_names_no_money_is_no_rupee_gain(db, founder, settings, monkeypatch):
    run = _abroad(db, founder, settings, monkeypatch, "Currency", "")
    assert facts(run)["Short-term gains"] == -10, run
    assert "without a price in rupees" in str(run["result"]["payload"]["notes"])


@pytest.mark.parametrize(
    "column",
    [
        "currency",
        "Trade Currency",
        "CCY",
        "Price Currency",
        "price_currency",
        "Currency (Price)",
        "PriceCurrency",
        "Amount Currency",
        "Price Ccy.",
        "Curr.",
        "Traded currency code",
    ],
)
def test_a_pasted_trade_in_dollars_is_no_rupee_gain(db, founder, column):
    text = (f"symbol,trade_date,side,quantity,price,{column}\n"
            "ZZUS,2026-05-04,buy,1,100,USD\nZZUS,2026-06-01,sell,1,150,USD")  # fmt: skip
    for service, given in (("tax.india", {"year": "2026-27", "resident": True}),
                           ("risk.trade_coach", {"market": "IN"})):  # fmt: skip
        run = run_capability(db, founder, service, {"trades": text, **given}, data=FakeData())
        assert "USD" in run["reason"], run


# Splits and bonuses of one account


def _doubled(rows: list[dict], db, founder, web, data=None) -> tuple[dict, FakeData]:
    """A 1-for-2 bonus and then a 2-for-1 split, both after the count."""
    today = D.today()
    if data is None:
        data = FakeData()
    count = len([d for d in weekdays(D(2026, 1, 1), 700) if d <= today])
    data.share("AAA", start=D(2026, 1, 1), closes=[1200] * count)
    data.bonus("AAA", today - timedelta(20), 1.5)
    data.split("AAA", today - timedelta(10), 2)
    saved(db, web, founder, data=data, holdings=rows, counted_on=str(today - timedelta(30)))
    return run_capability(db, founder, "portfolio.health", {}, data=data), data


@pytest.mark.parametrize("accounts, count", [
    (("AB1234", "AB1234"), 6), (("", ""), 6), (("AB1234", "CD5678"), 4),
])  # fmt: skip
def test_a_part_of_a_share_is_cut_from_the_account_not_from_each_row(
    db, founder, web, accounts, count
):  # fmt: skip
    run, _ = _doubled(
        [{"symbol": "AAA", "quantity": 1, "average_cost": cost, "account": account}
         for cost, account in zip((300, 600), accounts, strict=True)],
        db, founder, web,
    )  # fmt: skip
    row = table(run, "Holdings")[0]
    assert Decimal(row[3]) == count, run
    # What was paid is shared among the shares, the part paid in money left aside.
    assert Decimal(facts(run)["Value today"]) == count * 400
    if count == 6:
        assert Decimal(facts(run)["Gain on paper"]) == 6 * 400 - 900


@pytest.mark.parametrize("missing", ["no list", "half a list"])
def test_a_split_whose_parts_are_not_known_gives_no_number(db, founder, web, missing):
    class Unlisted(FakeData):
        def actions(self, symbol, *, market="IN", known_on=None):
            if missing == "no list":
                raise DataGap("no_data", "the list of splits cannot be read")
            found = super().actions(symbol, market=market, known_on=known_on)
            return Listed(list(found)[:1])

    run, _ = _doubled([{"symbol": "AAA", "quantity": 1, "average_cost": 3000}], db, founder, web,
                      Unlisted())  # fmt: skip
    said = payload(run)
    assert facts(run).get("Value today") is None, run
    assert run["result"]["reason_code"] == "actions_unsure", run
    assert any("AAA" in n and "not worked out" in n for n in said["notes"]), said["notes"]


# A fee on a day when the money left


@pytest.mark.parametrize("sold, fee_on, bought_again", [
    (10, 40, True), (9, 40, True), (10, 45, True), (9, 40, False),
])  # fmt: skip
def test_a_fee_is_a_part_of_the_money_that_was_at_work(
    db, founder, web, sold, fee_on, bought_again
):  # fmt: skip
    today = D.today()
    data, days = FakeData(), [d for d in weekdays(today - timedelta(120), 90) if d <= today]
    for name in ("AAA", "NIFTYBEES"):
        data.share(name, start=days[0], days=len(days), price=100)

    def deal(day, side, quantity):
        return {"day": str(days[day]), "side": side, "symbol": "AAA", "quantity": quantity,
                "price": 100, "charges": 0}  # fmt: skip

    trades = [deal(5, "buy", 10), deal(40, "sell", sold)]
    trades += [deal(50, "buy", sold)] if bought_again else []
    held = 10 if bought_again else 10 - sold
    saved(db, web, founder, data=data, holdings=[{"symbol": "AAA", "quantity": held}],
          trades=trades, income=[{"day": str(days[fee_on]), "amount": -100}])  # fmt: skip
    run = run_capability(db, founder, "portfolio.returns", {}, data=data)
    assert facts(run)["Time-weighted return"] == round(100 * (1000 / 1100 - 1), 2), run
    assert payload(run)["charts"][0]["series"]["Portfolio"][-1] == round(100000 / 1100, 3)


def test_a_fee_when_nothing_is_held_or_was_yet_held_is_still_a_loss():
    held = pf.Day(Decimal(1000), Decimal(0), Decimal(1000), Decimal(1000))
    sold = pf.Day(Decimal(0), Decimal(1000), Decimal(0), fee=Decimal(100))
    later = pf.Day(Decimal(0), Decimal(0), Decimal(0), fee=Decimal(100))
    one = 1000 / 1100
    assert pf.growth({D(2026, 1, 1): held, D(2026, 2, 1): sold}) == pytest.approx(one)
    days = {D(2026, 1, 1): held, D(2026, 2, 1): sold, D(2026, 3, 1): later}
    assert pf.growth(days) == pytest.approx(one * one)
    early = pf.Day(Decimal(0), Decimal(0), Decimal(0), fee=Decimal(100))
    assert pf.growth({D(2025, 1, 1): early, D(2026, 1, 1): held}) == pytest.approx(one)


# Charges that the rows state, and a sum that was entered


@pytest.mark.parametrize("second, entered, result, note", [
    (("0", "0"), "10", -5, ""),
    (("0", "0"), "99", -5, "is not used"),
    (("", ""), "30", -25, "shared out over those that state none"),
    (("", ""), "10", -5, ""),
    (("", ""), "4", -5, "more than the"),
])  # fmt: skip
def test_the_charges_of_a_row_are_its_own(db, founder, second, entered, result, note):
    text = (
        "symbol,trade_date,side,quantity,price,charges\n"
        "AAA,2026-05-04,buy,1,100,5\nAAA,2026-05-05,sell,1,105,5\n"
        "BBB,2026-05-06,buy,1,1000,{}\nBBB,2026-05-07,sell,1,1000,{}"
    ).format(*second)
    run = run_capability(db, founder, "risk.trade_coach", {"trades": text, "charges": entered},
                         data=FakeData())  # fmt: skip
    said = payload(run)
    assert facts(run)["Result after charges"] == result, run
    # The first trade lost 5 whatever was entered: it is no win.
    assert facts(run)["Win rate"] == 0
    assert note in " ".join(said["notes"]), said["notes"]


# One trade without a time does not undo the times of the others


BLANK_LATER = {
    "a sale of the next day": [["2026-05-05", "", "sell", 1, 150]],
    "a purchase of the same day": [["2026-05-04", "", "buy", 1, 300],
                                   ["2026-05-05", "10:00:00", "sell", 1, 150]],
    "another share of that day": [["2026-05-04", "", "buy", 1, 9, "BBB"],
                                  ["2026-05-05", "10:00:00", "sell", 1, 150]],
}  # fmt: skip


@pytest.mark.parametrize("later", BLANK_LATER)
def test_a_blank_time_leaves_the_other_times_in_force(db, founder, settings, monkeypatch, later):
    rows = [
        [(*x, "AAA")[5] if len(x) > 5 else "AAA", "AA1234", *x[:5]]
        for x in (["2026-05-04", "14:00:00", "buy", 1, 200],
                  ["2026-05-04", "09:20:00", "buy", 1, 100], *BLANK_LATER[later])
    ]  # fmt: skip
    run = _tax(db, founder, settings, monkeypatch, rows)
    assert facts(run)["Short-term gains"] == 50, run
    head = "symbol,account,trade_date,trade time,side,quantity,price\n"
    text = head + "\n".join(",".join(map(str, r)) for r in rows)
    fills, _ = tradebook.read(text)
    assert [f.price for f in fills if f.symbol == "AAA"][:2] == [100, 200]


@pytest.mark.parametrize(("text", "paid"), [
    ("Dividend 50% on face value Rs 10 and Special Dividend Rs 2", 7),
    ("Dividend 50% on face value Rs 10 & Special Dividend Rs 2 Per Share", 7),
    ("Special Dividend Rs 2 Per Share and Final Dividend 50% on face value Rs 10", 7),
    ("Dividend 50% and Special Dividend 20% on face value Rs 10", 7),
    ("Interim Dividend Rs 2, Final Dividend 50% on FV Rs 10", 7),
])  # fmt: skip
def test_two_dividends_in_one_sentence_are_both_paid(text, paid):
    assert read_purpose(text) == [("dividend", paid)]


@pytest.mark.parametrize("text", [
    "Dividend 50% and Special Dividend Rs 2 Per Share",
    "Dividend 50% on face value Rs 10 and Special Rs 2",
    "Dividend 50% and Special 20% on face value Rs 10",
])  # fmt: skip
def test_a_dividend_that_is_not_told_whole_gives_no_amount(text):
    assert read_purpose(text) == [] and kinds_of(text) == {"dividend"}


# Money that goes out and comes back on one day


def _day(paid, got, value, fresh=None, **more) -> pf.Day:
    numbers = (paid, got, value, paid if fresh is None else fresh)
    return pf.Day(*map(Decimal, numbers), **{k: Decimal(v) for k, v in more.items()})


@pytest.mark.parametrize("flows, grown", [
    ((1000, 1100, 1000, 1000, 100, 100), 1),  # sold and bought again
    ((1000, 100, 2000, 1000, 100, 100), 1),  # new money
    ((0, 100, 1000, 0, 100, 100), 1),
    ((0, 100, 1000, 0, 40, 100), 1.06),
    ((1000, 1000, 1000, 1000, 100, 0), 1000 / 1100),
    ((2000, 1000, 2000, 2000, 100, 0), 2000 / 2100),
    ((1000, 1000, 1000, 1000, 0, 0), 1),
])  # fmt: skip
def test_the_flows_of_one_day_are_set_against_each_other(flows, grown):
    *day, fee, income = flows
    days = {D(2026, 1, 1): _day(1000, 0, 1000), D(2026, 2, 2): _day(*day, fee=fee, income=income)}
    assert pf.growth(days) == pytest.approx(grown)


@pytest.mark.parametrize("interest, fee, again, grown", [
    (100, 100, True, 0), (100, 100, False, 0), (150, 50, True, 10), (0, 100, True, -9.09),
])  # fmt: skip
def test_interest_and_a_fee_of_one_day_are_set_against_each_other(
    db, founder, web, interest, fee, again, grown
):  # fmt: skip
    today = D.today()
    data, days = FakeData(), [d for d in weekdays(today - timedelta(120), 90) if d <= today]
    data.share("AAA", start=days[0], days=len(days), price=100)

    def deal(day, side):
        return {"day": str(days[day]), "side": side, "symbol": "AAA", "quantity": 10,
                "price": 100, "charges": 0}  # fmt: skip

    trades = [deal(5, "buy"), *([deal(40, "sell"), deal(40, "buy")] if again else [])]
    income = [{"day": str(days[40]), "amount": a} for a in (interest, -fee) if a]
    saved(db, web, founder, data=data, holdings=[{"symbol": "AAA", "quantity": 10}],
          trades=trades, income=income)  # fmt: skip
    run = run_capability(db, founder, "portfolio.returns", {}, data=data)
    assert facts(run)["Time-weighted return"] == grown, run


# A split or bonus that nobody can read


class Unlisted(FakeData):
    """The prices show the bonus and the split, but the list has only the first `keep` of them."""

    keep: int | None = 0
    """None: there is no list at all."""

    def actions(self, symbol, *, market="IN", known_on=None):
        if self.keep is None:
            raise DataGap("no_data", "the list of splits cannot be read")
        found = super().actions(symbol, market=market, known_on=known_on)
        return Listed(list(found)[: self.keep])


def _unread(db, founder, web, keep) -> FakeData:
    today, data = D.today(), Unlisted()
    data.keep = keep
    trades = [{"day": str(today - timedelta(60)), "side": "buy", "symbol": "AAA", "quantity": 1,
               "price": 1200, "charges": 0}]  # fmt: skip
    _bonus_and_split(data)
    saved(db, web, founder, data=data, counted_on=str(today - timedelta(30)), trades=trades,
          holdings=[{"symbol": "AAA", "quantity": 1, "average_cost": 1200}])  # fmt: skip
    return data


def _bonus_and_split(data: FakeData) -> None:
    """One share for two, then two for one."""
    today = D.today()
    count = len([d for d in weekdays(D(2026, 1, 1), 700) if d <= today])
    data.share("AAA", start=D(2026, 1, 1), closes=[1200] * count)
    data.bonus("AAA", today - timedelta(20), 1.5)
    data.split("AAA", today - timedelta(10), 2)


@pytest.mark.parametrize("keep", [0, 1, None])
def test_no_return_is_worked_out_from_a_number_of_shares_that_nobody_knows(db, founder, web, keep):
    data = _unread(db, founder, web, keep)
    for service in ("portfolio.returns", "portfolio.explain_return"):
        run = run_capability(db, founder, service, {}, data=data)
        assert run["result"]["status"] == "not_evaluable", run
        assert "split or bonus" in run["reason"], run


@pytest.mark.parametrize("keep", [0, 1, None])
def test_what_a_sale_would_be_taxed_is_not_worked_out_from_it(db, founder, web, keep):
    data = _unread(db, founder, web, keep)
    given = {
        "portfolio": "Main",
        "symbol": "AAA",
        "quantity": 1,
        "price": 400,
        "bought": str(D.today() - timedelta(60)),
        "resident": True,
    }
    run = run_capability(db, founder, "tax.if_i_sell", given, data=data)
    assert run["result"]["status"] == "not_evaluable" and "split or bonus" in run["reason"], run


@pytest.mark.parametrize("keep", [0, 1, None])
def test_such_a_share_does_not_agree_with_its_trades(db, founder, web, keep):
    data = _unread(db, founder, web, keep)
    run = run_capability(db, founder, "portfolio.reconcile", {}, data=data)
    assert facts(run)["Shares that agree"] == 0 and not facts(run)["The review may go on"], run
    assert table(run, "Cost")[0][2:] == [None, None]


@pytest.mark.parametrize("keep", [0, 1, None])
def test_the_tax_and_the_habits_of_trades_around_such_a_split_say_so(db, founder, keep):
    data = Unlisted(today=D(2026, 12, 25))
    data.keep = keep
    data.share("AAA", start=D(2025, 1, 1), days=500, price=1200)
    data.bonus("AAA", D(2026, 6, 1), 1.5)
    data.split("AAA", D(2026, 7, 1), 2)
    text = ("symbol,trade_date,side,quantity,price\n"
            "AAA,2026-05-04,buy,1,1200\nAAA,2026-08-03,sell,1,400")  # fmt: skip
    given = {"trades": text, "year": "2026-27", "resident": True}
    run = run_capability(db, founder, "tax.india", given, data=data)
    assert facts(run).get("Short-term gains") in (None, 0), run
    assert "split or bonus" in str(run["result"]), run
    run = run_capability(db, founder, "risk.trade_coach", {"trades": text}, data=data)
    assert run["result"]["status"] == "not_evaluable" and "split or bonus" in run["reason"], run


# One account in several saved portfolios


def _apart(db, founder, web, held: dict[str, list[tuple]], ago=None) -> FakeData:
    """Each portfolio has rows of an account, its shares and what one cost."""
    today, data = D.today(), FakeData()
    _bonus_and_split(data)
    for name, rows in held.items():
        counted = today - timedelta((ago or {}).get(name, 30))
        saved(db, web, founder, name=name, data=data, counted_on=str(counted), holdings=[
            {"symbol": "AAA", "quantity": n, "average_cost": c, "account": a} for a, n, c in rows
        ])  # fmt: skip
    return data


def _count(db, founder, data, **given):
    run = run_capability(db, founder, "portfolio.health", {"portfolio": "*", **given}, data=data)
    value = facts(run).get("Value today")
    return run, None if value is None else Decimal(value) / 400


@pytest.mark.parametrize("held, together", [
    ({"One": [("AB1234", 1, 300)], "Two": [("AB1234", 1, 600)]}, 6),
    ({"One": [("AB1234", 1, 300)], "Two": [("ab-1234", 1, 600)]}, 6),
    ({"One": [("AB1234", 1, 300)], "Two": [("CD5678", 1, 600)]}, 4),
    ({"One": [("AB1234", 1, 300), ("CD5678", 1, 9)], "Two": [("AB1234", 2, 600)]}, 10),
    ({"One": [("AB1234", 2, 300)], "Two": [("AB1234", 4, 600)]}, 18),
])  # fmt: skip
def test_the_shares_of_one_account_are_cut_together_over_all_portfolios(
    db, founder, web, held, together
):  # fmt: skip
    data = _apart(db, founder, web, held)
    run, count = _count(db, founder, data)
    assert count == together, run
    # Looked at one by one they make the same sum.
    assert sum(_count(db, founder, data, portfolio=n)[1] for n in held) == together
    if together in (6, 18):  # Nothing is paid in money for a part of a share.
        paid = sum(n * c for rows in held.values() for _, n, c in rows)
        assert Decimal(facts(run)["Gain on paper"]) == together * 400 - paid


def test_a_cost_stays_with_its_portfolio_where_nothing_is_cut(db, founder, web):
    data = _apart(db, founder, web, {"One": [("AB1234", 2, 300)], "Two": [("AB1234", 4, 600)]})
    run, _ = _count(db, founder, data, portfolio="One")
    assert Decimal(facts(run)["Gain on paper"]) == 6 * 400 - 600, run


@pytest.mark.parametrize("held, ago", [
    ({"One": [("", 1, 300)], "Two": [("", 1, 600)]}, {}),
    ({"One": [("AB1234", 1, 300)], "Two": [("", 1, 600)]}, {}),
    ({"One": [("AB1234", 1, 300)], "Two": [("AB1234", 1, 600)]}, {"Two": 15}),
])  # fmt: skip
def test_a_part_of_a_share_that_may_belong_to_two_portfolios_gives_no_number(
    db, founder, web, held, ago
):  # fmt: skip
    data = _apart(db, founder, web, held, ago)
    account = held["One"][0][0]
    for given in ({}, {"portfolio": "One"}, {"portfolio": "One", "account": account}):
        run, count = _count(db, founder, data, **given)
        assert count is None, run
        assert run["result"]["reason_code"] == "actions_unsure", run
        assert "not worked out" in str(payload(run)["notes"])


def test_whole_shares_need_no_name_of_the_account(db, founder, web):
    data = _apart(db, founder, web, {"One": [("", 2, 300)], "Two": [("", 2, 600)]})
    assert _count(db, founder, data)[1] == 12


# Money that pasted trades name in some other column


@pytest.mark.parametrize("more, said", [
    ("exchange", "NYSE"), ("Exch.", "nasdaq"), ("isin", "US0378331005"),
    ("Price Currency,Settlement Currency", "USD,INR"),
])  # fmt: skip
def test_a_pasted_trade_abroad_is_no_rupee_gain(db, founder, more, said):
    text = (f"symbol,trade_date,side,quantity,price,{more}\n"
            f"ZZUS,2026-05-04,buy,1,100,{said}\nZZUS,2026-06-01,sell,1,150,{said}")  # fmt: skip
    for service, given in (("tax.india", {"year": "2026-27", "resident": True}),
                           ("risk.trade_coach", {"market": "IN"})):  # fmt: skip
        run = run_capability(db, founder, service, {"trades": text, **given}, data=FakeData())
        assert run["reason"] and run["result"]["payload"] is None, run


def test_pasted_trades_in_rupees_are_read(db, founder):
    text = ("symbol,trade_date,side,quantity,price,exchange,Price Currency,Currency Rate\n"
            "AAA,2026-05-04,buy,1,100,NSE,INR,1\nAAA,2026-06-01,sell,1,150,NSE,Rs.,1")  # fmt: skip
    run = run_capability(db, founder, "risk.trade_coach", {"trades": text}, data=FakeData())
    assert facts(run)["Result before charges"] == 50, run

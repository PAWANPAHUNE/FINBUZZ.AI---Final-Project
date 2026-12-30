"""The seven faults that the fourth review left. All data is made up."""

# ruff: noqa: F811  (the fixture that is imported is named again by each test that uses it)

from __future__ import annotations

from datetime import date as D
from datetime import timedelta

import pytest

from finbuzz.files import accounts, private, store
from finbuzz.files.holdings import abroad
from finbuzz.services.risk import tradebook

from . import file_samples as make
from .fake_data import FakeData
from .portfolio_help import facts, payload, saved
from .service_help import run_capability
from .test_money_files import _read
from .test_money_sums import Unlisted, _bonus_and_split, _count, web  # noqa: F401


@pytest.mark.parametrize("account", [
    "AB12      CD34", "AB12 - - - - - - CD34", "AB12\n\n\n......CD34",
])  # fmt: skip
def test_no_run_of_signs_inside_a_number_keeps_it_whole(account):
    assert private.in_own_words(account) == "...CD34"
    assert "AB12" not in private.hide(f"my account {account.replace(chr(10), ' ')} is here")


@pytest.mark.parametrize("text", [
    "folio 123456      789012", "Client ID: 1234 -- -- 5678", "demat IN300123      12345678",
    "Account 123456 150000",
])  # fmt: skip
def test_no_run_inside_a_number_of_digits_in_a_text(text):
    hidden = private.hide(text)
    assert "..." in hidden
    assert not any(part in hidden for part in ("123456", "300123", "1234 "))


@pytest.mark.parametrize("label", [
    "Carried Forward (Equities)", "Brought forward - NSE holdings", "Total b/f [Demat]",
])  # fmt: skip
def test_a_qualifier_does_not_make_a_carried_line_a_holding(label):
    found = _read([["Symbol", "Quantity", "Value"], ["INFY", 1, 100], ["TCS", 1, 200],
                   [label, 2, 300]])  # fmt: skip
    assert sum(h.value for h in found.holdings) == 300


@pytest.mark.parametrize("label", ["Total (Equities)", "Grand Total - Demat", "Total: NSE"])
def test_a_qualifier_does_not_make_a_total_a_holding(label):
    found = _read([["Symbol", "Quantity", "Value"], ["INFY", 1, 100], ["TCS", 1, 200],
                   [label, 2, 300]])  # fmt: skip
    assert sum(h.value for h in found.holdings) == 300


@pytest.mark.parametrize("exchange", ["NYSE", "NasdaqGS", "Tokyo Stock Exchange"])
def test_the_money_of_the_settlement_says_nothing_about_a_price_abroad(exchange):
    text = ("symbol,date,side,quantity,price,exchange,Settlement Currency\n"
            f"AAPL,2026-01-05,buy,1,100,{exchange},INR\n")  # fmt: skip
    assert tradebook.currencies(text) == {tradebook.FOREIGN}
    found = _read([
        ["Symbol", "Trade Date", "Side", "Quantity", "Price", "Exchange", "Settlement Currency"],
        ["AAPL", "2026-01-05", "buy", 1, 100, exchange, "INR"],
    ])  # fmt: skip
    assert [t.currency for t in found.trades] == [""]
    assert abroad(exchange.upper(), "")


@pytest.mark.parametrize("exchange", ["NSE", "BSE", "NSE_EQ", "", "XNSE"])
def test_exchanges_of_india_are_not_abroad(exchange):
    assert not abroad(exchange, "")


def test_a_price_currency_of_rupees_counts_abroad():
    text = ("symbol,date,side,quantity,price,exchange,Price Currency\n"
            "AAPL,2026-01-05,buy,1,100,NYSE,INR\n")  # fmt: skip
    assert tradebook.currencies(text) == {"INR"}


def test_an_account_is_one_however_it_is_written_and_two_that_end_alike_are_two(settings):
    store.use(settings.finbuzz_data_dir)
    one = accounts.who("AB1234")
    assert accounts.who("...1234", accounts.who("ab-1234").number) == one
    assert accounts.who(" ab 1234 ") == one
    assert accounts.who("CD1234") != one and not accounts.may_be(one, accounts.who("CD1234"))
    for other in ("Zerodha AB1234", "...1234", "XXXX1234", "Zerodha"):
        assert accounts.who(other) != one and accounts.may_be(one, accounts.who(other))


def _portfolios(db, founder, web, settings, held: dict[str, tuple[str, str]], more=0):
    """One share in each portfolio, typed by hand or read from a statement. `more`: shares that
    the second one has beside it."""
    store.use(settings.finbuzz_data_dir)
    data = FakeData()
    _bonus_and_split(data)
    counted = str(D.today() - timedelta(30))
    for n, (name, (way, account)) in enumerate(held.items()):
        shares = 1 + more * n
        if way == "typed":
            given = {"holdings": [{"symbol": "AAA", "quantity": shares, "average_cost": 300,
                                   "account": account}]}  # fmt: skip
        else:
            sheet = [
                ["Symbol", "Account", "Quantity", "Average Price"],
                ["AAA", account, shares, 300],
            ]
            given = {"file": str(store.save(db, founder, f"{name}.csv", make.csv(sheet)).id)}
        saved(db, web, founder, name=name, data=data, counted_on=counted, **given)
    return data


@pytest.mark.parametrize("one, two, shares", [
    (("file", "AB1234"), ("typed", "AB1234"), 6),
    (("file", "AB123456"), ("typed", "ab-123456"), 6),
    (("file", "1208160012345678"), ("typed", "12081600 12345678"), 6),
    (("file", "AB1234"), ("file", "CD1234"), 4),
    (("file", "AB1234"), ("typed", "CD1234"), 4),
    (("file", "XY991234"), ("file", "ZZ001234"), 4),
    # Neither is sure to be the other, so there is no number.
    (("file", "AB1234"), ("typed", "XXXX1234"), None),
    (("typed", "AB1234"), ("typed", "Zerodha AB1234"), None),
    (("file", "AB1234"), ("typed", "Zerodha"), None),
])  # fmt: skip
def test_an_account_is_known_whether_typed_or_imported(
    db, founder, web, settings, one, two, shares
):  # fmt: skip
    data = _portfolios(db, founder, web, settings, {"One": one, "Two": two})
    run, count = _count(db, founder, data)
    assert count == shares, run
    if shares is None:
        assert "not worked out" in str(payload(run)["notes"])
    # A number that a file gave is kept nowhere in full.
    kept = run_capability(db, founder, "portfolio.show", {"portfolio": "One"}, data=data)
    if one[0] == "file" and len(one[1]) > 4:
        assert one[1] not in str(payload(kept))


@pytest.mark.parametrize("first, second", [
    ("Zerodha", "zerodha"), ("Zerodha ", " ZERODHA"), ("Angel One", "angelone"),
])  # fmt: skip
def test_the_case_and_spaces_of_an_account_name_drop_no_holding(
    db, founder, web, settings, first, second
):  # fmt: skip
    # Three shares, so that a part of one is cut and every portfolio is read again.
    data = _portfolios(db, founder, web, settings,
                       {"One": ("typed", first), "Two": ("typed", second)}, more=1)  # fmt: skip
    for given in ({}, {"account": first.upper()}):
        run, count = _count(db, founder, data, **given)
        assert count == 8, run


# The charges of a trade that is left out


@pytest.mark.parametrize("entered, result", [(80, 30), (60, 50), (100, 10)])
def test_the_charges_of_a_share_that_is_left_out_stay_its_own(db, founder, entered, result):
    data = Unlisted(today=D(2026, 12, 25))
    data.keep = 0
    for name in ("AAA", "BBB"):
        data.share(name, start=D(2025, 1, 1), days=500, price=100)
    data.bonus("AAA", D(2026, 6, 1), 1.5)
    data.split("AAA", D(2026, 7, 1), 2)
    text = ("symbol,trade_date,side,quantity,price,charges\n"
            "AAA,2026-05-04,buy,1,100,30\nAAA,2026-08-03,sell,1,100,30\n"
            "BBB,2026-05-04,buy,1,100,\nBBB,2026-08-03,sell,1,150,")  # fmt: skip
    run = run_capability(
        db, founder, "risk.trade_coach", {"trades": text, "charges": entered}, data=data
    )
    assert facts(run)["Result after charges"] == result, run


@pytest.mark.parametrize("exchange", ["NYSE", "NASDAQ", "HKEX"])
def test_a_dollar_trade_settled_in_rupees_gives_no_rupee_gain(db, founder, exchange):
    text = ("symbol,trade_date,side,quantity,price,exchange,Settlement Currency\n"
            f"AAPL,2026-01-05,buy,1,100,{exchange},INR\n"
            f"AAPL,2026-02-05,sell,1,150,{exchange},INR")  # fmt: skip
    run = run_capability(db, founder, "risk.trade_coach", {"trades": text}, data=FakeData())
    assert run["result"]["status"] == "not_evaluable" and "foreign money" in run["reason"], run


# What a second look at these repairs found


@pytest.mark.parametrize("one, two", [
    ("Zerodha (1)", "Zerodha (2)"), ("...1234 (1)", "...1234 (2)"), ("Folio (1)", "Folio (2)"),
])  # fmt: skip
def test_accounts_told_apart_by_a_number_in_brackets_stay_two(settings, one, two):
    store.use(settings.finbuzz_data_dir)
    assert accounts.who(one) != accounts.who(two)
    shown = accounts.spellings([(one, ""), (two, "")])
    assert shown[one, ""] != shown[two, ""]


def test_two_short_forms_of_one_portfolio_stay_two(db, founder, web, settings):
    store.use(settings.finbuzz_data_dir)
    data = FakeData()
    _bonus_and_split(data)
    held = [{"symbol": "AAA", "quantity": 1, "average_cost": 300, "account": a}
            for a in ("...1234 (1)", "...1234 (2)")]  # fmt: skip
    saved(db, web, founder, name="One", data=data, holdings=held,
          counted_on=str(D.today() - timedelta(30)))  # fmt: skip
    run, count = _count(db, founder, data)
    assert count == 4, run


@pytest.mark.parametrize("one, two", [
    ("Zerodha AB1234", "Zerodha"), ("AB123456", "Zerodha ...3456"), ("AB1234", "1234"),
])  # fmt: skip
def test_what_may_be_one_account_is_not_taken_for_two(settings, one, two):
    store.use(settings.finbuzz_data_dir)
    assert accounts.may_be(accounts.who(one), accounts.who(two))


@pytest.mark.parametrize("exchange", ["NYSE", "NASDAQ", "HKEX"])
def test_a_holding_abroad_is_not_saved_as_rupees(db, founder, settings, exchange):
    store.use(settings.finbuzz_data_dir)
    sheet = [["Symbol", "Exchange", "Quantity", "Average Price"], ["AAPL", exchange, 1, 100]]
    kept = store.save(db, founder, "made-up.csv", make.csv(sheet))
    given = {"name": "One", "file": str(kept.id)}
    run = run_capability(db, founder, "portfolio.save", given, data=FakeData())
    assert "foreign money" in run["reason"], run


@pytest.mark.parametrize("chosen", ["AB1234", "ab-1234", "...1234"])
def test_an_account_is_found_by_the_name_that_was_typed(db, founder, web, settings, chosen):
    data = _portfolios(db, founder, web, settings,
                       {"One": ("file", "AB1234"), "Two": ("typed", "AB1234")})  # fmt: skip
    run, count = _count(db, founder, data, account=chosen)
    assert count == 6, run


@pytest.mark.parametrize("text", ["5000 + 2000 = 7000", "2500 + 1000 + 3500", "4000 = 4000 = 4000"])
def test_a_sum_that_is_written_out_is_no_number_of_a_person(text):
    assert private.hide(text) == text


@pytest.mark.parametrize("account", ["AB12      3456", "XY1        98765", "ABC123   456789"])
def test_a_number_split_by_spaces_in_a_text_is_cut_whole(account):
    whole = "".join(account.split())
    assert private.hide(f"my account {account} is here") == f"my account ...{whole[-4:]} is here"


def test_an_account_that_a_file_only_names_is_the_one_typed(db, founder, web, settings):
    data = _portfolios(db, founder, web, settings,
                       {"One": ("file", "Zerodha"), "Two": ("typed", "zerodha")})  # fmt: skip
    run, count = _count(db, founder, data)
    assert count == 6, run


@pytest.mark.parametrize("text", [
    "Aadhaar 2000 3000 4000", "folio 1234000 5678000", "Account AB1000 CD2000",
])  # fmt: skip
def test_an_account_number_that_ends_in_zeros_is_still_cut(text):
    assert "..." in private.hide(text)

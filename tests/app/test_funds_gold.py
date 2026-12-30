"""ETF prices, gold in its forms and the overlap of two funds, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.files.reader import Document
from finbuzz.files.reader import Table as Sheet
from finbuzz.services.funds import etf, gold, metal, overlap
from finbuzz.services.kit import CannotDo

from .fake_data import FakeData
from .test_funds_returns import ask, fact, growing, made, notes, refused, table

TODAY = D(2026, 12, 24)
ETF = "140084"


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (etf, gold, metal):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def nifty(prices, values, start=D(2026, 12, 21), index=None):
    fake = made(ETF, values, start, "Alpha Nifty 50 ETF")
    fake.share("ALPHAETF", kind="etf", closes=prices, start=start)
    if index:
        fake.share("NIFTY50", kind="index", closes=index, start=start)
    return fake


def test_an_etf_above_its_value_by_hand(db, founder):
    fake = nifty([100, 101, 103], [100, 100, 100])
    result = ask(db, founder, "etf_price", fake, symbol="ALPHAETF", fund=ETF)
    assert fact(result, "Price against value") == 3
    assert fact(result, "Usual difference") == 1
    assert fact(result, "Days more than one percent apart") == 1
    assert table(result, "Widest days")[0] == ["2026-12-23", 103, 100, 3]
    assert "cost 3% more" in result["payload"]["headline"]


def test_a_price_and_the_value_of_another_fund_are_refused(db, founder):
    fake = nifty([100, 101, 103], [1000, 1001, 1002])
    assert refused(db, founder, "etf_price", fake, symbol="ALPHAETF", fund=ETF)[0] == "other_fund"


def test_an_old_value_is_called_old(db, founder):
    fake = nifty([100, 101], [100, 101], start=D(2026, 12, 7))
    assert ask(db, founder, "etf_price", fake, symbol="ALPHAETF", fund=ETF)["status"] == "stale"


def test_how_closely_an_etf_follows(db, founder):
    start = D(2025, 6, 2)
    index, value = growing(0.10, start, TODAY), growing(0.11, start, TODAY)
    fake = nifty(value, value, start, index)
    result = ask(db, founder, "etf_price", fake, symbol="ALPHAETF", fund=ETF, index="NIFTY50",
                 days=560)  # fmt: skip
    assert fact(result, "Behind or ahead of the index a year") == pytest.approx(1, abs=0.02)
    assert fact(result, "Unsteadiness against the index") < 0.05
    assert "without dividends" in notes(result)


# Gold


def test_gold_side_by_side_by_hand(db, founder):
    """A bond with one year left: 100 grams' worth of gold at 10,000, bought at 9,800, issue price
    5,000. Gold stays. Interest 2.5% of 5,000 = 125 in two halves, one of them in half a year."""
    result = ask(db, founder, "gold", FakeData(today=TODAY), gold_price=10000, top_rate=30,
                 etfs="GOLDX, 0.01, 1, 100", bonds="SGBX, 5000, 2027-12-24, 9800")  # fmt: skip
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert rows["GOLDX"][1:4] == [10000, 0, 1]
    assert rows["SGBX"][1:3] == [9800, -2]
    assert rows["SGBX"][4] == round(125 / 9800 * 100, 2) == 1.28
    # The ETF loses its cost: -1%. A loss is not taxed.
    assert rows["GOLDX"][6:] == [-1, -1]
    # 9800 -> 62.5 after half a year and 10,062.5 after one: about 3.33%.
    x = 1.0333
    assert 62.5 / x**0.4986 + 10062.5 / x == pytest.approx(9800, abs=1)
    assert rows["SGBX"][6] == pytest.approx(3.33, abs=0.02)
    # Tax: 31.2% of the interest; the gain of 200 is held exactly twelve months, so not longer
    # than twelve: 31.2% again. 43 + 9,980.6 (10,000 - 62.4 + 43): about 2.29%.
    x = 1.0229
    assert 43 / x**0.4986 + (10000 - 62.4 + 43) / x == pytest.approx(9800, abs=1)
    assert rows["SGBX"][7] == pytest.approx(2.29, abs=0.02)
    assert "SGBX leaves the most after tax" in result["payload"]["headline"]


def test_wrong_grams_are_found_by_the_price_of_gold(db, founder):
    code, why = refused(db, founder, "gold", FakeData(today=TODAY), gold_price=10000,
                        etfs="GOLDX, 1, 1, 100\nGOLDY, 0.01, 1, 100")  # fmt: skip
    assert code == "price_far_off" and "GOLDX" in why


def test_an_etf_far_from_gold_is_pointed_at_and_empty_places_say_none(db, founder):
    """0.01 grams for 85: 8,500 a gram against 10,000 is 15% less. A bond may be that far off."""
    result = ask(db, founder, "gold", FakeData(today=TODAY), gold_price=10000,
                 etfs="GOLDX, 0.01, 1, 85", bonds="SGBX, 5000, 2028-12-24, 9000")  # fmt: skip
    said = " ".join(result["payload"]["notes"])
    assert "A gram in GOLDX costs 15% less" in said and "gram in SGBX" not in said
    rows = {r[0]: r for r in table(result, "Side by side")}
    assert rows["GOLDX"][4] == "none" and rows["SGBX"][3] == "none"


def test_an_etf_without_a_price_is_asked_for(db, founder):
    code, why = refused(db, founder, "gold", FakeData(today=TODAY), gold_price=10000,
                        etfs="GOLDX, 0.01, 1\nGOLDY, 0.01, 1, 100")  # fmt: skip
    assert code == "no_price" and "Enter it" in why


def test_a_bond_that_has_ended_is_refused(db, founder):
    bonds = "SGBX, 5000, 2026-12-01, 9800\nSGBY, 5000, 2028-12-01, 9800"
    why = refused(db, founder, "gold", FakeData(today=TODAY), gold_price=10000, bonds=bonds)[1]
    assert "already been paid back" in why


def test_your_metals_by_hand(db, founder):
    """12 g in an ETF and 8 g in a bond at 10,000, 500 g of silver at 100: 2,50,000 of 10,00,000."""
    held = ("GOLDX, etf, 12\nSGBX, bond, 8, issued_at: 5000, ends: 2030-01-01\n"
            "Coins, coin, 500, metal: silver")  # fmt: skip
    result = ask(db, founder, "metals_held", FakeData(today=TODAY), holdings=held,
                 gold_price=10000, silver_price=100, everything=1000000, target=15)  # fmt: skip
    assert fact(result, "Worth in all") == 250000
    assert (fact(result, "Gold"), fact(result, "Silver")) == (20, 500)
    assert fact(result, "Part of what you own") == 25
    assert fact(result, "Away from your target") == 10
    assert fact(result, "To reach the target") == -100000
    # 8 g x 5,000 x 2.5%.
    assert fact(result, "Interest of your gold bonds a year") == 1000
    assert "above the band" in result["payload"]["headline"]


def test_metals_without_a_price_are_asked_for(db, founder):
    code, why = refused(db, founder, "metals_held", FakeData(today=TODAY),
                        holdings="Coins, coin, 500, metal: silver", gold_price=10000)  # fmt: skip
    assert code == "no_price" and "silver" in why


# Overlap


LISTS = "A, HDFCBANK, 9\nA, INFY, 6\nA, ITC, 50\nB, HDFCBANK, 8\nB, INFY, 7\nB, TCS, 60"


ISINS = {"HDFCBANK": "INE040A01034", "INFY": "INE009A01021", "ITC": "INE154A01025",
         "TCS": "INE467B01029"}  # fmt: skip


def known(**more):
    fake = FakeData()
    for symbol, isin in ISINS.items():
        fake.share(symbol, isin=isin, days=5, name=more.get(symbol, ""))
    return fake


def test_overlap_by_hand(db, founder):
    """The smaller part of each common share: 8 + 6. Money: 9% of 2,00,000 + 8% of 1,00,000."""
    result = ask(db, founder, "overlap", known(), lists=LISTS, amounts="A, 200000\nB, 100000")
    assert fact(result, "Largest overlap") == 14
    assert table(result, "Shares in both, the pair with most") == [
        ["HDFCBANK", 9, 8, 8], ["INFY", 6, 7, 6]
    ]  # fmt: skip
    mine = {r[0]: r[1:] for r in table(result, "Your money in each share, through all funds")}
    assert mine["HDFCBANK"] == [26000, 8.67]
    assert result["status"] == "ok"


def test_a_symbol_an_isin_and_a_name_are_the_same_share(db, founder):
    """The form allows a symbol and an ISIN, and a list may mix them."""
    mixed = "A, HDFCBANK, 9\nA, INE009A01021, 6\nA, ITC, 50\nB, INE040A01034, 8\n"
    mixed += "B, Infosys Limited, 7\nB, TCS, 60"
    result = ask(db, founder, "overlap", known(INFY="Infosys Limited"), lists=mixed)
    assert fact(result, "Largest overlap") == 14 and result["status"] == "ok"
    assert [r[0] for r in table(result, "Shares in both, the pair with most")] == [
        "HDFCBANK", "INFY"]  # fmt: skip
    twice = "A, INFY, 9\nA, INE009A01021, 6\nB, TCS, 60"
    assert "twice" in refused(db, founder, "overlap", known(), lists=twice)[1]


def test_a_share_nobody_knows_may_be_in_the_other_list_under_another_name(db, founder):
    lists = "A, INFY, 90\nB, INE009A01021, 90"
    result = ask(db, founder, "overlap", FakeData(), lists=lists)
    head = result["payload"]["headline"]
    assert result["status"] == "partial" and "at least 0%" in head and "INFY" in head
    # Written the same in both lists it is the same share, known or not.
    assert ask(db, founder, "overlap", FakeData(), lists="A, INFY, 90\nB, INFY, 90")[
        "status"] == "ok"  # fmt: skip


def test_a_short_list_is_called_short(db, founder):
    result = ask(db, founder, "overlap", FakeData(), lists="A, INFY, 6\nB, INFY, 7")
    assert result["status"] == "partial" and "can be higher" in notes(result)
    assert "at least 6%" in result["payload"]["headline"]


def test_a_list_above_a_hundred_is_refused(db, founder):
    assert refused(db, founder, "overlap", FakeData(), lists="A, INFY, 60\nA, ITC, 50\nB, X, 1")[
        0
    ] == ("above_hundred")


def sheet(page, *rows, place="Alpha"):
    lines = [(n, list(r)) for n, r in enumerate(rows, 1)]
    return Sheet(page=page, place=place, rows=lines)


HEAD = ("Name of the Instrument", "ISIN", "Quantity", "Market value", "% to NAV")


def test_a_list_from_a_file_is_read_by_its_isin(db, founder):
    made = sheet(1, HEAD, ("HDFC Bank Limited", "INE040A01034", "10", "500", "9.10%"),
                 ("Infosys Limited", "INE009A01021", "5", "300", "6.4%"),
                 ("Total", "", "", "800", "15.5%"))  # fmt: skip
    assert overlap.from_file(document(made), "") == {"INE040A01034": 9.1, "INE009A01021": 6.4}


def test_parts_written_as_fractions_and_many_sheets(db, founder):
    one = sheet(1, HEAD, ("HDFC Bank", "INE040A01034", "10", "500", "0.091"))
    two = sheet(2, HEAD, ("Infosys", "INE009A01021", "5", "300", "0.064"), place="Beta")
    assert overlap.from_file(document(one, two), "beta") == {"INE009A01021": pytest.approx(6.4)}
    with pytest.raises(CannotDo, match="Name the sheet"):
        overlap.from_file(document(one, two), "")
    with pytest.raises(CannotDo, match="no table"):
        overlap.from_file(document(sheet(1, ("a", "b"))), "")


def document(*tables):
    return Document.model_construct(tables=list(tables), paragraphs=[])

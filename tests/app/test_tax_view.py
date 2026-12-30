"""The tax page from the form to the answer."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from finbuzz import sandbox
from finbuzz.files import store
from finbuzz.services.tax import view

from .fake_data import FakeData
from .service_help import run_capability

D = date
HEAD = "symbol,date,side,quantity,price"


@pytest.fixture(autouse=True)
def _on_christmas(monkeypatch):
    monkeypatch.setattr(view, "local_day", lambda market: D(2026, 12, 25))


def shares(*names):
    fake = FakeData(today=D(2026, 12, 25))
    for name in names:
        fake.share(name, start=D(2017, 1, 2), days=2600, price=100)
    return fake


def ask(db, founder, rows, data, *, head=HEAD, **more):
    given = {"trades": "\n".join([head, *rows]), "resident": True, **more}
    run = run_capability(db, founder, "tax.india", given, data=data)
    return run["result"], run


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def table(result, title):
    return next((t["rows"] for t in result["payload"]["tables"] if t["title"] == title), None)


def test_a_year_with_a_short_loss_and_a_long_gain(db, founder):
    rows = ["AAA,2023-06-01,buy,1000,100", "AAA,2025-08-01,sell,1000,350",
            "BBB,2025-05-02,buy,100,500", "BBB,2025-09-01,sell,100,100"]  # fmt: skip
    result, _ = ask(db, founder, rows, shares("AAA", "BBB"), year="2025-26")
    # 2,50,000 long - 40,000 short loss - 1,25,000 free = 85,000 at 12.5% = 10,625 and 4% cess.
    assert fact(result, "Tax in all") == 11050
    assert fact(result, "Long-term gains") == 250000 and fact(result, "Short-term gains") == -40000
    assert result["status"] == "ok"
    assert "tax professional" in " ".join(result["payload"]["notes"])


def test_a_loss_of_an_earlier_year_comes_along_by_itself(db, founder):
    rows = ["AAA,2023-06-01,buy,100,500", "AAA,2023-09-01,sell,100,100",
            "BBB,2025-05-02,buy,100,100", "BBB,2025-09-01,sell,100,700"]  # fmt: skip
    result, _ = ask(db, founder, rows, shares("AAA", "BBB"), year="2025-26", filed_in_time=True)
    # 60,000 short gain - 40,000 old loss = 20,000 at 20% = 4,000 and cess 160.
    assert fact(result, "Tax in all") == 4160


def test_a_bonus_sold_at_once_leaves_the_original_shares_first(db, founder):
    fake = shares("AAA")
    fake.bonus("AAA", D(2025, 6, 2), 2)
    rows = ["AAA,2023-06-01,buy,100,100", "AAA,2025-07-01,sell,150,90"]
    result, _ = ask(db, founder, rows, fake, year="2025-26")
    lots = table(result, "Sold lots, first in first out")
    # 100 originals: 9,000 - 10,000 long. 50 bonus shares at no cost: 4,500 short.
    assert [(r[1], r[3], r[7], r[8]) for r in lots] == [
        ("2023-06-01", 100, -1000, "long"), ("2025-06-02", 50, 4500, "short"),
    ]  # fmt: skip
    assert "Added from the data: a bonus of AAA" in " ".join(result["payload"]["notes"])


def test_a_split_in_the_data_may_be_a_bonus_so_it_is_asked(db, founder):
    fake = shares("AAA", "BBB")
    fake.split("AAA", D(2025, 6, 2), 2)
    rows = ["AAA,2023-06-01,buy,100,100", "AAA,2025-07-01,sell,150,90",
            "BBB,2025-05-02,buy,10,100", "BBB,2025-09-01,sell,10,200"]  # fmt: skip
    result, _ = ask(db, founder, rows, fake, year="2025-26")
    assert result["status"] == "partial" and result["reason_code"] == "not_covered"
    assert table(result, "No result for these")[0][0] == "AAA"
    assert "split or a bonus" in table(result, "No result for these")[0][1]
    assert fact(result, "Short-term gains") == 1000
    told = [{"kind": "split", "symbol": "AAA", "day": "2025-06-02", "new": 2, "held": 1}]
    result, _ = ask(db, founder, rows, fake, year="2025-26", happened=told)
    assert result["status"] == "ok" and fact(result, "Long-term gains") == 150 * 90 - 150 * 50


def test_the_price_of_2018_is_looked_up_as_it_was_then(db, founder):
    fake = FakeData(today=D(2026, 12, 25))
    fake.share("OLD", start=D(2017, 1, 2), closes=[300.0] * 2500)
    fake.split("OLD", D(2021, 1, 4), 5)
    told = [{"kind": "split", "symbol": "OLD", "day": "2021-01-04", "new": 5, "held": 1}]
    rows = ["OLD,2017-02-01,buy,10,100", "OLD,2025-07-01,sell,50,80"]
    result, _ = ask(db, founder, rows, fake, year="2025-26", happened=told)
    # Worth 300 x 10 then, sold for 4,000: the gain is 1,000 and not 3,000.
    assert fact(result, "Long-term gains") == 1000


def test_without_the_price_of_2018_the_page_says_the_gain_is_a_limit(db, founder):
    fake = FakeData(today=D(2026, 12, 25))
    fake.share("OLD", start=D(2019, 1, 1), days=1800)
    rows = ["OLD,2017-02-01,buy,10,100", "OLD,2025-07-01,sell,10,800"]
    result, _ = ask(db, founder, rows, fake, year="2025-26")
    assert result["reason_code"] == "value_2018_missing"
    assert "upper limit" in " ".join(result["payload"]["notes"])


def test_sold_more_than_bought_is_partial_and_named(db, founder):
    rows = ["AAA,2025-05-02,buy,10,100", "AAA,2025-09-01,sell,15,200"]
    result, _ = ask(db, founder, rows, shares("AAA"), year="2025-26")
    assert result["status"] == "partial"
    assert "older purchases" in table(result, "No result for these")[0][1]
    assert "could not be counted" in result["payload"]["headline"]


def test_an_unknown_symbol_is_asked_for_and_not_taken_for_a_share(db, founder):
    rows = ["GOLDBEES,2023-05-02,buy,10,50", "GOLDBEES,2025-09-01,sell,10,80"]
    result, _ = ask(db, founder, rows, FakeData(today=D(2026, 12, 25)), year="2025-26")
    assert "share, a fund" in table(result, "No result for these")[0][1]


def test_what_is_taxed_like_income_counts_at_the_highest_slab_until_you_say_yours(db, founder):
    rows = ["122639,2024-05-02,buy,100.5,50", "122639,2025-09-01,sell,100.5,60"]
    kinds = [{"symbol": "122639", "kind": "debt_fund"}]
    asked = {"year": "2025-26", "securities": kinds, "dividends": 5000}
    data = FakeData(today=D(2026, 12, 25))
    result, _ = ask(db, founder, rows, data, **asked)
    assert result["reason_code"] == "own_rate_missing"
    assert "30%, the highest slab" in result["payload"]["headline"]
    # (1,005 + 5,000) x 30% x 1.04
    assert fact(result, "Tax in all") == 1873.56
    result, _ = ask(db, founder, rows, data, **asked, top_rate=20)
    assert fact(result, "Tax in all") == 1249.04 and result["status"] == "ok"


def test_a_buyback_of_2025_is_a_dividend_and_a_loss(db, founder):
    rows = ["AAA,2023-05-02,buy,100,300"]
    told = [{"kind": "buyback", "symbol": "AAA", "day": "2025-09-01", "quantity": 100,
             "price": 500}]  # fmt: skip
    result, _ = ask(db, founder, rows, shares("AAA"), year="2025-26", happened=told, top_rate=30)
    assert fact(result, "Dividends") == 50000
    assert fact(result, "Losses to carry forward") == 30000
    assert fact(result, "Tax in all") == 15600


def test_a_loss_made_for_a_bonus_does_not_count(db, founder):
    rows = ["AAA,2026-05-04,buy,100,200", "AAA,2026-07-01,sell,100,100"]
    told = [{"kind": "bonus", "symbol": "AAA", "day": "2026-06-01", "new": 1, "held": 1}]
    result, _ = ask(db, founder, rows, shares("AAA"), happened=told)
    assert fact(result, "Losses to carry forward") == 0
    assert "does not count" in " ".join(result["payload"]["notes"])


def test_transaction_tax_in_its_own_column_does_not_lower_the_gain(db, founder):
    rows = ["AAA,2025-05-02,buy,10,100,20,1", "AAA,2025-09-01,sell,10,200,30,2"]
    result, _ = ask(db, founder, rows, shares("AAA"), year="2025-26", head=f"{HEAD},charges,stt")
    assert fact(result, "Short-term gains") == 950


def test_the_cess_of_the_current_year_has_a_rule(db, founder):
    rows = ["AAA,2026-05-04,buy,10,100", "AAA,2026-09-01,sell,10,200"]
    result, _ = ask(db, founder, rows, shares("AAA"))
    assert fact(result, "Tax in all") == 208
    checks = table(result, "Checklist")
    assert checks[0][1] == 125000


def test_every_rule_is_shown_with_its_page_and_unverified_ones_are_named(db, founder):
    rows = ["AAA,2025-05-02,buy,10,100", "AAA,2025-09-01,sell,10,200"]
    result, _ = ask(db, founder, rows, shares("AAA"), year="2025-26")
    rules = table(result, "Rules that were used")
    assert {"Short gains on shares and share funds", "Health and education cess"} <= {
        r[0] for r in rules
    }
    assert all(r[5].startswith("https://") for r in rules)
    assert not [r[1] for r in rules if r[1].endswith(".0") or "e+" in r[1]]
    unsure = [r[0] for r in rules if not r[4]]
    assert unsure and all(n in " ".join(result["payload"]["notes"]) for n in unsure)


@pytest.mark.parametrize("year", ["2027-28", "2025", "next year"])
def test_a_year_that_cannot_be_is_refused(db, founder, year):
    _, run = ask(db, founder, ["AAA,2025-05-02,buy,10,100"], shares("AAA"), year=year)
    assert run["result"]["payload"] is None and run["reason"]


def test_the_example_works(db, founder):
    data = shares("INFY", "TCS")
    run = run_capability(db, founder, "tax.india", view.EXAMPLE, data=data)
    # 12,000 long less a short loss of 4,000: free of tax.
    assert run["result"]["status"] == "ok" and fact(run["result"], "Tax in all") == 0


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
def test_a_trade_history_under_files_gives_the_same_tax(db, founder, settings):
    text = (
        "symbol,isin,trade_date,exchange,segment,trade_type,quantity,price,trade_id,order_id\n"
        "AAA,,2023-06-01,NSE,EQ,buy,1000,100,1,1\nAAA,,2025-08-01,NSE,EQ,sell,1000,350,2,2\n"
    )
    store.use(settings.finbuzz_data_dir)
    saved = store.save(db, founder, "trades.csv", text.encode())
    run = run_capability(
        db, founder, "tax.india", {"file": str(saved.id), "year": "2025-26"}, data=shares("AAA")
    )
    # (2,50,000 - 1,25,000) x 12.5% x 1.04
    assert fact(run["result"], "Tax in all") == 16250
    assert "charges" in " ".join(run["result"]["payload"]["notes"])


def test_both_or_neither_way_of_giving_trades_is_refused(db, founder):
    with pytest.raises(ValidationError, match="empty the other box"):
        ask(db, founder, ["AAA,2025-05-02,buy,10,100"], shares("AAA"),
            file="00000000-0000-0000-0000-000000000000")  # fmt: skip
